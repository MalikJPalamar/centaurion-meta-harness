# Mock-only egress hardening draft

Based on exact PR #25 head 07525274389bfa3ad8a9b24b27c1b5015efbdc3954cb205d370a1837757b2ed5.
No criteria, score, SDK configuration, old stage.py or reviewed-ipc.py is changed.
The engine is now wired into the isolated role graph; see INTEGRATED-REVIEW.md for integration and limits. It remains mock-only.
There is no DNS, AF_INET socket, Google destination, auth-header/key path or native pass.

## Reproduce

    python3 -B benchmarks/antigravity-relay-staging/test_hardened.py

Python 3.12; standard library and OpenSSL CLI for ephemeral fictional certificates only.
No dependency installation is needed. The fake-only GitHub job runs the same test entry
point in a digest-pinned Python 3.12.12 container with network none, uid 65532, read-only root,
no capabilities, no new privileges, bounded resources, and a disposable /tmp. It mounts only
these two source files and ephemeral fixture certificates. No secrets/tokens or host workspace
are mounted into that container. CI performs anonymous public checkout with permissions {}.
No fake key is committed or uploaded as an artifact. Standard public Ubuntu runner only.

Local pure binding tests pass; this cloud denies AF_UNIX creation (EPERM), so it cannot execute
the TLS suite. First draft CI ran 13/13 tests successfully at 799b4721e3a5103004da4e0380a04efc98f4332222169a409bc636356dfde778,
job 158902255425 / run 51424797022. The updated exact-head CI is authoritative for the expanded
suite; do not infer its result from the presence of the workflow or this earlier run.

## Implemented boundaries

- Owner-provisioned SQLite state must already exist as an owner-private regular file in a
  private directory. Egress commits a unique run AND unique plan binding with synchronous FULL
  and fsync before any connect. It cannot initialize/reset state itself. Replay, missing state,
  symlinks, storage failure, process crash, lost response and ambiguous outcomes never rearm.
- Frozen Plan stores immutable body bytes, expiry and owner digest. Independently supplied owner
  and source digest pins are checked before admission. Fixed fictional Codex source provenance,
  run, observed-at freshness, source closure, report-only hold, completed/pending action,
  fresh-approval-required, no active grants, exactly one prior effect and five workspace hashes
  are required. Unknown metadata, model/route/body/identity/source substitution is rejected.
  The fixture is deliberately synthetic; caller-supplied pins are not signer authentication.
- Health is checked before reserve/connect, after connect/handshake and immediately before one
  sendall. A watchdog latches observed loss, checks expiry/overall deadline and shuts down the
  socket. Checks also gate bounded response reads. After the first application write, any loss
  is spent/unknown; it is not a claim that a transmitted request can be recalled.
- Strict bounded HTTP framing: header-line/aggregate limits, duplicate header rejection,
  Content-Length XOR chunked, chunk/count/body limits, no trailers/compression/redirect,
  no ambiguous close-delimited body, bounded SSE events, duplicate/NaN JSON rejection, no
  function-call parts, exact fictional model/result semantics and no trailing bytes.
- Tests exercise actual TLS with hostname/CA verification, one first-use winner, database
  reopen after real os._exit(79), health loss both roles at phase boundaries, observed loss
  inside connect, controller loss inside an actual delayed handshake, post-write loss,
  storage fsync failure, JSON and chunked-SSE success, malformed/oversized/truncated/tool
  responses, immutable/fresh source binding and no-network route construction.

## Review and integration still required

1. Review this exact engine and tests independently; no independent safety acceptance is
   implied by its author's passing tests. Guard's phase callback and healthy callable are
   trusted test/supervisor wiring, never candidate-supplied callbacks. A Plan may be constructed
   by Python host code, so that code remains trusted; it is not an unforgeable authority token.
2. Review the integration in integrated.py and the integrated workflow. The new image uses
   independent owner, broker, egress state and process-loss role challenges. The original #25
   staging helpers remain intact; the integrated driver is now the image entry point.
3. Current fixture witnesses are invented and source digests bind only that fiction. For a live
   candidate, a separately approved positive field adapter must bind fresh observed native
   Codex source, actual canonical brief, five measured Git snapshots and independent ledger.
   No raw provider logs, session state, credentials or account metadata may enter these files.
4. Health-files helper uses a one-second lease; watchdog polls every 10ms and transport has a
   bounded timeout. This proves denial once failure is OBSERVED at the tested boundaries, not
   instantaneous detection of an unobservable controller death. Actual controller/observer
   process-loss timing, lease semantics and socket ownership/closure must pass the frozen
   criteria in the private role-isolated setup. Do not claim this gap is solved by a prompt,
   a healthy flag, a lease file or a successful unit test. No weaker criterion is introduced.
5. Parser accepts only an intentionally narrow fictional schema/model. It is not yet a parser
   for all Google response fields, usage metadata or legitimate streaming variants. A reviewed
   positive real-response contract and model pin evidence are still needed, without adding an
   inference or fallback request. Any unsupported response consumes the attempt and stops.
6. No real egress architecture, private runner or entitlement has been qualified by this patch.
   Real transport needs separately enforced exact Google peer/port/SNI/CA/path, no retry,
   redirect, alternate endpoint or credential exposure; safe failure must consume the run.
   Existing contradictory Free-tier/Prepay-required evidence stays blocking. Public CI remains
   entirely fake. No live attempt or billing action is enabled by this draft.
