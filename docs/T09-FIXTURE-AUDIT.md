# T09 synthetic guarded restore audit

The T09 fixture uses the same guarded restore entry point as P0. Trust pins,
destination, journal, required policy version, and typed approval are host-selected.
The packet supplies only the signed fixture files. Before any restore can run,
the gate verifies the signed statement, the exact workspace bytes, the host
approval's artifact and context, and the same pinned policy snapshot in both
Cedar and OPA. It then commits the approval/event reservation and a dispatch
receipt in one SQLite transaction. If that commit fails, restoration does not begin.

The receipt records the approved principal/action/workspace, event and approval
identifiers, approval expiry, exact policy version, both allow results, accepted
statement and parent-link digests, pinned signer public-key fingerprint, and
artifact digest. A separate terminal row records the result. Untrusted denials
use only fixed stage names without packet identifiers. No token, exception dump,
path, raw signature/key bytes, workspace content, or transcript is recorded.
The audit reader is read-only, paginated, for a trusted host only, and the same
owner-controlled private SQLite file is used. Do not copy it with a portable
handoff. Never initialize over an existing replay journal. This is a new schema
for newly provisioned fixture journals; a prior schema without the audit table
fails closed. Production migration is not provided.

An authorized dispatch row without a terminal result is **unknown**, never
success and never permission to retry. A filesystem write and a terminal SQLite
write cannot be made atomic here. A failed restore can leave a partial fixture,
so remediation must use an independently authorized new approval rather than
reusing a reservation or resetting the journal. Initialization failure, policy
failure, and inability to create the joint replay/audit row all stop dispatch.
Local privacy assumes a trusted owner and directory. This is an append-only
application protocol, not an externally anchored, signed, distributed audit
ledger. Parent-link retention does not validate ancestors; host identity,
centrally issued approvals, provider handoff, journal replication, and protection
from a hostile host administrator are outside this fixture.

## Reproduce

Use the pinned Python, Cosign, Cedar and OPA versions installed by
[the guarded-restore workflow](../.github/workflows/p0-restore.yml). Set
`CENTAURION_TEST_COSIGN`, `CENTAURION_CEDAR`, and `CENTAURION_OPA` to the
trusted executable paths, then run:

```shell
CENTAURION_LIVE_RESTORE_TEST=1 CENTAURION_LIVE_POLICY_TEST=1 python -m unittest discover -s tests -v
```

The exact-head CI evidence includes runtime versions and tests. The live T09
marker is emitted only after the clean restore reproduces all six Git fixture
checks, a new process reloads the authorization and result linkage, and
tampered fixture bytes/signature, host-binding mismatch, expired approval,
unauthorized principal, unavailable policy engine and replay all fail closed.
Use the run's public job/runner identity, source SHA, and evidence artifact to
identify the test; no public signing log receives the disposable fixture keys
or payload. Do not count T09 beyond this synthetic threat model.
