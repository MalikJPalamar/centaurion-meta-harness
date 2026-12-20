# Centaurion Meta-Harness

Sovereign, headless infrastructure for cross-machine and cross-harness agent portability, durable cognitive state, workspace continuity and policy-governed execution.

Centaurion owns agent state; execution harnesses are replaceable. Target alpha 50%, prototype 80%, release candidate 90%, full defined benchmark 100%. Mandatory security and recovery gates cannot be waived.

## Architecture
- L1: Claude Code, Codex CLI, Google Gemini/Antigravity; DeepSeek and Microsoft Freehand candidates (exact identities pending).
- L2: canonical state gateway, adapters, MCP, A2A, ACP candidate, JSON Schema, capture/export/restore/resume, loss reporting.
- L3: self-hosted DeltaDB (feasibility pending), Git fallback; LangGraph and LangChain with PostgreSQL.
- L4: PostgreSQL, Git, Cloudflare R2, encrypted backups and independent off-provider copy.
- L5: Cedar, OPA/Rego, Sigstore, in-toto, append-only audit, OpenTelemetry; LangSmith optional.

## Local operator rehearsal

Run the [synthetic-only operator rehearsal](docs/OPERATOR-REHEARSAL.md) to check a signed workspace restore, audited replay refusal, and separate memory recovery from one CLI. It does not change benchmark credit or enable production access.

## Native recovery qualification

The [T02 runbook and redacted receipt checker](docs/T02-NATIVE-RECOVERY.md) prepare a same-harness two-host experiment without touching existing sessions. T02 is not yet qualified.

## Evidence
The synthetic-fixture benchmark is **6/10 (60%)**: T01, T03, T06, T07, T08 and T09. The [retained 2026-12-19 scorecard](benchmarks/evidence/2026-12-19-alpha-50.md) records the original five gates; the [independently reviewed native T03 receipt](benchmarks/evidence/2026-12-20-t03-native.md) records the bounded Claude-to-Codex canonical-context handoff. T02, T04, T05 and T10 remain pending. Native transcript import, two-host native recovery, self-hosted DeltaDB recovery and production readiness have not been verified.

See [Mission](MISSION.md), [PRD](PRD.md), [Agent instructions](AGENTS.md), [Provenance](docs/PROVENANCE.md), [Benchmark](benchmarks/ACCEPTANCE-CRITERIA.md). Public repository: synthetic fixtures only; never commit secrets or real transcripts.
