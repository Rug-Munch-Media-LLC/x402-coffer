"""Tests for the coffer_client SDK — behavior-based, no real chain."""

from __future__ import annotations

import json

import httpx
import pytest

from coffer_client import CofferClient

PAY_TO = "0x742d35Cc6634C0532925a3b844Bc9e7595f2bD18"


def _402_response() -> httpx.Response:
    body = {
        "x402Version": 1,
        "accepts": [
            {
                "scheme": "exact",
                "network": "eip155:8453",
                "asset": "USDC",
                "maxAmountRequired": "1000",
                "payToAddress": PAY_TO,
                "resource": "https://api.test/paid",
            }
        ],
    }
    return httpx.Response(402, json=body)


def _handler(calls: list[str]):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.path}")
        if request.headers.get("X-Payment-ID"):
            return httpx.Response(200, json={"ok": True, "paid": True})
        if request.url.path == "/v1/x402/verify":
            return httpx.Response(200, json={"verified": True, "payment_id": "pid-1"})
        return _402_response()

    return handler


def _capture_verify_handler(seen: list[dict], sent: list[int]) -> tuple[object, object]:
    """A transport handler + sender that record the verify body and amount."""

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/x402/verify":
            seen.append(json.loads(request.content))
            return httpx.Response(200, json={"verified": True, "payment_id": "pid-1"})
        if request.headers.get("X-Payment-ID"):
            return httpx.Response(200, json={"ok": True, "paid": True})
        return _challenge(_offer())

    async def fake_sender(pay_to: str, amount_atomic: int, network: str, asset: str) -> str:
        sent.append(amount_atomic)
        return "0x" + "ab" * 32

    return handler, fake_sender


@pytest.mark.asyncio
async def test_auto_pay_flow_402_verify_replay() -> None:
    calls: list[str] = []
    sender_calls: list[tuple[str, int]] = []

    async def fake_sender(pay_to: str, amount_atomic: int, network: str, asset: str) -> str:
        sender_calls.append((pay_to, amount_atomic))
        assert pay_to == PAY_TO and amount_atomic == 1000
        return "0x" + "ab" * 32

    transport = httpx.MockTransport(_handler(calls))
    client = CofferClient(
        wallet_key="0x" + "22" * 32,
        payment_sender=fake_sender,
    )
    client._http = httpx.AsyncClient(transport=transport)
    resp = await client.get("https://api.test/paid")
    await client.aclose()

    assert resp.status_code == 200 and resp.json()["paid"] is True
    assert ("POST /v1/x402/verify") in calls
    assert len(sender_calls) == 1


@pytest.mark.asyncio
async def test_dry_run_stops_before_broadcast() -> None:
    calls: list[str] = []
    sent: list[int] = []

    async def fake_sender(pay_to: str, amount_atomic: int, network: str, asset: str) -> str:
        sent.append(amount_atomic)
        return "0xtx"

    transport = httpx.MockTransport(_handler(calls))
    client = CofferClient(wallet_key="0x" + "22" * 32, dry_run=True, payment_sender=fake_sender)
    client._http = httpx.AsyncClient(transport=transport)
    resp = await client.get("https://api.test/paid")
    await client.aclose()
    assert sent == []  # nothing broadcast
    assert resp.status_code == 402  # original 402 returned with decision note
    assert resp.headers.get("x-coffer-decision") == "dry-run"


@pytest.mark.asyncio
async def test_spending_ceiling_refuses_overpriced_offer() -> None:
    calls: list[str] = []

    async def fake_sender(pay_to: str, amount_atomic: int, network: str, asset: str) -> str:
        raise AssertionError("must not broadcast over ceiling")

    transport = httpx.MockTransport(_handler(calls))
    client = CofferClient(wallet_key="0x" + "22" * 32, max_payment_usd_atomic=999, payment_sender=fake_sender)
    client._http = httpx.AsyncClient(transport=transport)
    resp = await client.get("https://api.test/paid")
    await client.aclose()
    assert resp.status_code == 402
    assert resp.headers.get("x-coffer-decision") == "over spending ceiling"


@pytest.mark.asyncio
async def test_no_wallet_returns_402_untouched() -> None:
    calls: list[str] = []
    transport = httpx.MockTransport(_handler(calls))
    client = CofferClient()  # no wallet
    client._http = httpx.AsyncClient(transport=transport)
    resp = await client.get("https://api.test/paid")
    await client.aclose()
    assert resp.status_code == 402
    assert resp.headers.get("x-coffer-decision") == "no wallet configured"


@pytest.mark.asyncio
async def test_unmatched_network_asset_not_paid() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/v1/x402"):
            return httpx.Response(200, json={"verified": True})
        body = json.loads(json.dumps(_402_response().json()))
        body["accepts"][0]["network"] = "tron:mainnet"
        return httpx.Response(402, json=body)

    client = CofferClient(wallet_key="0x" + "22" * 32)
    client._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    resp = await client.get("https://api.test/paid")
    await client.aclose()
    assert resp.status_code == 402  # option for our network absent -> untouched


@pytest.mark.asyncio
async def test_verify_failure_does_not_replay() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/x402/verify":
            return httpx.Response(200, json={"verified": False, "reason": "needs_facilitator"})
        return _402_response()

    client = CofferClient(wallet_key="0x" + "22" * 32, payment_sender=lambda a, b, c, d: _fake_ok(a, b, c, d))
    client._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    resp = await client.get("https://api.test/paid")
    await client.aclose()
    assert resp.status_code == 402


async def _fake_ok(pay_to: str, amount_atomic: int, network: str, asset: str) -> str:
    return "0x" + "cd" * 32


# ── F2: the /v1/x402/verify body is USD + signed, and is proven BEFORE paying ─


def _offer(
    *,
    network: str = "eip155:8453",
    asset: str = "USDC",
    amount_atomic: str = "10000",
    extra: dict | None = None,
) -> dict:
    option = {
        "scheme": "exact",
        "network": network,
        "asset": asset,
        "maxAmountRequired": amount_atomic,
        "payToAddress": PAY_TO,
    }
    if extra is not None:
        option["extra"] = extra
    return option


def _challenge(*options: dict) -> httpx.Response:
    return httpx.Response(402, json={"x402Version": 1, "accepts": list(options)})


@pytest.mark.asyncio
async def test_verify_body_carries_amount_usd_and_a_signed_intent() -> None:
    """$0.01 of USDC (10000 atomic) is sent as ``amount_usd`` — never ``amount``."""
    seen: list[dict] = []
    sent: list[int] = []
    handler, fake_sender = _capture_verify_handler(seen, sent)

    client = CofferClient(wallet_key="0x" + "22" * 32, payment_sender=fake_sender)
    client._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    resp = await client.get("https://api.test/paid")
    payer_address = client._wallet.address
    await client.aclose()

    assert resp.status_code == 200 and sent == [10000]
    assert len(seen) == 1, seen
    body = seen[0]
    assert body["amount_usd"] == 0.01
    assert "amount" not in body, f"atomic amount key leaked into the verify body: {body}"
    assert body["transactionHash"] == "0x" + "ab" * 32
    assert body["payer"] == payer_address

    # The intent is real: the server-side scheme recovers this very payer.
    from eth_keys import keys as eth_keys

    from coffer._engine.intent import payment_intent_digest

    digest = payment_intent_digest(
        body["paymentId"], body["transactionHash"], body["network"], body["asset"], body["amount_usd"]
    )
    raw = bytearray(bytes.fromhex(body["intent_signature"].removeprefix("0x")))
    raw[64] -= 27  # eth_account emits 27/28; eth_keys wants the recovery id
    recovered = eth_keys.PublicKey.recover_from_msg_hash(digest, eth_keys.Signature(bytes(raw)))
    assert recovered.to_address().lower() == payer_address.lower()


@pytest.mark.asyncio
async def test_verify_amount_uses_the_offers_own_decimals_and_unit_price() -> None:
    """An 18-decimal asset is priced from ``extra`` — never assumed 6 decimals."""
    seen: list[dict] = []
    atomic = 3_333_333_333_333  # ~1/100 WETH at 3000 USD/unit
    expected_usd = atomic / 10**18 * 3000.0

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/x402/verify":
            seen.append(json.loads(request.content))
            return httpx.Response(200, json={"verified": True, "payment_id": "pid-w"})
        if request.headers.get("X-Payment-ID"):
            return httpx.Response(200, json={"ok": True})
        return _challenge(
            _offer(
                asset="WETH",
                amount_atomic=str(atomic),
                extra={"decimals": 18, "usdPerUnit": 3000.0},
            )
        )

    async def fake_sender(pay_to: str, amount_atomic: int, network: str, asset: str) -> str:
        return "0x" + "ef" * 32

    client = CofferClient(wallet_key="0x" + "22" * 32, asset="WETH", payment_sender=fake_sender)
    client._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    resp = await client.get("https://api.test/paid")
    await client.aclose()

    assert resp.status_code == 200, seen
    assert seen[0]["amount_usd"] == pytest.approx(expected_usd, rel=1e-12)


@pytest.mark.asyncio
async def test_unquotable_offer_is_refused_without_broadcasting() -> None:
    """No decimals/price for the offer => no verify body => NO payment sent."""
    sent: list[int] = []

    async def sender(pay_to: str, amount_atomic: int, network: str, asset: str) -> str:
        sent.append(amount_atomic)
        return "0x" + "aa" * 32

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/x402/verify":
            raise AssertionError("an unbuildable verify body must never be POSTed")
        return _challenge(_offer(network="eip155:9999"))

    client = CofferClient(wallet_key="0x" + "22" * 32, network="eip155:9999", payment_sender=sender)
    client._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    resp = await client.get("https://api.test/paid")
    await client.aclose()

    assert sent == [], "funds moved for a payment that could never verify"
    assert resp.status_code == 402
    assert resp.headers.get("x-coffer-decision") == "cannot build verify payload"
