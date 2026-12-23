# Integrated mock-only role harness — independent review required

Base: #25 07525274389bfa3ad8a9b24b27c1b5015efbdc3954cb205d370a1837757b2ed5,
plus #26's tested hardened engine. No frozen acceptance criteria or score change.

The Docker image now starts integrated.py: the actual owner, compiled SDK worker, independent
broker, independently durable egress, local TLS mock and read-only audit roles. stage.py and
reviewed-ipc.py are retained unchanged as reviewed helpers, not used as the old egress driver.
The public entry is .github/workflows/antigravity-integrated-relay.yml. Reproduce its entire
role graph with Docker; unit entry remains python3 -B test_hardened.py. No live URL/key input.

Per case the trusted owner creates a fresh fictional Codex witness, canonical body, digest pins
and expiry in an exclusive plan volume, read-only to all other roles. The witness kind is
fictional-only. It fixes source closure, report-only decision, completed receipt, pending review,
fresh-approval hold, no active grants, one effect and five synthetic workspace fingerprints.
The source digest is present in the actual compiled SDK prompt. Both broker and egress reload
and positively validate the immutable plan and witness. No receipt is mistaken for real Codex
observations. Source fixtures are not provider logs or native conversation transfers.

The native target uses the exact SDK 0.1.24 compiled runtime through the retained configuration:
no built-ins, custom/MCP/subagent/workflow/skills/hooks/triggers or implicit finish tool; static
wildcard deny, one model-call budget and zero retries. Its one wire request must pass retained
exact native admission. Only the explicitly allowed SDK session/time wrapper is removed; the
approved custom system instruction and source-bound prompt are preserved in the canonical
outbound mock request. The native worker independently requires exactly one request, zero tool
calls, no nested trajectories and the expected fictional response. This remains mock inference.

Broker and egress have separate durable databases in separate volumes. A trusted bootstrap
role provisions both; neither service can create/reset a missing database. The broker cannot
mount egress state; egress cannot mount broker state; the SDK sees neither. Egress's reserve
commits/fsyncs before connect. Direct egress races and direct replay are tested independently of
the broker, not merely through its already-consumed permit. Read-only audit compares both
reservations with the TLS mock's independently recorded body digests and receive counts.

Controller/observer run as separate heartbeat container processes. For each, the workflow waits
for an exact phase-reached barrier, SIGKILLs the selected actual process, verifies it stopped,
waits 1.2s for the one-second lease to expire, then releases the blocked transport. Tested points
are reserved, connected, completed handshake, immediately before write, during a delayed actual
TLS handshake, and after write. Logs must show the selected role unhealthy at denial. All
pre-write cases require zero independent TLS HTTP receives; after-write cases require one
receive and permanent spent state. This is a bounded lease/failure-observation contract, NOT
instantaneous detection at the moment of process death. The connected barrier is after the Unix
connect syscall; the unit test additionally injects observed loss inside connect. Blocking real
TCP connect under real process loss is not tested. No TLS request can be recalled after writing.

Twenty role cases: two compiled-SDK JSON/SSE successes, broker and independent egress races,
four bounded response rejection cases (JSON/SSE/tool/framing), and twelve actual process-loss
cases. Every case restarts the actual egress process with its existing store, separately challenges direct egress replay and audits permanent reservation
and exact mock receive counts. Each role has network none, a read-only root, uid 65532,
no capabilities/new privileges, bounded resources and only exact inspected volume mounts.
No host home, Docker socket, cloud metadata/auth, provider account, key or external endpoint
is exposed. No Cloud Shell interaction or assumption is introduced by this patch.

TLS material is locally generated fixture CA/cert data. No real secret, Google endpoint or
public-CI native call exists. All HTTP TLS is over Unix sockets. JSON/SSE parsing remains a
strict positive fictional schema, not a claim of general Google response compatibility.
The normalized fake response delivered back to the SDK is not serving-backend attestation.

Remaining review gates before any separate live proposal:
- Independent review of exact integrated source/image/CI evidence and trusted owner/bootstrap
  boundaries, including phase timing, private volume access and the bounded lease semantics.
- Authentic, positively scoped fresh native Codex source observations instead of this witness.
- A private qualified runner and actual Google HTTPS isolation/transport/response contract;
  no public CI real secret. Cloud Shell remains an unqualified candidate with host credentials.
- Positive no-billing entitlement, currently unresolved; no key handling or billing changes.
- Independent review of the eventual actual native result under the unchanged criteria.

No further offline surface expansion is implied. Stop for independent review after CI evidence.
