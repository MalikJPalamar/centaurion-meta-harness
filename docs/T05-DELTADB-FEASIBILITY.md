# T05 feasibility: Zed DeltaDB self-hosted recovery

**Disposition (2026-12-20 UTC): blocked, not executed; no T05 score.**  
T05 means an actual self-hosted DeltaDB instance restores both a transcript and
the exact workspace on a second machine. Documentation, multi-device vendor
sync, a Delta Personal Runner, and a provider-neutral backup are not substitutes.

## Identify the product and deployment entitlement

The candidate is **Zed Industries Delta**, the collaborative workspace at
[delta.dev](https://delta.dev/), and its **DeltaDB** thread/worktree engine.
The [vendor technical description](https://delta.dev/blog/fine-grained-version-control-for-agents)
models thread events and uncommitted file edits as CRDT deltas, with a
local SQLite replica and Git commits as base versions. It explicitly describes
a vendor multi-tenant Cloudflare deployment and single-tenant deployments in
a customer's own Cloudflare account. This is not the unrelated
[`delta-db/deltadb-server`](https://github.com/delta-db/deltadb-server) or
[`nbdd0121/DeltaDB`](https://github.com/nbdd0121/DeltaDB).

The [official self-hosting page](https://delta.dev/deltadb)
and [pricing page](https://delta.dev/pricing) provide a vendor contact route,
not a public self-serve server installer, entitlement, or price for this lab.
The available public client/CLI is not a server distribution. No general-access
AWS self-host package or customer backup/restore runbook was verified. Treat
any proposed AWS route as unavailable for qualification until confirmed by
the vendor with a versioned, supported package.

**License:** [Delta Product Terms](https://delta.dev/terms) §§1–2 and the
[Zed General Terms](https://zed.dev/terms) §§2.2–2.4 distinguish the
product access grant from separate licenses on included open-source components.
The public [Delta Claude Code integration](https://github.com/zed-industries/delta-claude)
is AGPL-3.0-only; that applies to the integration, not the DeltaDB backend.
No public backend license or redistribution grant was verified. Obtain an
explicit lab deployment entitlement and the relevant software/license terms
before assuming permission to operate or distribute the server.

## What the public surfaces do and do not establish

| Surface | Documented | Unproven for T05 |
| --- | --- | --- |
| [DeltaDB](https://delta.dev/deltadb) | Tracks conversation and eligible file edits between Git commits, syncs replicas, and can rewind a thread and its files. | Fresh server restore from customer-held backup; unchanged Git index and worktree state. |
| [Hosted storage](https://delta.dev/docs/privacy-and-security/data-storage) | Vendor service stores file/Git/history/checkpoint data in R2; active synchronization uses SQLite-backed Durable Objects; metadata uses KV/D1. | Which services, identity, keys and backup media are customer-controlled under the single-tenant contract. A local replica and hosted retention are not an independent backup. |
| [Delta CLI](https://delta.dev/docs/cli/get-started#read-a-conversation) | `thread show` reads a full transcript as JSON; workspace commands can mount a worktree and preview merge patches. The CLI is in beta and runs on the Delta client. | A supported full-fidelity database export/import, including exact snapshots, parent lineage, Git index, permissions, and replay state. Reading transcript JSON is not a restore procedure. |
| [Plugin guide](https://delta.dev/docs/cli/build-a-plugin) | Versioned CLI contract for recording external session events as JSONL; plugins should use documented commands, not access Delta's internal database. | Permission or support to copy/rewrite internal replicas; lossless import/export of a complete backup across new backend installations. |
| [Personal Runner](https://delta.dev/docs/agents/cloud-runners#run-turns-on-your-own-computer-from-another-device) | Runs a turn on a computer you manage, but normal remote dispatch still requires the synced thread on Delta's servers. | Self-hosted synchronization, identity, or provider-independent recovery. |

Ignored paths and newly created folders can have capture limits; see
[DeltaDB's notes](https://delta.dev/deltadb) and
[CLI worktree guidance](https://delta.dev/docs/cli/get-started#sync-folders-git-doesnt-track).
Do not use the documented override to upload ignored or sensitive content.
Do not infer the Git index is preserved simply because the mounted file looks right.

## Unblock and run the real acceptance test

1. **Obtain a supported version and entitlement.** Ask for the smallest
   customer-controlled lab offering, named release/deployment artifacts,
   license/contract, regions, operator permissions, cost, and supported steps
   for backup, restore and exit. Confirm which authentication/control-plane,
   encryption keys, object storage, logs and backup copies remain with Zed.
2. **Confirm restore material and allowed outbound dependencies.** Require a
   runbook for exporting or backing up history, workspace state and required
   Git objects to a customer-owned location and restoring to a new environment.
   Record what can't be recovered and whether fresh recovery still needs
   Zed-managed sync or an agent-model service. A local thread or copying an
   undocumented SQLite file is not a qualifying procedure.
3. **Run on two approved isolated machines with synthetic data only.** Pin the
   Delta build, platform and verified policy boundary. Seed several ordered
   turns, a known Git base, one staged edit, one unstaged edit and an eligible
   non-ignored untracked file. Preserve expected transcript order and roles,
   base OID, staged and unstaged patch digests, tracked/untracked byte hashes
   and porcelain status.
4. **Restore from the verified backup to a fresh customer-controlled
   deployment.** Do not reuse the original machine or its user cache.
   Compare all seeded state and retain exact versions, redacted environment
   identifiers, commands, digests and evidence of signed-in dependencies or
   loss. If the test depends on a provider-hosted sync record, restores only
   file contents, or cannot prove the original custody boundary, keep T05 open.

## Safe prototype route meanwhile

Keep Git as base/source of truth and retain owner-controlled portable
workspace artifacts plus canonical transcript/decision records in a separate
backup. Build a single signed packet and verify recovery on a fresh machine
with no original provider access before calling that combined workflow
verified. Current [T08](P1-INDEPENDENT-RECOVERY.md) proves guarded independent
recovery of the synthetic Git workspace; [T07](T07-MEMORY-CONTINUITY.md)
separately proves synthetic decision/constraint recovery. Neither is
a real DeltaDB restore or a combined complete agent packet. A separately
authorized vendor-hosted synthetic trial could measure sync or CLI coverage,
but cannot earn T05 credit.

Evidence reviewed: public official architecture, product/plans, terms,
storage and CLI documentation. No signup, contact, installation, service
connection, deployment, paid test, data upload or benchmark against DeltaDB
was performed for this assessment.
