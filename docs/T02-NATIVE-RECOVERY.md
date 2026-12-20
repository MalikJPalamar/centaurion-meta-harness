# T02: same-harness native recovery qualification

**Status: pending; no T02 credit.** This receipt contract is the Git handoff for a future
two-host experiment. It does not import provider state, run a provider, install anything,
or assert that a native session was transferred.

## Which route is supported?

| Candidate | Direct evidence | Decision for this benchmark |
| --- | --- | --- |
| Claude Code CLI | Anthropic's [Manage sessions](https://code.claude.com/docs/en/sessions#resume-a-session) explicitly supports `claude --resume <transcript-path>` on an absolute `.jsonl` path. Its plain-text `/export` is not that artifact. [Settings](https://code.claude.com/docs/en/settings) documents a separately scoped `CLAUDE_CONFIG_DIR`. | First candidate. The MacBook Pro's isolated local help/version probe confirmed **2.1.346** (the local help lists ID/name, not paths). File resume on that binary and availability of an identical build on a second authorized machine still need verification. |
| Codex CLI | Pro local probes confirmed **0.176.0**. [App Server docs](https://learn.chatgpt.com/docs/app-server) describe stored-thread-ID resume and native history paging. The installed CLI’s generated protocol schema marks an explicit rollout `path` unstable; supplied `history` is marked Cloud-only / do not use. | Do not use either unstable field, synthesize or copy private rollout directories, or treat a Remote client on another device as independent recovery. No supported independent import route is established here for the pinned CLI. |

Official Claude Code documentation explains that transcript JSONL entries are an internal representation
and may change with versions. Treat the **native file as opaque** and use the supported resume command,
not a hand-built JSONL file or a custom parser. [Claude Code's CLI reference](https://code.claude.com/docs/en/cli-reference)
documents settings and safe mode. A version match is necessary in this plan but does not prove resume.

## Future bounded run (not authorized by this document)

1. Identify two separately authorized hosts. Check the existing binaries with `--version` and `--help`
   in an empty configuration. Pin both to the same build and note platform, version, tested Git
   revision and independent per-run host attestations. Do not copy a login, install anything, or
   use another seat to work around limits. If no approved matching host or authorized native
   turns are available, stop with this row pending.
2. On the source, only after an authorized native fixture run is available, use a throwaway
   execution/config directory and exclusively fabricated content. Give the run a unique random
   `t02-<32 lowercase hex>` marker, an unambiguous decision and pending marker. Close the source
   before continuing. Use only its one explicitly identified native JSONL file; no home-directory
   collection, personal logs, auth files, account metadata, credentials, or live sessions.
   Verify the exact transferable record is in the approved synthetic scope before any copy.
   If a transcript contains unrelated records, do not redact-and-rewrite an internal file;
   restart with a genuinely clean fixture or stop.
3. Independently capture the synthetic Git base, staged/index patch, unstaged/worktree patch,
   untracked content manifest, and porcelain status. Store a SHA-256 digest of each exact byte
   stream (including the LF after the base OID and NUL-referenced paths if used). Compare those
   five digests before starting any next turn. Transfer only the explicitly approved fixture
   files; verify the native JSONL digest on the target **before** handing it to the CLI.
4. On the approved target use a fresh configuration/working directory and the provider's
   documented absolute-file resume, in safe mode with execution and external tools restricted
   under the operator's approved controls. Do not paste the missing transcript/context into a
   fresh prompt. Via native readback establish the prior ordered fixture messages and any
   synthetic call/result markers are visible. Hash an independently observed ordered list of
   their stable fixture values encoded identically on both hosts, not a byte-for-byte copy of
   the source observation. If a separate authorized continuation turn is done, check recall of
   the pending marker and decision **without resupplying them**. An opened view, pretty export,
   reported transcript ID, or a Remote attachment alone is not enough.
5. Where a bounded local synthetic effect is part of the authorized source test, check an
   independently maintained fixture ledger before source shutdown, at the target before
   continuation, and after the target returns. Expect the same effect key once at all three
   points and no unexpected effects. This is a fixture check, not an exactly-once effect
   guarantee for live systems. Never schedule, post, or invoke a real tool against accounts.
6. Retain private original fixture evidence only under the test authorization, and publish
   **only the redacted candidate receipt or a summary**. Use digests of independent evidence
   envelopes and per-run host attestations; never a serial number, machine name, user ID,
   IP address, transcript sample, or raw device ID. A trustworthy reviewer must verify those
   private originals and decide whether the acceptance criterion is met.

## Receipt checker (no provider or machine access)

    python3 -m benchmarks.t02_native_receipt template > t02-synthetic-receipt.json
    python3 -m benchmarks.t02_native_receipt validate < t02-synthetic-receipt.json
    python3 -m unittest discover -s tests -p test_t02_native_receipt.py -v

The unchanged template intentionally fails validation. After the approved experiment, replace
the placeholders only with independently observed metadata. The checker validates exact field
names, pinned harness/route, distinct **claimed** observations, identical pre-resume artifact SHA-256,
ordered prior-event digest, each Git-state digest, and once-only fixture ledger counts. It accepts a
complete shape for review only. It cannot authenticate host identity, assert a native load happened,
or award T02 credit. Do not pipe a transcript to this tool; input is a redacted JSON receipt, never
a session artifact.

**Remaining gate:** verify availability and authorization of a matching second host; obtain an
authorized, disposable synthetic native CLI run with target resume/continuation and real
two-host workspace/transcript observations. Do not substitute Git-only portability (T01),
offline fixture restore (T08), or a simulated transcript for T02. See the [project scorecard](../README.md) for the current total; T02 remains pending.
