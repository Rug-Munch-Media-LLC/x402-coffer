lite-chain-indexer: current state, decisions, and open work (2026-09-29)

SCOPE (binding, operator-stated): the indexer indexes WALLETS and BLOCKCHAINS. It is an indexing substrate, not an intelligence product. OUT of scope here: crypto news, KOL trending, named-scammer registries, social sentiment, risk scoring, entity clustering — those belong to RugBrain. Out of scope also: score/risk flags on the indexer side.

GIT POLICY (final, operator-corrected twice):
- forgejo = PRIMARY, PUBLIC. There is NO `origin` remote — anything resolving a merge-base from `origin/main` silently fails.
- gitlab = mirror, PRIVATE. codeberg = mirror, PRIVATE. rad = Radicle, the DECENTRALIZED mirror for the OPEN-CORE public tier (NOT "dark", NOT the private tier).
- Subagents NEVER push. They commit in their own agent-lane. The LEAD harvests, runs gates, makes one integration commit, then pushes that to every remote.
- Before calling a push complete, check BOTH directions on EVERY remote: `git rev-list --count <remote>/main..HEAD` and `git rev-list --count HEAD..<remote>/main`. Mirrors diverge and hold real fixes.
- Mirrors are real write targets: gitlab and codeberg each held production fixes (hyperliquid reorg staging, reconcile-window clamp, whole-pool head read) that the primary branch lacked, and pushed twice as non-fast-forward before this was learned.

lite-chain-indexer HEAD 8552346, pushed to forgejo + gitlab, in sync (0/0). codeberg 49 ahead / 4 behind, all 4 content-verified present or superseded — aligning it needs a one-time FORCE-PUSH, which is the operator's call.

HARD RULES that keep recurring:
- max 200 lines/file (prefer <=50), one module = one function, deps flow DOWN (api/ -> query/ -> storage/ -> config/), no god objects.
- No production monkeypatch. No bare except without a log or raise. No f-string logging.
- Ratchets are SHRINK-ONLY (structure, antipatterns, monkeypatch, mypy-budget, deptry, vulture). Fix code, never raise a baseline.
- `ruff --fix` repo-wide on a size-ratcheted repo WILL silently break the gate on files you were not editing. Re-run check-structure after every sweep.
- A gate that fails in UNDER A SECOND is an invocation bug, not a finding. Three real examples: pip-audit passed `--severity high` which its version rejects; trufflehog could not bound its scan range (used `origin/main`); deptry used `set -o pipefail` under dash. All three read as real failures and none was.
- lefthook runs `run:` blocks under `sh` (dash) — no process substitution, no bash arrays, no pipefail.
- A test double whose signature mirrors the code-under-test rather than the real collaborator permanently conceals signature bugs. That is how a dead BigQuery lake tier shipped: every fake matched the broken call. Assert `inspect.signature(fake) == inspect.signature(real)`.

ARCHITECTURE (the two-lane split, operator-requested):
- context-crypto = crypto CODING. 2.13M code chunks, exploits-as-code, playbooks, gotchas, skill routing, agent dispatch. Weak flank: code graph degraded (get_code_snippet 44% fail, search_graph 30%, trace_path 45%).
- rugbrain = crypto INTEL. 353k points: news 161k, scam_intel 108k, known_scams 27k, social 17k, wallet_profiles 40k. `rugbrain-api` LIVE on 127.0.0.1:8012, auth via RMI_RAG_API_KEY in /srv/secrets/rugbrain.env. Ingestion timers all last_result=success. Weak flank: domain blacklists only — can say "ether24.info is a scam domain", cannot say "0xabc is a scammer" because there are no entity EDGES.
- `docs/RAG-MCP-BOUNDARY.md` in the rugbrain repo already reached the measured verdict: "the MCP ↔ RAG boundary is CLEAN. The duplication is RAG-internal."
- The existing `rugbrain/src/rugbrain/mcp_bridge` is the WRONG DIRECTION for this goal: it is "RugBrain -> RMI Codebase MCP", letting rugbrain answer CODE questions. What is still needed is a native INTEL MCP in the rugbrain repo.
- metaMCP is the aggregator: 383 tool schemas across 4 namespaces (code 108, ops 106, research 78, audit 91). Its `metamcp-code` 108 are context-crypto 69 + serena 30 + zoekt 7 + context7 2 — the SAME tools already present directly. Enabling it alongside direct entries adds ~270 duplicate schemas billed on every request. Policy: "ONE surface per capability". Front door should be metaMCP with per-role namespaces, direct entries retired.

SUPERMEMORY POSTMORTEM (2026-09-29, why the tool kept vanishing):
1. The `supermemory` TOOL is not the plugin. The tool is an MCP server. There is NO supermemory entry in the opencode `mcp` block (24 servers, none matching "super"). That is why the tool is absent and why calling it returned "unavailable tool".
2. `opencode-supermemory@2.0.15` is a PLUGIN (package.json: `opencode: {type: plugin, hooks: [chat.message, permission.ask, event]}`, exports `SupermemoryPlugin`). It injects memories into chat; it is not the tool.
3. The plugin was absent from node_modules; it is now installed (added to package.json + `bun install`). `bunx ... install` is interactive and stalls, so avoid it.
4. The plugin resolves its server as SUPERMEMORY_API_URL -> SUPERMEMORY_BASE_URL -> fileConfig.baseUrl -> credentials -> https://api.supermemory.ai. Nothing set the first two, so it silently fell through to the CLOUD. Set `baseUrl: http://127.0.0.1:6767` in /root/.config/opencode/supermemory.jsonc — config-level, no env plumbing needed.
5. `supermemory.service` is ACTIVE on :6767 ("supermemory . local") with 481 MB persisted at /var/lib/supermemory, including a real `api-key` file. gopass `supermemory_api_key` was 0 bytes; now populated with the local key (byte-verified).
6. UNRESOLVED: the local server 404s on /v3/search, /v3/documents, /v3/memories, /v4/memories — the exact paths the plugin calls — even with a valid bearer, and under every prefix tried (/api, /v1, /supermemory, /rag). The binary contains those route strings and honours SUPERMEMORY_MCP, which is NOT set in /opt/supermemory/env. Next diagnostic: set SUPERMEMORY_MCP and re-probe, or capture a real request trace from the plugin rather than more inference.

TOOL SURFACE (config, /root/.config/opencode/opencode.jsonc):
- `tools` block disables: context7* (FIXED -> true, server verified alive), metamcp-*, pry-mcp*, rugmunch-data*, searxng*, tavily-mcp*, and 6 b2-storage admin/read tools. context7 tools now surface correctly.
- Skills via context-crypto WORK (skills_for, load_skill both return content), but ROUTING IS BROKEN: a Python/ClickHouse ratchet task returned `gate-dex-market` and `gate-exchange-transfer` — matched on the word "gate". Response says `route: keyword`, not embed. rerank is available (deepinfra) and master_skills has 4,495 entries, so the embed lane should engage and does not.

MEM0 and GRAPHITI: not deployed. No service, no repo, no config. No Neo4j (7474/7687 closed). mem0 exists only as a Composio/Rube skill doc. Graphiti would be the entity-EDGE layer rugbrain lacks; it is not running and cannot be "in unison" until deployed.

GOPASS: real paths are nested; flattening the tree with `tr -d` loses the path and makes every lookup return empty. `github/*` holds ~12 PAT tokens, all of which returned 0 bytes on `gopass show -f <flattened-name>`; the real paths are under `github/`. gh is not authenticated and no github remote exists.

OPEN WORK, ranked:
1. Rotate the Infura key at the provider. The literal is gone from the working tree but it is in git history in a PUBLIC repo. No code can do this.
2. Diagnose why the local supermemory server 404s the plugin's own API paths; then add the supermemory MCP entry so the tool actually exists.
3. Fix context-crypto skill routing so it uses embed+rerank instead of keyword.
4. Build the native rugbrain intel MCP in the rugbrain repo (routes unknown; read the live OpenAPI from :8012 with RMI_RAG_API_KEY rather than guessing).
5. Measure which providers absorb RPC calls and how much a free source could have served — the operator is getting Infura notices while on freemium, and the usage tracker already holds the data.
6. `retention.py:109`: an absent table scores healthy, so a ClickHouse read returning zero rows exits "RETENTION OK". Same shape as the dead lake tier, but a missing table IS correct on a fresh deploy, so it needs a policy call.
7. 46 mypy errors remain, budgeted 46, ratchet shrink-only. The `ParquetApi` **kwargs workaround exists only because check-antipatterns counts `self` at a 5-arg threshold; teach that ratchet to skip Protocol bodies and the last cli/_export.py error clears.
8. tests/test_critical_paths.py's two failures are NETWORK-dependent, not timing: _refresh_demand_enabled() force-enables dex so cycle 2 fires live eth_getLogs while the tests mock fetch_transfers and never fetch_swap_events. Needs a demands= injection seam.