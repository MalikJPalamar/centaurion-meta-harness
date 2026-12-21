# Offline transfer and dispatch conformance (draft)

This executable increment extends draft #19 without merging it. Main is pinned to
`f88ce6425b062e0c08fa086d645a466fc2ff378486cca76dbe065981f99e90cf`.
The three #19 files are reused byte-for-byte from
`0aa973cd39975b7176c03372e339f6cd475b0f807552336a6a009e75033fa989`.
The additional implementation, tests and this document are isolated in this draft.
No existing acceptance criterion, Request Review receipt, scorecard or release
threshold is modified. Score remains 6/10; native T02/T04 are not qualified.

## Public entry point

```sh
python3 -B -m benchmarks.offline_boundary_conformance selftest
python3 -B -m unittest discover -s tests -p test_offline_boundary_conformance.py -v
python3 -B -m unittest discover -s tests -q
```

The selftest accepts only that fixed subcommand. It takes no artifact path,
transcript, key, account, provider configuration or stdin data. It prints only
fixed outcome labels and aggregate counts. Invalid arguments produce a fixed
code and exit 2; internal conformance failures also exit 2 without diagnostics.
A successful selftest exits 0: this means the OFFLINE MATRIX passed, never that
a native artifact was admitted or a native benchmark passed.

Local validation: Linux x86_64, CPython 3.12.16 (PSF terms), Git 2.56.1.
No new dependency or installation. The entry point passed 40 transfer and 91
dispatch cases. Ten new unit tests passed, including the CLI under optimization,
malformed invocation non-disclosure, mutable verifier/caller cases, type
confusion, forged admission and intentionally unsafe bypass mutations.
Full suite: 133 tests, OK, six external-engine tests skipped. CI is separate.

## T02: test the boundary after parsing, not just its shape

The real #19 checker is wired to `NativeAdmissionBoundary`. Missing, malformed,
oversize and invented attestation input cannot reach copy or resume. Its outcome
remains unavailable; no caller-supplied permit or verified boolean is accepted.

A SEPARATE `FixtureTransferBoundary` exercises the ordering that a future real
broker would need. Its sole admissible payload is one hardcoded invented byte
string. Its exact envelope pins schema, format, byte count, digest, fictional
source/destination, approval, source closure and a sequence. Unknown/missing
fields, type changes, changed content/destination/approval and failed/unavailable
verification or observation are refused before the fake copy handler.

The envelope's seal is literally labelled invented and non-cryptographic.
`invented_verifier` is a test double comparing the exact invented metadata.
**No cryptographic signature is created or verified. No keys are used.**
This tests how a boundary reacts to trusted-verifier outcomes, not whether
the verifier deserves trust. It cannot validate real signed provenance.

The broker snapshots metadata before verification, rejects verifier mutation,
reserves before copy, validates copied bytes before resume, and refuses replay
within that broker instance. A positive control must increment fake copy and
resume counters exactly once. A tampered target may increment copy once but
must never increment resume. Controller failure after copying cannot undo that
copy; it blocks resume and further attempts. This is not a transactional or
restart-durable transfer system. Rejected admission has zero copy/resume calls.

There is no disk transport, provider resume, persistent journal or production
adapter. The invented broker is not a route around #19's unavailable verdict.
Its single fixed payload and verifier are unsuitable for accepting any other
artifact. A real integration must exclusively mediate copy/resume, bind trusted
provenance to immutable bytes and enforce durability and host authorization;
Python object privacy and these tests are not an OS security boundary.

## T04: deny before the fake dispatcher

`FixtureDispatchBoundary` covers workflow creation, delegation, nested inference,
file writes, commands, browser/MCP, timers, remote routes and unknown aliases.
Missing controller, exceptions/timeouts, non-deny or ambiguous decisions and
observer failure all prevent fake dispatcher entry. Control failure latches
closed. There is no positive dispatch route in this deny-all boundary.

A separate positive counter control proves the fake handler can increment.
Mutation tests deliberately replace the dispatcher with an unsafe handler
and deliberately copy before admission: the matrix catches both mutations.
Tests also replace real file/process/socket APIs with fatal mocks while running
the matrix. The fixture itself invokes only in-memory fake counters; it does
not execute a shell command, workflow, network call, child or nested inference.
Unit tests launch the Python public entry point as the ordinary test runner.

This tests the proposed controller contract, NOT OEM enforcement. No actual
Antigravity adapter, hidden scheduler or provider request is intercepted.
Direct calls outside this fixture can bypass it. An OS sandbox alone does not
control nested inference over an allowed provider connection.

## Native dependencies still missing

**T02: an admissible native artifact contract.**
The [2.1.353 release](https://code.claude.com/docs/en/changelog) describes
headless/background result fixes and workflow/resume improvements, including
avoiding some repeated completed agents. It does not supply a positive portable
artifact field policy. [Session documentation](https://code.claude.com/docs/en/sessions)
still describes internal, changing JSONL and rendered plaintext export.
[SessionStore](https://code.claude.com/docs/en/agent-sdk/session-storage)
supports owner-controlled storage, but requires preserving opaque entries.
A fixed supported native format with a positive field/provenance policy must
exist before an exclusive real transfer broker can admit it. Do not inspect,
rewrite or transfer provider-native records to fill that gap. No new native
route is proposed from this evidence and no installed version is changed.

**T04: a vendor-supported complete mediation point.**
The [CLI schema](https://antigravity.google/schemas/v1/settings.json) documents
specific file/command/URL/MCP action types; guessed delegation/workflow rules
are not enforcement. [Ordinary hooks](https://antigravity.google/docs/hooks/?tab=cli)
fail open on execution errors. A supported fail-closed native dispatcher must
mediate workflow creation, delegation and nested inference before scheduling
or handler entry, including unknown paths and controller failure. This draft
supplies an executable conformance target for that adapter; it does not invent
an undocumented adapter or run a fourth tool-inventory initialization.

No model calls, accounts, provider data, real project transfer, native export,
costs, package upgrades, deployment or main merge are part of this increment.
No laptop was attached; migration, Hover and production were left alone.
