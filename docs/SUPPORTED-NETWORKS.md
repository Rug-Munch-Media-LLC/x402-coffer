# Supported networks and assets

This is the truth for clients, agents and bots. `SUPPORTED_ASSETS` is a
**catalogue**; a 402 challenge advertises an entry only when BOTH gates pass:

1. a receiving wallet is configured (`X402_WALLET` or `X402_NETWORK_WALLETS`), and
2. a real verification path exists. For `eip155:*` that means an `EIP7702_RPC`
   entry; Solana and TRON have their own verifiers.

An advertised option the server cannot verify is never offered (F5).

## Verifiable by default

| Network | CAIP-2 | Assets | Verifier |
|---|---|---|---|
| Base | `eip155:8453` | ETH, USDC, USDT, WETH | EIP-7702 receipt (`https://mainnet.base.org`) |
| Ethereum | `eip155:1` | ETH, USDC, USDT, WETH | EIP-7702 receipt (`https://eth.llamarpc.com`) |
| Arbitrum | `eip155:42161` | ARB, ETH, USDC, USDT, WETH | EIP-7702 receipt (`https://arb1.arbitrum.io/rpc`) |
| Solana | `solana:mainnet` | SOL, USDC, USDT | SPL `transferChecked` RPC verifier |
| TRON | `tron:mainnet` | TRX, USDT | TRC-20 verifier (advertised only with a TRON payTo) |

## Catalogued but NOT advertised by default

| Network | CAIP-2 | Why not offered | How to enable |
|---|---|---|---|
| Optimism | `eip155:10` | no default EIP-7702 RPC | set `X402_EIP7702_RPC_10` |
| Polygon | `eip155:137` | no default EIP-7702 RPC | set `X402_EIP7702_RPC_137` |
| Base Sepolia | `eip155:84532` | no default EIP-7702 RPC | set `X402_EIP7702_RPC_84532` |
| Ethereum Sepolia | `eip155:11155111` | no default EIP-7702 RPC | set `X402_EIP7702_RPC_11155111` |

These networks remain in `SUPPORTED_ASSETS` as configuration targets. They are
not payable until a verifier is configured — a challenge that advertises them
would let a client move funds into a payment the server cannot verify.

## Not supported

- **Bitcoin / BTC** — no verifier and no payTo address format in this protocol
  implementation. Adding it to the asset table without a real verifier would
  recreate F5; it needs a dedicated verifier first.
- Any EVM chain absent from both the RPC map and the env overrides.
- Any network without a configured receiving wallet.

## Reporting credit

The F1/F2/F4/F5 hardening in this release was prompted by a private,
responsible vulnerability report from **0xSCSamurai (dappconsulting)**.
Thank you for the pinned reproduction and the honest severity calibration.
