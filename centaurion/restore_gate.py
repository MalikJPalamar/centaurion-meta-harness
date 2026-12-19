"""One guarded entry point for the synthetic P0 workspace importer.

Approval and trust configuration must be resolved by the trusted host, not
decoded from the handoff. This module has no live harness or tool dispatch.
"""

from datetime import datetime, timezone
from pathlib import Path

from .policy_gate import PolicyGate, RestoreApproval, RestoreRequest, VerifiedRestoreFacts
from .provenance import HandoffContext, verify_handoff
from .replay_journal import reserve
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
    """Bind approval, verified bytes and policy before durable one-time dispatch.

    Destination and journal are host-selected paths in owner-controlled
    directories. Journal reservations are never released automatically, even
    when restore fails. Only an independently authorized new approval can retry.
    """
    if not isinstance(approval, RestoreApproval) or not isinstance(approval.request, RestoreRequest):
        raise RestoreDenied("A host-resolved typed approval is required")
    request = approval.request
    if request.action != "restore":
        raise RestoreDenied("This entry point only restores synthetic fixtures")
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
    validate_bundle_bytes(verified.artifact_bytes)
    result = policy_gate.evaluate(
        request,
        VerifiedRestoreFacts(
            signature_verified=True,
            schema_valid=True,
            approval=approval,
            replay_detected=False,  # The journal below is the authoritative atomic replay check.
            asserted_at=datetime.now(timezone.utc),
            expected_policy_version=expected_policy_version,
        ),
    )
    if result.allowed is not True:
        raise RestoreDenied("Policy did not permit restoration")
    reserve(
        journal, approval_id=approval.approval_id,
        event_id=request.nonce, artifact_sha256=verified.artifact_sha256,
    )
    if datetime.now(timezone.utc) >= approval.expires_at:
        raise RestoreDenied("Approval expired before dispatch")
    return restore_verified_fixture(verified.artifact_bytes, destination)
