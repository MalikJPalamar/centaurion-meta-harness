# T07: Recover every seeded decision and constraint

The [T07 acceptance criterion](../benchmarks/ACCEPTANCE-CRITERIA.md) asks
whether every fixture decision and constraint is recovered. This benchmark uses
a normal, dependency-free CLI and a synthetic fixture with 3 decision records,
4 constraints and 2 facts. One decision supersedes another; the retired
decision, source event identifiers and ordering must survive even though only
the new value is active. The versioned memory subdocument can be placed under
`memory` in the canonical agent-state document. This benchmark does not
create or claim to restore the complete agent-state envelope.

```sh
python3 benchmarks/t07_memory_continuity.py
```

The benchmark starts three independent CLI processes. A SQLite source exports
the canonical JSON bytes. The parent copies those bytes and verifies the
digest, removes the source, then imports to a separate JSON Lines adapter.
The transfer file is removed before the third process reopens the destination
and rebuilds the active decisions, constraints and facts. The parent compares
all nine full records with the checked-in seed and the active context with an
independent explicit reference map. Negative cases confirm failure on stale
session selection, changed bytes, rehashed invalid lineage, duplicate keys,
attempted overwrite, and corrupted destination. Neither adapter restores a
real provider session or runs actions.

The expected SHA-256 is obtained from the known synthetic fixture and kept
separate from the transferred file. It detects unintended change; it is not a
signature or authorization decision. This fixture uses caller-controlled
temporary directories and is not the signed import path from P0. Keep it
separate from live data, credentials, and production sessions.

## Evidence and bounds

Local synthetic execution (Linux x86_64, Python 3.12.16, SQLite 3.55.0):
**16/16 checks passed**, **9/9 seeded records matched**. The fixture SHA-256
was `f0856b0b7998682a98a89ff740ebcd49f6dd1864d138adb0b3aa4404c1ece16b` and
the canonical transferred bytes were
`306be0d3861f1d18d81c037a8d5eb59dbe81117c4b7450a777c5df195ec1b405`.
The GitHub workflow records the exact source revision, file digests, runner
versions, process IDs, and check results as `synthetic-t07-evidence`. Its
actual run is separate evidence; the presence of the workflow is not proof.

No external dependencies beyond the Python standard library (PSF License,
with standard `sqlite3` backed by SQLite, public domain). GitHub workflow
actions are pinned by commit in the workflow.

This exercises the repository's synthetic T07 decision/constraint recovery
criterion on one machine with separate processes and different fixture
adapters. It does not show two physical machines, vendor harnesses, LangGraph
checkpoint resumption (T06), a remotely forced outage, or a full provider
round-trip.
