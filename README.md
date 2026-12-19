# Centaurion Meta-Harness

Sovereign, headless infrastructure for cross-machine and cross-harness agent portability, durable cognitive state, workspace continuity and policy-governed execution.

Centaurion owns agent state; execution harnesses are replaceable. Target alpha 50%, prototype 80%, release candidate 90%, full defined benchmark 100%. Mandatory security and recovery gates cannot be waived.

## Architecture
- L1: Claude Code, Codex CLI, Google Gemini/Antigravity; DeepSeek and Microsoft Freehand candidates (exact identities pending).
- L2: canonical state gateway, adapters, MCP, A2A, ACP candidate, JSON Schema, capture/export/restore/resume, loss reporting.
- L3: self-hosted DeltaDB (feasibility pending), Git fallback; LangGraph and LangChain with PostgreSQL.
- L4: PostgreSQL, Git, Cloudflare R2, encrypted backups and independent off-provider copy.
- L5: Cedar, OPA/Rego, Sigstore, in-toto, append-only audit, OpenTelemetry; LangSmith optional.

## Evidence
Prior conversation reported a 6/6 local Git restoration baseline; reproduce with retained logs before granting verified benchmark credit. No live cross-machine integration established.

See [Mission](MISSION.md), [PRD](PRD.md), [Agent instructions](AGENTS.md), [Provenance](docs/PROVENANCE.md), [Benchmark](benchmarks/ACCEPTANCE-CRITERIA.md). Public repository: synthetic fixtures only; never commit secrets or real transcripts.
