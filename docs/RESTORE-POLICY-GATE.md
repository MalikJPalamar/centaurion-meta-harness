# P0 restore policy gate

The gateway evaluates a request with Cedar and OPA. Cedar answers whether the
identity can act on the target. Rego applies the integrity, approval and replay
constraints. The Python boundary requires both affirmative decisions, strict
booleans and exact, fresh, scoped approval facts. Missing binaries, timeouts,
malformed responses and policy version drift deny. Cedar evaluation diagnostics
after an affirmative decision also deny. Subprocess output is not included in
the returned evidence.

This is an **evaluation-only** component. Owner-controlled code must verify the
signature and exact artifact digest, validate the schema, authenticate the
approval and resolve the action identity, and do an atomic nonce claim against a
durable store before any protected side effect. Do not copy boolean facts or
expected policy versions out of a bundle. A successful evaluation observes
replay state; it does not reserve anything, give the caller a capability or
replace authorization at execution time. Preserve `policy_version` and the
decision for an owner-private audit receipt. A caller that cannot establish any
of these outside facts must not restore.

`centaurion.policy_gate.PolicyGate` accepts explicit, trusted absolute paths to
the pinned binaries. Construct `RestoreRequest` with the exact principal,
action, workspace, artifact SHA-256 and one-use nonce. Provide
`VerifiedRestoreFacts` from the verifier with a timezone-aware assertion time and
a deployment-pinned version from `policy_version()`. A verified
`RestoreApproval` must bind an equal request and an unexpired time. The
fingerprint covers both policy files and the required versions. `evaluate()`
returns `PolicyDecision(allowed, code, policy_version, evidence)`; only
`allowed is True` is an affirmative decision. The shipped Cedar policy
permits only the fictional `fixture` principal, `restore` action and
`synthetic` workspace.

## Reproduce

Adapter-only tests (mocked engine contracts, no network):

```sh
python3 -m unittest discover -s tests -p test_policy_gate.py -v
```

Pinned, independent real-engine matrix (run only after explicitly provisioning
trusted binaries; the live test fails rather than skips if explicitly enabled
and either binary cannot run):

```sh
CENTAURION_LIVE_POLICY_TEST=1 \
CENTAURION_CEDAR=/absolute/path/to/cedar \
CENTAURION_OPA=/absolute/path/to/opa \
python3 -m unittest discover -s tests -p test_policy_gate.py -v
```

- Cedar CLI **4.14.1**, Apache-2.0, [upstream source](https://github.com/cedar-policy/cedar/tree/v4.14.1/cedar-policy-cli). Upstream Rust minimum is 1.89. For an isolated build with Rust already installed: `cargo install --locked --version 4.14.1 --root /owner-selected/tool-root cedar-policy-cli`.
- OPA **1.11.0**, Apache-2.0, [upstream release and checksums](https://github.com/open-policy-agent/opa/releases/tag/v1.11.0). Linux amd64 static asset SHA-256: `53451e1d1362dbb11d6703c159b05de5cd18278fa4aee0b75a0b9590d573fd0a`; select and verify the corresponding official asset for other platforms.

Initial evidence (2026-12-19, Linux x86_64, Python 3.12.16): 14 adapter tests
passed; the live test was skipped because the two pinned engines were not
available in the attached sandbox. This does **not** qualify T09, establish
actual signature/replay protection or permit importing real user data.
