# Operator rehearsal: local prototype entry point

A repeatable first-run check for the approved, **synthetic-only** Sovereignty control-plane slice.
One command creates the checked-in fixtures, signs and guards a synthetic workspace transfer,
reopens the restored Git workspace and its audit, refuses a repeated authorization, and restores
nine fixed synthetic memory records in a separate store. It does not import user data, operate a
provider, contact a production system, request permissions, or install software.

## Prerequisites and commands

Use a non-root POSIX account in the repository checkout, with Git 2.29+, Python 3.11+ (CI 3.12.12)
and independently installed, verified binaries at explicit absolute paths: [Cosign
v3.1.7](https://github.com/sigstore/cosign/releases/tag/v3.1.7), [Cedar CLI
4.14.1](https://crates.io/crates/cedar-policy-cli/4.14.1), and [OPA
1.11.0](https://github.com/open-policy-agent/opa/releases/tag/v1.11.0). These are Apache-2.0
upstream tools. The P0 workflow documents pinned downloads and hashes for its Linux runner.
On macOS, verify against the corresponding platform assets; do not copy Linux executables.
The commands use only the Python standard library. The preflight checks versions and refuses
insecure or missing paths, but does not replace independent verification of binary provenance.

    COSIGN=/absolute/path/to/verified/cosign
    CEDAR=/absolute/path/to/verified/cedar
    OPA=/absolute/path/to/verified/opa
    parent="$(mktemp -d)"
    python3 -m centaurion.prototype doctor --cosign "$COSIGN" --cedar "$CEDAR" --opa "$OPA"
    python3 -m centaurion.prototype rehearse --cosign "$COSIGN" --cedar "$CEDAR" --opa "$OPA" \
      --output "$parent/run1"

A successful execution writes one JSON receipt to stdout and to the fresh output folder.
It reports exact versions, six Git fidelity checks, audit binding, denial of a reused approval,
and nine recovered memory records. The fixtures are inspectable:

| Path under the output | What it contains |
| --- | --- |
| restored/ | Fresh Git repository with the fixed staged, unstaged, and untracked content |
| host/audit.sqlite | Owner-private single-host audit database; one dispatch and a refused replay |
| host/rehearsal-signer.pub | Public trust input for this rehearsal only |
| input/ | Fixture bytes, in-toto statement, and message-signature bundle |
| memory.jsonl | Reopened synthetic memory store, separately digest-checked, not signed |
| receipt.json | Redacted success evidence, no fixture contents, no private keys |

The disposable signing key is generated in temporary storage and never retained or printed.
The demo sets its own synthetic host approval; that is deliberately **not** a production approval
issuer, key trust onboarding path, or general-purpose way to import a packet. The CLI passes the
signed workspace through the actual guarded entry point and uses a separate exact-byte check for
the fixed memory seed. The memory is not covered by the signed workspace statement.

Choose an owner-controlled parent not writable by others. Existing output paths are refused;
a failed new run can leave partial synthetic output but no success receipt. Inspect it only as
rehearsal data and use a new path for the next run. Do not copy the host journal into a live host.
Explicit offline proof is covered by T08; this single-host rehearsal does not assert OS-level
network isolation or native session portability.

## Verification and shared Git handoff

The existing P0 workflow exercises the exact public CLI with real pinned engines, checks the
receipt against persisted output, retries the same output path to prove it is unchanged, and
publishes only the sanitized doctor and success receipts plus the existing CI evidence.
The passing run ID, not the presence of the workflow, is proof.

The repository's verified synthetic baseline remains **5/10**; this changes usability, not score.
For work resumed in another chat, start with the live PR and exact CI receipt rather than assuming
a local or production install. The next score-bearing experiment is T02 on two authorized
hosts with a deliberately synthetic native session, then T03 and T04. Demonstrate exact transcript
and workspace continuity and no duplicate effect at each native boundary. Production additionally
needs operator-owned trust and approval issuance, secure retention, rollback/observability,
and qualified live-provider boundaries before deployment.
