"""F5 — advertise only networks that can actually verify a payment.

A ``(network, asset)`` pair used to appear in ``accepts[]`` whenever a
receiving wallet existed, regardless of whether a verifier did. A client paid
on-chain and the verify call then died with ``No EIP-7702 RPC for ...`` — the
merchant sold an option it could never settle.

The rule: an EVM network is advertisable only with an ``EIP7702_RPC`` entry
(env-overridable, so a deployment can configure its own); Solana and TRON have
their own verifier paths and keep advertising.
"""

from __future__ import annotations

from coffer._engine.body import build_multi_asset_accepts
from coffer._engine.evm_verify import EIP7702_RPC

OPERATION = "api_access"

#: Networks the canonical asset table lists but the shipped RPC defaults do not.
_UNCONFIGURED_EVM = ("eip155:10", "eip155:137", "eip155:84532", "eip155:11155111")


def _advertised_networks() -> set[str]:
    return {option["network"] for option in build_multi_asset_accepts(OPERATION)}


def test_no_advertised_evm_network_lacks_a_verification_path() -> None:
    """Every advertised EVM network has an EIP-7702 RPC — no dead options."""
    avm_networks = [n for n in _advertised_networks() if n.startswith("eip155:")]
    assert avm_networks, "the EVM acceptance surface must not be empty"
    for network in avm_networks:
        assert network in EIP7702_RPC, f"{network} is advertised without an EIP-7702 RPC entry"


def test_the_three_configured_chains_are_advertised() -> None:
    """Base, Ethereum and Arbitrum have RPCs, so they are offered."""
    assert {"eip155:8453", "eip155:1", "eip155:42161"} <= _advertised_networks()


def test_unverifiable_evm_networks_are_absent() -> None:
    """An EVM network with no RPC entry never appears (checked both directions)."""
    advertised = _advertised_networks()
    unverifiable = [n for n in _UNCONFIGURED_EVM if n not in EIP7702_RPC]
    assert unverifiable, "expected at least one EVM network without an EIP-7702 RPC"
    for network in unverifiable:
        assert network not in advertised, f"{network} has no verifier but is advertised"


def test_solana_and_tron_still_advertise() -> None:
    """Non-EVM chains keep their own verifiers — filtering must not touch them."""
    assert {"solana:mainnet", "tron:mainnet"} <= _advertised_networks()
