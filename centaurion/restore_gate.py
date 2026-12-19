"""Host-only guarded entry point: verified synthetic restore and private audit."""

from datetime import datetime, timezone
from pathlib import Path

from .policy_gate import PolicyGate, RestoreApproval, RestoreRequest, VerifiedRestoreFacts
from .provenance import HandoffContext, verify_handoff
from .replay_journal import (
    AuthorizationReceipt, JournalDenied, record_denial, record_outcome, reserve,
)
from .workspace_fixture import restore_verified_fixture, validate_bundle_bytes


class RestoreDenied(RuntimeError):
    """No restore was approved by this gate."""


def restore_handoff(
    *,
    artifact: Path,
    statement: Path,
    signature_bundle: Path,
    destination: Path,
    journal: Path,
    cosign: Path,
    trusted_key: Path,
    trusted_key_sha256: str,
    policy_gate: PolicyGate,
    approval: RestoreApproval,
    expected_policy_version: str,
    parent_statement_sha256: str | None,
):
    """Bind the host approval, policy result, signed bytes, and replay receipt.

    All paths controlling host effects are owner-selected. A reservation is
    permanent even if the outcome is unavailable or the restore reports failure.
    """
    if type(approval) is not RestoreApproval or type(approval.request) is not RestoreRequest:
        record_denial(journal, "host_request_denied")
        raise RestoreDenied("A host-resolved typed approval is required")
    request = approval.request
    if request.action != "restore":
        record_denial(journal, "host_request_denied")
        raise RestoreDenied("This entry point only restores synthetic fixtures")
    try:
        expected = HandoffContext(
            event_id=request.nonce,
            workspace_id=request.workspace,
            approval_id=approval.approval_id,
            policy_version=expected_policy_version,
            parent_statement_sha256=parent_statement_sha256,
        )
        verified = verify_handoff(
            artifact, statement, signature_bundle,
            cosign=cosign, trusted_key=trusted_key, trusted_key_sha256=trusted_key_sha256,
            expected=expected,
        )
        if verified.artifact_sha256 != request.artifact_sha256 or verified.context != expected:
            raise RestoreDenied("Verified artifact is outside the approved request")
    except (ValueError, RestoreDenied):
        record_denial(journal, "signature_or_binding_denied")
        raise
    try:
        validate_bundle_bytes(verified.artifact_bytes)
    except ValueError:
        record_denial(journal, "fixture_schema_denied")
        raise
    result = policy_gate.evaluate(
        request,
        VerifiedRestoreFacts(
            signature_verified=True,
            schema_valid=True,
            approval=approval,
            replay_detected=False,  # Durable reservation below is authoritative.
            asserted_at=datetime.now(timezone.utc),
            expected_policy_version=expected_policy_version,
        ),
    )
    if (result.allowed is not True or result.code != "allow"
            or result.policy_version != expected_policy_version
            or result.evidence != {"cedar": "allow", "opa": "allow"}):
        record_denial(journal, "policy_denied")
        raise RestoreDenied("Policy did not permit restoration with verified evidence")
    try:
        reserve(
            journal, approval_id=approval.approval_id,
            event_id=request.nonce, artifact_sha256=verified.artifact_sha256,
            receipt=AuthorizationReceipt(
                principal=request.principal, action=request.action, workspace=request.workspace,
                expires_at=approval.expires_at.astimezone(timezone.utc).isoformat(),
                policy_version=result.policy_version,
                statement_sha256=verified.statement_sha256,
                parent_statement_sha256=verified.context.parent_statement_sha256,
                signer_key_sha256=trusted_key_sha256,
                cedar=result.evidence["cedar"], opa=result.evidence["opa"],
            ),
        )
    except JournalDenied:
        record_denial(journal, "reservation_denied")
        raise
    if datetime.now(timezone.utc) >= approval.expires_at:
        record_outcome(journal, "expired_before_dispatch", approval_id=approval.approval_id)
        raise RestoreDenied("Approval expired before dispatch")
    try:
        restored = restore_verified_fixture(verified.artifact_bytes, destination)
    except Exception:
        # A failed restore can leave a partial destination; keep the reservation.
        record_outcome(journal, "restore_failed", approval_id=approval.approval_id)
        raise
    record_outcome(journal, "restore_verified", approval_id=approval.approval_id)
    return restored
