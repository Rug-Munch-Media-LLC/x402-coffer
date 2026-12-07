# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Rug Munch Media LLC
# --- intent.py: the signed payment-intent digest shared by client and server ---
"""Payment-intent digest — binds a tx claim to the party claiming it (F4).

A bare transaction hash is a bearer voucher: anyone watching the merchant's
incoming transfers can POST someone else's tx hash and be served for it. The
intent closes that hole by making the claimant sign the *claim* — payment id,
tx hash, network, asset and amount — with the payer's key, so the server can
require ``recovered == payer`` and ``on-chain tx.from == payer``.

Encoding (deterministic, both peers compute it with this module):

    typeHash   = keccak256("PaymentIntent(string paymentId,string txHash,string network,string asset,string amountUsd)")
    structHash = keccak256(typeHash || keccak256(paymentId) || keccak256(txHash)
                           || keccak256(network) || keccak256(asset) || keccak256(amountUsd))
    digest     = keccak256(INTENT_DOMAIN_TAG || structHash)

``typeHash`` is COMPUTED from :data:`INTENT_TYPE_STRING` — never written down as
literal bytes, because a hardcoded hash that is not the keccak of its type
string is a scheme nobody can reproduce. The digest is EIP-712 *shaped* but is
deliberately not a deployed EIP-712 domain: client and server must both derive
it without an on-chain verifier, so domain separation is the static tag below
instead of a ``verifyingContract``.

``amountUsd`` is encoded as its canonical decimal STRING (``0.01``, not a float
repr) so the two sides cannot disagree on ``repr(0.30000000000000004)`` style
noise. ``network`` is lowercased and ``asset`` uppercased before hashing, which
matches the CAIP-2 id / asset symbol normalisation the wire already requires.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from eth_utils.crypto import keccak  # type: ignore[import-untyped]

#: EIP-712 type of the signed intent. Field order == encoding order below.
INTENT_TYPE_STRING = (
    "PaymentIntent(string paymentId,string txHash,string network,string asset,string amountUsd)"
)

#: ``keccak256(INTENT_TYPE_STRING)`` — computed, reproducible, never invented.
INTENT_TYPE_HASH: bytes = keccak(text=INTENT_TYPE_STRING)

#: Domain separation: a digest signed for this scheme can never be replayed as
#: another scheme's digest (e.g. an EIP-3009 ``TransferWithAuthorization``).
INTENT_DOMAIN_TAG: bytes = b"x402-coffer.payment-intent.v1"

__all__ = [
    "INTENT_DOMAIN_TAG",
    "INTENT_TYPE_HASH",
    "INTENT_TYPE_STRING",
    "payment_intent_digest",
]


def _canonical_amount_usd(amount_usd: float) -> str:
    """Canonical decimal text for the signed amount (never a float repr)."""
    try:
        value = Decimal(str(amount_usd))
    except (InvalidOperation, ValueError) as e:
        raise ValueError(f"amount_usd is not a decimal number: {amount_usd!r}") from e
    if not value.is_finite() or value <= 0:
        raise ValueError(f"amount_usd must be a positive finite number: {amount_usd!r}")
    text = format(value.normalize(), "f")
    return "0" if text in ("-0", "") else text


def _struct_hash(payment_id: str, tx_hash: str, network: str, asset: str, amount_usd: float) -> bytes:
    """EIP-712 struct hash over the normalised intent fields."""
    return keccak(
        INTENT_TYPE_HASH
        + keccak(text=str(payment_id))
        + keccak(text=str(tx_hash))
        + keccak(text=str(network).strip().lower())
        + keccak(text=str(asset).strip().upper())
        + keccak(text=_canonical_amount_usd(amount_usd))
    )


def payment_intent_digest(
    payment_id: str, tx_hash: str, network: str, asset: str, amount_usd: float
) -> bytes:
    """Digest the payer signs to bind themself to ``(payment_id, tx_hash, ...)``.

    Raises :class:`ValueError` for a non-positive/non-finite amount, so a
    caller can never sign (or verify) an intent for a meaningless amount.
    """
    return keccak(INTENT_DOMAIN_TAG + _struct_hash(payment_id, tx_hash, network, asset, amount_usd))
