# Synthetic P0 restore entry point

The owner-controlled caller supplies a typed approval, policy configuration, a pinned public verification key and the expected preceding statement hash. None of those inputs are read from the archive as authority. The joint entry point is `centaurion.restore_gate.restore_handoff`. The workspace fixture CLI alone is not the governed entry point and is not for arbitrary user repositories.

1. Verify the signed in-toto statement and the exact bounded artifact snapshot.
2. Check the statement's event, workspace, approval, policy, and parent context against trusted caller inputs. Validate the synthetic artifact separately.
3. Require both external policies to allow the exact approval and artifact digest.
4. Atomically consume the event and approval IDs in an already-provisioned host-owned SQLite journal. Missing, invalid, locked, or unsafe journal files must fail closed. Never auto-recreate a missing journal during import.
5. Check approval expiration again, then restore only into a fresh host-selected destination. Use the same verified bytes, not a second file read.

A failed restore after reservation does not unconsume anything. For an authorized retry use a fresh separately approved handoff. The host must keep the journal, trust configuration, executable paths, and destination parent in a private directory outside the portable artifact. A journal rollback, multi-host reservation or trusted host compromise is outside this single-host fixture: do not infer distributed or production replay resistance. This entry point does not issue approvals or run model, provider or external tool operations.

A final P0 claim requires one run using real Cosign, Cedar and OPA exports at pinned versions, plus evidence that denials leave destination unchanged. Unit tests with mocked adapter results do not count as that run. See the alpha scenario registry for separate P1 and cross-machine evidence.
