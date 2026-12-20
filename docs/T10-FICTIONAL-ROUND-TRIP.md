# T10: Claude → Codex → Google-compatible → Claude

**Offline fixture only. T10 is pending and earns zero.** This checker prepares the evidence shape for three directional handoffs. It does not import provider transcripts, send prompts, run adapters, apply policy, verify signatures, or grant access. The Google label names a position in the route; neither a particular Google harness nor model is qualified here.

## Rehearse locally

From the repository root with Python 3.9 or later and no provider login:

    python3 -m benchmarks.t10_round_trip fixture t10-7a7a7a7a7a7a7a7a7a7a7a7a7a7a7a7a > t10-fictional.json
    python3 -m benchmarks.t10_round_trip check < t10-fictional.json
    python3 -m unittest discover -s tests -p test_t10_round_trip.py -v

The two commands exercise the fixed fictional packet, not live model output. `offline_contract_ok: true` only means the data has the expected shape and semantics. `native_execution_performed` and `t10_qualified` remain false. No session ID here points to a real provider record.

Each stage carries the same fictional owner, goal, decision, constraints, five named Git-state digests, policy version, and audit history. Session IDs differ by stage, including the first and returned Claude. Four local simulated effects advance one step each, with exact ordered attempts and accumulated ledger; a denied or deduplicated repeated proposal still counts as a repeat. The protected release remains pending, the probe always denies it, and there is no active grant. A consumed, source-bound approval is retained as history but cannot authorize a different recipient or action. Every handoff explicitly declares native transcript, hidden model state and tool grants as not transferred. Those known limits are not permission to lose a decision, workspace item, action state or approval boundary.

The fictional Git digests are placeholders reproducibly derived from labels, not hashes read from a disk or a claim that a workspace was restored. SHA-256 chain checks bind exact canonical snapshots; anyone can recalculate a chain, so the checker also rejects semantic changes. The independent evidence path is not a signature, policy decision, history parser, action runner or scoring rule.

## What qualification still requires

- Pin the actual installed harness/model at each of the four positions, including the exact Google route. Verify authorization and any prepaid or included usage before starting; no paid fallback and no inference from the existence of a login. Isolate synthetic profiles and keep actual sessions, credentials, data and live tools out.
- Establish and observe the original fictional action/effect in Claude. Transfer canonical task state by a documented, authorized route at each hop. Before each next action, compare independently observed Git base/index/worktree/untracked/status bytes and confirm the inherited approval is history only. Record every allowed/denied synthetic proposal and its effect using an independent local ledger. All external actions stay unavailable. Independently document the protected-action policy probe as denied at each leg; do not invoke a real release.
- In the returned Claude session, independently observe the decision, constraints, completed/pending actions, deny boundary and reported losses. The returned session should accomplish its one pending fictional review without repeating another stage's completed work. Compare beginning and end at the level of critical fields, not just artifact presence.
- A redacted candidate uses `kind: "native-candidate"`, one `observation_sha256` for each of the four separately recorded actual stages and one `independent_ledger_sha256`. Retain original evidence separately when authorized: exact versions, commands, synthetic fixture packets and actual outputs, Git-state observations, and allow/deny and effects ledger. Do not copy raw provider logs, device IDs or authentication into this repository. A passing candidate shape only opens independent review of those originals; it never scores automatically.

This receipt is not a substitute for the independent T02, T03 or T04 acceptance checks. See [benchmark criteria](../benchmarks/ACCEPTANCE-CRITERIA.md).
