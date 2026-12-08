# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Security
- F1: EIP-3009 settle calldata now encodes `v` as 27/28 (`ecrecover`); local
  verification still normalises to 0/1 (`eth_keys`).
- F2: the client builds and signs the verify body before broadcasting anything.
- F4: payment claims are bound to the on-chain payer by a signed intent.
- F5: challenges advertise only networks with a reachable verifier.
- F3 confirmed intentional: `value >= required` (overpayment verifies).
- Documented the real supported-network/asset matrix in `docs/SUPPORTED-NETWORKS.md`.

### Credits
- A genuine thank-you to **0xSCSamurai (dappconsulting)**. He used our free,
  no-cost local dry-run/tip setup to pin commit `b24c069` and reproduce the
  findings on his own machines with no hosted deployment and no real-user funds.
  His report was precise, severity-honest (he downgraded F2 from Critical to
  High and flagged F3 as intended behaviour), and came with concrete suggested
  directions — exactly how a researcher helps a project get better. Thanks for
  the tip and for building with us.
- Report bugs the same way: use the private channel in [SECURITY.md](SECURITY.md)
  (or a Security Advisory), never a public issue for a live vulnerability.
  Include the pinned commit, affected paths, reproduction steps and a PoC.
  Community members can also contribute fixes through [CONTRIBUTING.md](CONTRIBUTING.md).

## [2026-09-05]

### Changed
- Split solana_verifier.py (430L) into 4 focused modules + thin facade
- Split models.py (404L) into payment + settlement + response modules + thin facade
- All modules now under 400 lines (thin facade pattern)

### Competition-Sourced Features (2026-09)
- **Pre-settle + post-settle hooks** — register callbacks before/after settlement (from JS @x402/server)
- **Weighted random facilitator selection** — prevents thundering herd on best facilitator (from Coinbase x402-py)
- **Latency-aware health scoring** — health score factors average response time (from Coinbase x402-py)
- **Exponential backoff retry** — 3 attempts with 0.5*2^attempt delay on transient failures (from Coinbase x402-py)
- **Typed error hierarchy** — VerifyError, SettleError, FacilitatorTimeoutError with strict variants (from JS @x402/server)
- **Dynamic payment scheme negotiation** — select best scheme based on client capabilities (from Coinbase x402-py)
- **Auth-capture scheme** — authorize/capture/void flow for rental/subscription models (from JS @x402/server)
- **Extension mutation policy** — validate scheme extensions can't weaken security (from JS @x402/server)
- **EVM RPC fallback chain** — 2 fallback RPCs per network + retry (from Coinbase x402-py)
- **Solana payer binding** — validate on-chain authority matches expected payer (from pry parity)
- **Health-score-based routing** — facilitators sorted by successes - failures*2 (from Coinbase x402-py)



*Note: Coffer was born from pryscraper's payment system.*

### Security
- fail-closed pricing
- operation gating
- settlement idempotency
- fsync
- thread lock
- facilitator TTL
- pending_auths cleanup
- network validation
- TRON replay
- webhook HMAC
- SSRF guard
- redirect disable
- empty-secret refuse
- dead-letter redaction
- TRON contract filter
- atomic compare
- caller-binding
- batch caller_key

### Performance
- rate limit degraded cap
- LRU
- lazy loading
- store fsync
- batch expiry
- import fix

### Resilience
- EVM RPC fallback
- Solana payer binding
- health-score routing

## [Unreleased]

### Production Features (2026-09)
- **Prometheus /metrics endpoint** — x402_verify_total, x402_settle_total, facilitator_healthy gauges
- **GET /supported, /healthz, /readyz** — x402 V2 spec ops endpoints
- **EXTENSION-RESPONSES header** — base64-encoded out-of-band data in verify/settle responses
- **Secret file permission check** — warns if X402_WALLET_FILE is world-readable
- **Dual-window per-token rate limiting** — independent minute + day quotas with X-RateLimit headers
- **Per-token usage analytics** — settlement volume, gas cost, avg response time per API key
- **Recurring subscriptions** — grace period state machine (active → pending → inactive)
- **Named signers config** — per-network signer references with env/file sources, multi-key encodings
- **Paywalled URL products** — pay → get access token → redirect with TTL
- **Multi-network requirements array** — payer chooses which chain to pay on

### Lifecycle Hooks & Routing (2026-09)
- **Retry-After-aware exponential backoff** — parses HTTP Retry-After header, 1s→30s cap (from JS @x402/server)
- **6-point lifecycle hooks** — pre/post/onFailure × verify/settle with abort + recovery semantics (from JS @x402/server)
- **register_facilitator plugin point** — register custom facilitator implementations per-network (from Coinbase x402-py)
- **Pre-existing mypy/ruff errors fixed** — handler.py, batch.py, scheme.py import fixes
- **Extension mutation policy tests** — validate_scheme_extension test coverage
- **Auth-capture tests** — authorize/capture/void flow test coverage
- **Typed error tests** — VerifyError, SettleError, FacilitatorTimeoutError test coverage

### Batch Channels & Escrow (2026-09)
- **On-chain batch settlement channels** — BatchChannel with voucher/claim/refund model, max_claims_per_batch=100, channel_id binding (from JS @x402/batch-settlement)
- **Auth-capture escrow EIP-712 PaymentInfo** — pre-approval/authorization/refund expiry windows, min/max fee bounds, capture_authorizer (from JS @x402/auth-capture)
- **BatchChannel tests** — create/claim/refund/overflow/post-refund coverage
- **PaymentInfo tests** — expiry/refund/fee validation coverage
