# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Rug Munch Media LLC
# --- facilitator_evm.py: EVM verify/settle logic for the facilitator engine ---
from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from .evm_verify import _eip7702_verify
from .intent import payment_intent_digest
from .models import VerifyResult
from .payment_claim import PaymentClaim
from .pricing import network_family, normalize_network_id
from .replay import REPLAY_HTTP_STATUS

if TYPE_CHECKING:
    from .facilitator_router import FacilitatorRouter

log = logging.getLogger(__name__)


def _intent_proof_ok(claim: PaymentClaim, on_chain_from: str) -> tuple[bool, str]:
    """Prove the claimant of this tx is its on-chain payer (F4).

    A receipt proves money moved to us; it does not prove who is asking to be
    served for it. The requester must sign the intent digest with the payer's
    key AND the receipt's ``from`` must be that same payer. A watcher copying
    someone else's tx hash can produce neither.
    """
    payer = (claim.payer or "").strip()
    on_chain_from = (on_chain_from or "").strip()
    if not payer:
        return False, "payer is required"
    if not claim.intent_signature:
        return False, "intent_signature is required"
    if not on_chain_from:
        return False, "on-chain transaction sender unavailable"
    if on_chain_from.lower() != payer.lower():
        return False, f"claimed payer {payer} != on-chain tx from {on_chain_from}"
    recovered, reason = _recover_intent_signer(claim)
    if recovered is None:
        return False, reason
    if recovered != payer.lower():
        return False, f"intent signer {recovered} != payer {payer}"
    return True, ""


def _recover_intent_signer(claim: PaymentClaim) -> tuple[str | None, str]:
    """Recover the address that signed ``claim``'s intent digest, or a reason."""
    try:
        from eth_keys import keys as eth_keys  # type: ignore[import-untyped]
        from eth_keys.exceptions import BadSignature  # type: ignore[import-untyped]
        from eth_utils.exceptions import ValidationError  # type: ignore[import-untyped]
    except ImportError:
        return None, "eth-keys is not installed"
    try:
        digest = payment_intent_digest(
            claim.payment_id, claim.tx_hash, claim.network, claim.asset, claim.amount_usd
        )
        raw = bytearray(bytes.fromhex(claim.intent_signature.strip().removeprefix("0x")))
        if len(raw) != 65:
            return None, "intent_signature must be 65 bytes"
        if raw[64] in (27, 28):
            raw[64] -= 27  # eth_keys wants the recovery id {0,1}
        elif raw[64] not in (0, 1):
            return None, f"malformed intent_signature v byte: {raw[64]}"
        signer = eth_keys.PublicKey.recover_from_msg_hash(digest, eth_keys.Signature(bytes(raw)))
    except (ValueError, TypeError, BadSignature, ValidationError) as e:
        return None, f"intent_signature is unverifiable: {e}"
    return signer.to_address().lower(), ""


async def _run_impl_verify(impl: Any, payment: dict[str, Any]) -> Any:
    """Call the facilitator impl, turning any error into a failed VerifyResult."""
    try:
        return await impl.verify(payment)
    except Exception as e:  # noqa: BLE001 — facilitator verify never raises
        return VerifyResult(verified=False, reason=f"facilitator verify error: {e}")


def _evm_verified_payload(result: Any, claim: PaymentClaim) -> dict[str, Any]:
    """The success body for a facilitator-accepted EVM verify."""
    return {
        "verified": True,
        "reason": "",
        "settlement": None,
        "facilitator": "self-hosted",
        "signer": getattr(result, "signer", ""),
        "amount_atomic": getattr(result, "amount_atomic", 0),
        "network": getattr(result, "network", None) or claim.network,
        "asset": getattr(result, "asset", None) or claim.asset,
    }


def _evm_replay_payload(reason: str, claim: PaymentClaim) -> dict[str, Any] | None:
    """The replay-rejection body when ``reason`` says the tx was already used."""
    if reason == "replay" or "replay" in reason:
        return {
            "verified": False,
            "reason": "transaction already used (replay)",
            "settlement": None,
            "network": claim.network,
            "http_status": REPLAY_HTTP_STATUS,
        }
    return None


async def _finalize_eip7702(eip: dict[str, Any], claim: PaymentClaim, reason: str) -> dict[str, Any]:
    """Apply the F4 intent proof to an EIP-7702 receipt result."""
    if eip["verified"]:
        # F4: the receipt proves the money moved, not that the caller is the
        # payer. Only now — with an otherwise-accepted proof — demand the
        # signed intent, so a tx that never matched still surfaces as a 402.
        proof_ok, proof_reason = _intent_proof_ok(claim, on_chain_from=str(eip.get("payer") or ""))
        if not proof_ok:
            return {
                "verified": False,
                "reason": f"payment intent not proven: {proof_reason}",
                "settlement": eip.get("settlement"),
                "facilitator": "self-hosted-eip7702",
                "network": claim.network,
                "http_status": 400,
            }
        eip["facilitator"] = "self-hosted-eip7702"
        eip["network"] = claim.network
        eip["hex_reason"] = reason
        eip["payer"] = str(eip.get("payer") or "").lower()
        return eip
    reason = f"{reason}; EIP-7702: {eip.get('reason', '')}"
    return {
        "verified": False,
        "reason": reason,
        "settlement": None,
        "facilitator": "self-hosted",
        "network": claim.network,
    }


async def verify_self_hosted_evm(router: FacilitatorRouter, claim: PaymentClaim) -> dict[str, Any]:
    """Self-hosted EVM verify: impl.verify + EIP-7702 receipt fallback."""
    impl = router._impl_for(claim.network) or router._get_self_facilitator()
    payment = router._build_payment(
        claim.payment_id, claim.tx_hash, claim.network, claim.asset, claim.amount_usd
    )
    result = await _run_impl_verify(impl, payment)
    if getattr(result, "verified", False):
        return _evm_verified_payload(result, claim)
    reason = getattr(result, "reason", "") or ""
    replay = _evm_replay_payload(reason, claim)
    if replay is not None:
        return replay

    # EIP-7702 self-verify fallback for EVM chains (receipt + payTo check).
    eip = await _eip7702_verify(claim.tx_hash, claim.network, claim.asset, claim.amount_usd)
    return await _finalize_eip7702(eip, claim, reason)


async def settle_self_hosted_evm(
    router: FacilitatorRouter,
    payment_id: str,
    tx_hash: str,
    network_id: str,
    asset: str,
    amount_usd: float,
) -> dict[str, Any]:
    """Self-hosted EVM settle via the configured facilitator impl."""
    impl = router._impl_for(network_id) or router._get_self_facilitator()
    payment = router._build_payment(payment_id, tx_hash, network_id, asset, amount_usd)
    try:
        settled_tx = await impl.settle(payment)
    except Exception as e:  # noqa: BLE001 — settle failure is handled below
        settled_tx = None
        log.warning("x402_self_settle_error", extra={"error": str(e)})
    if settled_tx:
        return {
            "success": True,
            "transaction": str(settled_tx),
            "network": network_id,
            "payment_id": payment_id,
            "facilitator": "self-hosted",
            "settled_at": datetime.now(UTC).isoformat(),
            "note": "Broadcast by self-hosted facilitator",
        }
    return {
        "success": False,
        "payment_id": payment_id,
        "reason": "self-hosted settle unavailable: no authorization, "
        "no facilitator key/RPC, or chain unreachable",
        "facilitator": "self-hosted",
    }


def settle_fallback_evm(network_id: str, payment_id: str) -> dict[str, Any]:
    """Fail-closed EVM settle fallback (C1 honesty fix).

    EIP-7702 self-VERIFY checks on-chain receipts; it does NOT broadcast a
    settlement. Returning success here would fabricate a settlement record.
    """
    return {
        "success": False,
        "payment_id": payment_id,
        "reason": (
            "needs_facilitator: no external facilitator settled and "
            "no self-hosted settle key configured (EIP-7702 verifies "
            "on-chain receipts but does not broadcast settlements)"
        ),
        "scaffolded": True,
        "network": network_id,
        "facilitator": "eip-7702-verify-only",
    }


def is_evm_network(network_id: str) -> bool:
    return network_family(normalize_network_id(network_id)) == "evm"
