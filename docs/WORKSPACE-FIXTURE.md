# Synthetic workspace fixture CLI

This P0 lower-level fixture exercises capture, validation and restore on the fixed synthetic T01 Git
base/index/worktree/untracked state. It is not a general exporter, an execution gateway, or an identity,
approval, or provenance verifier. It never accepts a source checkout. It never imports or applies
bundle-provided patches: it reconstructs the known fixture by writing fixed allowed filenames and uses
the captured patches to compare fidelity. No actual transcripts, provider accounts, or credentials are read.

## Run

Requires POSIX Python 3.9+ (standard library only) and Git 2.29+ on a standard system executable path.
Run from the checkout root. The bundle and workspace destination must not exist.

    scratch="$(mktemp -d)"
    python3 -m centaurion.workspace_fixture capture "$scratch/t01.json"
    python3 -m centaurion.workspace_fixture validate "$scratch/t01.json"
    python3 -m centaurion.workspace_fixture restore "$scratch/t01.json" "$scratch/restored"
    python3 -m unittest discover -s tests -p 'test_workspace_fixture.py' -v

Restore checks exact Git base, staged patch and index, unstaged patch, tracked bytes, untracked bytes and
status. Capture creates a private-mode file. Restore creates a fresh directory, never replaces an existing
one, and will not create it for validation failures. If Git subsequently fails, a partial *new synthetic*
directory may remain for diagnosis; no user directory is cleaned up or modified by the tool.

The bundle holds a fixed format ID, v0.1 canonical agent-state subset and bounded artifact map. Its
workspace digest binds the canonical artifact JSON. Validation independently reconstructs the known
fixture and compares the entire bundle: recalculating the checksum on different content is insufficient.
Only a bounded regular file is read; symlink, FIFO, duplicate keys, unexpected fields and altered fixture
values are refused. This safe fixture path neither accepts nor verifies external signed state. A later
general restore must go through the policy and signer verification gateway, bind a state digest and trusted
identity, and enforce anti-replay outside this module.

A cross-machine claim needs the bundle produced on machine A and independently validated and restored
on machine B with both machine classes, source revision, exact Git/Python versions, both receipts and
bundle digest recorded. Repeat runs on one machine do not establish that claim.
