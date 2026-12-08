"""F4 — the payment intent binds a tx claim to the party claiming it.

A bare tx hash used to be a one-hour bearer voucher: anyone watching the
merchant's incoming transfers could POST someone else's hash to
``/v1/x402/verify`` and be served, because the EIP-7702 fallback checked the
receipt (success, token, recipient, amount) but never WHO was claiming it.

The fix: the claimant signs an intent digest over
``(payment_id, tx_hash, network, asset, amount_usd)`` with the payer's key, and
the server requires both ``recovered == payer`` and ``on-chain tx.from == payer``.

Everything below drives the REAL ``POST /v1/x402/verify`` EIP-7702 path; only
the chain RPC is stubbed with respx. The digest is re-derived here from the type
string with a SECOND keccak implementation (``eth_hash``), so a constant that is
not the keccak of its type string cannot pass.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import respx
from eth_account import Account
from eth_hash.auto import keccak as eth_hash_keccak
from fastapi import FastAPI

from coffer._engine import facilitator_config
from coffer._engine.facilitator_router import (
    FacilitatorRouter,
    get_facilitator_router,
    set_facilitator_router,
)
from coffer._engine.intent import (
    INTENT_DOMAIN_TAG,
    INTENT_TYPE_HASH,
    INTENT_TYPE_STRING,
    payment_intent_digest,
)
from coffer._engine.router import router as x402_router

BASE_RPC = "https://mainnet.base.org"
NETWORK = "eip155:8453"
ASSET = "USDC"
USDC_BASE = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
AMOUNT_USD = 0.01
AMOUNT_ATOMIC = 10_000

# Deterministic test keys (funded-on-nothing; safe to commit — not secrets).
PAYER_KEY = "0x" + "33" * 32
SQUATTER_KEY = "0x" + "44" * 32


def _pay_to() -> str:
    """The configured receiving wallet (read at call time, never at import)."""
    return facilitator_config.X402_WALLET


def _address(key: str) -> str:
    return Account.from_key(key).address


def _sign_intent(key: str, *, payment_id: str, tx_hash: str) -> str:
    digest = payment_intent_digest(payment_id, tx_hash, NETWORK, ASSET, AMOUNT_USD)
    return "0x" + Account.from_key(key).unsafe_sign_hash(digest).signature.hex()


def _transfer_calldata(recipient: str, amount: int) -> str:
    """ABI-encoded ``transfer(address,uint256)`` with its selector."""
    return "0xa9059cbb" + recipient.lower().removeprefix("0x").rjust(64, "0") + format(amount, "064x")


def _tx(tx_hash: str, sender: str) -> dict[str, Any]:
    return {
        "hash": tx_hash,
        "from": sender,
        "to": USDC_BASE,
        "input": _transfer_calldata(_pay_to(), AMOUNT_ATOMIC),
        "value": "0x0",
    }


def _rpc_handler(tx: dict[str, Any]) -> Any:
    """Serve the receipt + tx the EIP-7702 verifier asks for."""

    def handler(request: httpx.Request) -> httpx.Response:
        method = json.loads(request.content).get("method")
        result: Any = None
        if method == "eth_getTransactionReceipt":
            result = {"status": "0x1", "transactionHash": tx["hash"]}
        elif method == "eth_getTransactionByHash":
            result = tx
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})

    return handler


def _body(*, payment_id: str, tx_hash: str, payer: str, signature: str | None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "payment_id": payment_id,
        "tx_hash": tx_hash,
        "network": NETWORK,
        "asset": ASSET,
        "amount_usd": AMOUNT_USD,
        "payer": payer,
    }
    if signature is not None:
        body["intent_signature"] = signature
    return body


@pytest.fixture()
def verify_app() -> Iterator[FastAPI]:
    """A real app on the REAL router (self-hosted EIP-7702 path, no stub impl)."""
    previous = get_facilitator_router()
    set_facilitator_router(FacilitatorRouter())
    app = FastAPI()
    app.include_router(x402_router)
    try:
        yield app
    finally:
        set_facilitator_router(previous)


async def _post(app: FastAPI, body: dict[str, Any]) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.post("/v1/x402/verify", json=body)


# ── the digest is derived, not invented ──────────────────────────────────────


def test_type_hash_is_the_keccak_of_its_type_string() -> None:
    assert INTENT_TYPE_HASH == eth_hash_keccak(INTENT_TYPE_STRING.encode())
    assert INTENT_TYPE_STRING.count(",") == 4  # 5 named fields, EIP-712 style


def test_digest_matches_an_independent_derivation() -> None:
    """Recompute the whole digest by hand with a different keccak library."""
    payment_id = "pay_intent_000000000000"
    tx_hash = "0x" + "ab" * 32

    type_hash = eth_hash_keccak(INTENT_TYPE_STRING.encode())
    struct_hash = eth_hash_keccak(
        type_hash
        + eth_hash_keccak(payment_id.encode())
        + eth_hash_keccak(tx_hash.encode())
        + eth_hash_keccak(NETWORK.lower().encode())
        + eth_hash_keccak(ASSET.upper().encode())
        + eth_hash_keccak(b"0.01")
    )
    expected = eth_hash_keccak(INTENT_DOMAIN_TAG + struct_hash)

    assert payment_intent_digest(payment_id, tx_hash, NETWORK, ASSET, AMOUNT_USD) == expected


def test_digest_binds_every_field() -> None:
    base = payment_intent_digest("pay_intent_000000000000", "0x" + "ab" * 32, NETWORK, ASSET, AMOUNT_USD)
    variants = [
        payment_intent_digest("pay_intent_000000000001", "0x" + "ab" * 32, NETWORK, ASSET, AMOUNT_USD),
        payment_intent_digest("pay_intent_000000000000", "0x" + "ac" * 32, NETWORK, ASSET, AMOUNT_USD),
        payment_intent_digest("pay_intent_000000000000", "0x" + "ab" * 32, "eip155:1", ASSET, AMOUNT_USD),
        payment_intent_digest("pay_intent_000000000000", "0x" + "ab" * 32, NETWORK, "USDT", AMOUNT_USD),
        payment_intent_digest("pay_intent_000000000000", "0x" + "ab" * 32, NETWORK, ASSET, AMOUNT_USD * 2),
    ]
    for digest in variants:
        assert digest != base


def test_digest_refuses_a_nonpositive_amount() -> None:
    for amount in (0.0, -0.01, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            payment_intent_digest("pay_intent_000000000000", "0x" + "ab" * 32, NETWORK, ASSET, amount)


# ── end to end on POST /v1/x402/verify ───────────────────────────────────────


@pytest.mark.asyncio
async def test_correct_payer_and_intent_verifies(verify_app: FastAPI) -> None:
    payment_id = "pay_intent_000000000000"
    tx_hash = "0x" + "a1" * 32
    payer = _address(PAYER_KEY)

    with respx.mock:
        respx.post(BASE_RPC).mock(side_effect=_rpc_handler(_tx(tx_hash, payer)))
        response = await _post(
            verify_app,
            _body(
                payment_id=payment_id,
                tx_hash=tx_hash,
                payer=payer,
                signature=_sign_intent(PAYER_KEY, payment_id=payment_id, tx_hash=tx_hash),
            ),
        )

    assert response.status_code == 200, response.text
    assert response.json()["verified"] is True


@pytest.mark.asyncio
async def test_a_foreign_signature_over_someone_elses_tx_is_rejected(verify_app: FastAPI) -> None:
    """The squatter: victim's tx hash, claimed as the victim, signed by us."""
    payment_id = "pay_intent_000000000001"
    tx_hash = "0x" + "a2" * 32
    victim = _address(PAYER_KEY)

    with respx.mock:
        respx.post(BASE_RPC).mock(side_effect=_rpc_handler(_tx(tx_hash, victim)))
        response = await _post(
            verify_app,
            _body(
                payment_id=payment_id,
                tx_hash=tx_hash,
                payer=victim,
                signature=_sign_intent(SQUATTER_KEY, payment_id=payment_id, tx_hash=tx_hash),
            ),
        )

    assert response.status_code == 400, response.text
    assert "intent" in response.json()["error"].lower()
    assert response.json().get("verified") is None


@pytest.mark.asyncio
async def test_a_signer_who_is_not_the_on_chain_sender_is_rejected(verify_app: FastAPI) -> None:
    """Even a self-consistent intent fails when tx.from is someone else."""
    payment_id = "pay_intent_000000000002"
    tx_hash = "0x" + "a3" * 32
    squatter = _address(SQUATTER_KEY)

    with respx.mock:
        respx.post(BASE_RPC).mock(side_effect=_rpc_handler(_tx(tx_hash, _address(PAYER_KEY))))
        response = await _post(
            verify_app,
            _body(
                payment_id=payment_id,
                tx_hash=tx_hash,
                payer=squatter,
                signature=_sign_intent(SQUATTER_KEY, payment_id=payment_id, tx_hash=tx_hash),
            ),
        )

    assert response.status_code == 400, response.text
    assert "on-chain" in response.json()["error"].lower()


@pytest.mark.asyncio
async def test_a_bare_tx_hash_without_an_intent_is_rejected(verify_app: FastAPI) -> None:
    """No payer/signature at all — the old bearer-voucher request shape."""
    payment_id = "pay_intent_000000000003"
    tx_hash = "0x" + "a4" * 32

    with respx.mock:
        respx.post(BASE_RPC).mock(side_effect=_rpc_handler(_tx(tx_hash, _address(PAYER_KEY))))
        response = await _post(
            verify_app,
            _body(
                payment_id=payment_id,
                tx_hash=tx_hash,
                payer=_address(PAYER_KEY),
                signature=None,
            ),
        )

    assert response.status_code == 400, response.text
    assert "intent" in response.json()["error"].lower()


@pytest.mark.asyncio
async def test_replaying_a_verified_tx_hash_still_fails(verify_app: FastAPI) -> None:
    """Single-use replay guard survives the intent check (410 on the second use)."""
    payment_id = "pay_intent_000000000004"
    tx_hash = "0x" + "a5" * 32
    payer = _address(PAYER_KEY)
    body = _body(
        payment_id=payment_id,
        tx_hash=tx_hash,
        payer=payer,
        signature=_sign_intent(PAYER_KEY, payment_id=payment_id, tx_hash=tx_hash),
    )

    with respx.mock:
        respx.post(BASE_RPC).mock(side_effect=_rpc_handler(_tx(tx_hash, payer)))
        first = await _post(verify_app, body)
        second = await _post(verify_app, body)

    assert first.status_code == 200, first.text
    assert second.status_code == 410, second.text
    assert "replay" in second.json()["error"].lower()
