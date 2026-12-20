# Draft: source-local T02 transfer admission

Status: **offline proposal; native admission unavailable; no transfer or resume**.
This is a separate prescreen experiment, not a T02 receipt, a passing artifact,
a qualification variant, or a change to the Request Review contract. T02 stays
pending and the verified score stays **6/10**. Existing release thresholds and
mandatory gates remain unchanged. Do not merge this proposal without review.

## Why stop before copying?

A synthetic conversation can coexist with provider-created account or routing
metadata. A claim that the prompt was fictional, a matching digest, or the absence
of token-like strings does not establish that the complete artifact is in scope.
The prescreen must run on the source **before** any transfer staging or upload.
It must never rely on inspecting a copy after it reaches another host.

The [current runbook](../T02-NATIVE-RECOVERY.md) treats native JSONL as opaque,
forbids account metadata in a packet, and forbids redacting and rewriting an
internal file. Anthropic's [session documentation](https://code.claude.com/docs/en/sessions)
describes absolute-file resume and a changing internal JSONL representation.
A rendered plaintext export is not established here as a resumable native artifact.
Those facts do not establish a supported, safely classifiable native schema.
**This draft supports no provider/native artifact format.** No real or deleted
test artifact was inspected to prepare it.

## Executable scope

`benchmarks.t02_transfer_admission_draft` accepts bounded **invented envelope
metadata only**, on stdin. Never pipe a native transcript, archive, account file
or real receipt into it. It opens no artifact or path, invokes no provider, and
contains no copy, upload, resume, callback, plug-in or credential interface.
There is no success code or permit type. Every outcome exits **2**, and stdout
contains one fixed outcome code. No input identifiers, dynamic keys, values,
paths or exception details are emitted. Stderr is empty for input rejections.

The executable is intentionally closed: an unavailable native format or missing
provenance cannot be upgraded by a command-line switch, claimed verification,
environment configuration, or an allow flag in the envelope. The decision
object's copy/resume properties are always false and boolean coercion raises,
so `if check(input): copy(...)` is an error rather than an accidental grant.
A program that deliberately ignores this result remains outside the boundary.

## Pinned invented schema and positive allowlist

The only structurally recognized envelope is
`centaurion/t02-invented-envelope/v1`, scoped to `invented-offline-only`.
Every object requires exactly its listed keys, including nested objects.
Unknown or missing keys, duplicate JSON keys and unknown record/field
inventories are rejected; there is no ignore-extra-fields mode.

| Object | Exact keys / constraints |
| --- | --- |
| Envelope | `schema`, `scope`, `artifact`, `inventory`, `provenance` |
| Artifact metadata | `schema` = `centaurion/t02-invented-records/v1`; `format` = `invented-metadata-only`; integer `bytes` 1..262144; integer `records` 1..64 |
| Inventory item | `kind`, `field_keys`, `count`; count is an integer 1..64 |
| Message inventory | `kind` = `fixture-message/v1`; complete ordered field inventory `["role", "slot"]` |
| State inventory | `kind` = `fixture-state/v1`; complete ordered field inventory `["completed", "pending", "approval"]` |
| Provenance placeholder | Exactly `{"scheme": "unavailable"}`; this cannot verify anything |

The inventory has at most two entries, no repeated kind, and counts must add up
to the declared record total. There are **no actual message/state values**.
Declared sizes/counts are untrusted metadata, not measurements of an artifact.
Envelope input is at most 8192 bytes. Non-UTF-8, malformed/deep JSON, trailing
data, floats, nonfinite values, oversized integer literals and boolean counts
are rejected. Limits describe this invented exercise, not provider compatibility.

Only exact allowlisted record/field inventories survive shape checking.
Account/organization identifiers, credential routes, authentication state,
host identifiers, paths, raw transcripts, provider metadata and arbitrary
unknown fields have no allowed category. Negative tests use fabricated names
and values to exercise these refusals. This is **not a token-pattern scanner**.

Even perfectly shaped invented metadata ends in
`T02_UNAVAILABLE_PROVENANCE`. Unknown native/schema/format requests cannot be
admitted and return `T02_UNAVAILABLE_FORMAT` when otherwise well formed.
A supplied claim such as "verified" is rejected; no caller-controlled boolean,
signature-shaped string or digest substitutes for a trusted verifier. No bytes
are copied, no native resume is started, and no "passing artifact" is produced.

## What would be needed before a real admission route?

These are review prerequisites, not implemented features or authorization:

1. A provider-supported, explicitly pinned complete artifact schema/format and
   export/import route compatible with the unchanged T02 contract. All record
   kinds, nested fields and value domains need a positive scope classification.
   Opaque/unstable provider metadata or required account/routing data means
   **unavailable**, not "clean enough." Do not sanitize an internal file into
   a new claimed native artifact.
2. A bounded source-local reader for only the specifically approved artifact,
   with no transfer side channel. Inventory must be derived from the exact
   bytes locally, not trusted from this envelope. A digest binds bytes but does
   not prove their safety or provenance. Public logging must retain only fixed
   codes or approved aggregate counts.
3. Independent, trusted provenance verification bound to exact immutable bytes,
   schema/format, approved synthetic scope and explicit source/destination
   authorization. Define trust roots and failure/replay behavior; do not accept
   self-attestation or publish private identity through a transparency log.
4. A separately reviewed broker that exclusively mediates both transfer and
   resume, with no alternate adapter/CLI/network route. It must reject absent,
   failed, unsupported, expired, replayed or changed admission before copying,
   and bind target validation to the same admitted bytes before any resume.
   OS-enforced isolation/permissions and bypass tests would be required to
   claim that external software cannot bypass the broker.

No such native format, byte classifier, trusted provenance verifier, admission
capability or exclusive broker is implemented here. Metadata alone cannot prove
the safety of opaque provider bytes. The strongest supported action today is
to keep native admission unavailable and perform **no transfer**.

## Offline verification and limits

Use only the invented inputs embedded in the tests:

```sh
python3 -B -m unittest discover -s tests -p test_t02_transfer_admission_draft.py -v
python3 -B -m benchmarks.t02_transfer_admission_draft < /dev/null
# Expected: T02_REJECTED_MISSING, exit 2.
```

The tests exercise missing/failed/unavailable admission through the actual
stdin entry point. Copy/file/network/process APIs are replaced with fatal
mocks and verified never called. They also verify fixed outputs for malformed
input and path/allow arguments, bounds, positive allowlisting, untrusted
provenance and validation under Python optimization. An import guard prevents
accidental addition of transport/provider/file modules to this tiny draft.

These are **offline regression tests of this entry point**. They do not prove an
OS sandbox, native transcript safety, all-system non-bypassability, an actual
two-host recovery, or 7/10. Any future executable integration needs new review
and tests against its real user entry point; this deny-only exercise must not
be presented as that integration.

Prepared in a fresh cloud checkout from public base
`f88ce6425b062e0c08fa086d645a466fc2ff378486cca76dbe065981f99e90cf`.
Implementation uses the Python standard library (CPython under PSF terms);
no dependencies, installs, provider calls, transfers or OS/account changes
were added. Local verification environment: Linux x86_64, Python 3.12.16,
Git 2.56.1. CI supplies its own exact revision and results; no CI result is
implied by this document.
