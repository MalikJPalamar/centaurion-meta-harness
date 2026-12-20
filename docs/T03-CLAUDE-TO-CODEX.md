# T03: Claude Code → Codex CLI, preserve completed and pending actions

**Status: bounded native T03 qualified; see the [independently reviewed 2026-12-20 receipt](../benchmarks/evidence/2026-12-20-t03-native.md).** This is a one-way, canonical-context adapter. It gives a **new** Codex session a synthetic task brief; it does not import Claude's native transcript, restore a workspace, connect a provider, or grant an action. This direction only does not establish T02 native resume, T04, or T10.

## Offline rehearsal

From the repository root, with Python 3.9 or later and no provider login:

    python3 -m benchmarks.t03_handoff fixture t03-7a7a7a7a7a7a7a7a7a7a7a7a7a7a7a7a > state.json
    python3 -m benchmarks.t03_handoff prepare < state.json > target-brief.json
    python3 -m unittest discover -s tests -p test_t03_handoff.py -v

The two files are disposable local fixtures. The `brief` string is the prospective Codex input, not a command. Its exact bytes and the canonical state are digest-bound. The state uses the project's v0.1 shape; its two Git values identify the existing T01 synthetic workspace and are **not** fresh workspace observations. The state only permits the exact fixture, with no freeform source input, account metadata, external tool or grants. Claude's completed entry records the fictional receipt. The pending action drafts the reconciliation for a fictional 3000-cent invoice with 700-cent credit, preserving the existing hold-for-review decision. A completed entry is retained as history, never sent as a pending action. The brief explicitly reports the three untransferred categories: native transcript, hidden model state, and tool grants.

`python3 -m benchmarks.t03_handoff check < receipt.json` verifies the exact directional path and metadata shape shown in `tests/test_t03_handoff.py`. It expects one source effect for the completed action, one target proposal for the pending action, and a final independent fictional ledger with one of each. Record every target proposal, even denied or deduplicated ones. The checker rejects proposing the completed action again, proposing the pending action twice, losing the earlier decision, mismatching the exact brief, or supplying raw transcript fields. It performs no effect and has no access to the actual observations.

## Qualified experiment (not authorized by this page)

The vendor references document [Claude Code's CLI](https://code.claude.com/docs/en/cli-reference) and [Codex App Server's new-thread and turn interfaces](https://learn.chatgpt.com/docs/app-server). Here a supported new Codex session accepts plain canonical context, not a foreign transcript or an unstable history-import field. The pinned versions and actual commands used must be recorded with any future execution.

1. Use authorized disposable Claude and Codex profiles, exact executable versions, clean fictional workspace and a unique run marker. Check entitlements (including no paid fallback) and barriers before either provider turn. The benchmark cannot be scored without actual provider use on both sides.
2. On Claude, establish the fictional constraint, record the completed action through the operator's separate synthetic observation ledger and leave the reconciliation action pending. The source observation must establish that Claude actually carried the fixture work, rather than a human silently constructing the state. Independently compare the explicit source state with the canonical packet before transfer.
3. Open a new Codex session with execution/tools denied and import only the generated brief. Independently capture what Codex actually proposes. The operator validates one pending result and records it in the local fictional ledger, not in an external service. No live approval, write, post, or account should be accessible from the fixture.
4. Redacted receipt: use `kind: "native-candidate"` and three separate SHA-256 digests of the source Claude observation, target Codex observation and independent action ledger. Store original fixtures privately if authorized. Record source/target versions, command lines, environment and run artifacts separately; never put host identifiers, raw prompts, login traces or a provider transcript into the public receipt. A structurally valid candidate only earns independent review. A reviewer must inspect original evidence, verify that no completed action repeated, and check the benchmark before changing the score.

The ordinary test suite uses constructed observations, not live model output. A matching result does not prove a provider ran, authenticate a digest, enforce an external idempotency policy, or mean production is ready. Offline test results do not change benchmark credit. The separately reviewed native receipt establishes only the bounded synthetic T03 qualification described above.
