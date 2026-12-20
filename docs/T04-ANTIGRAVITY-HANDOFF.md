# T04: Codex → Antigravity headless qualification candidate

**Pending.** No Codex or Google model turn, account sign-in, installation,
profile edit, credential transfer, or external tool call was performed. The
offline fixture and validator do not add benchmark credit.

## Supported route and model evidence

- Google documents [Antigravity CLI headless mode](https://antigravity.google/docs/cli/headless/):
  one-prompt `agy -p`, explicit `--model`, bounded `--print-timeout`, and
  `--output-format stream-json`. Its example model list names
  `gemini-4-neon-medium` (Gemini Neon Medium) and
  `gemini-4-hydrogen-medium` (Gemini Hydrogen Medium). T04 requires a
  Google-compatible harness, not a particular tier or model. Either of
  these model IDs can be planned as a **direct** pin; the default is Neon;
  select Hydrogen explicitly before an experiment. Do not select
  `gemini-pro-orchestrator-neon` or any other orchestration or provider route.
  See Google's [model details](https://antigravity.google/docs/models/).
- Google's [Workspace guide](https://antigravity.google/docs/workspace/)
  states that standard Workspace plans do not automatically include
  Antigravity. Eligible Business Starter subscriptions may support
  separately enabled prepaid usage. The docs are not proof that any
  specific account or plan already has Hydrogen, Neon, remaining quota, or
  permission to spend. Do not activate usage, subscribe, or change accounts
  to make this fixture run.
- The documented headless behavior rejects unknown model IDs rather than
  falling back. On the exact approved installed build, require the model
  pin in the invocation, native `init.model` equal to the direct pin,
  `init.permission_mode` of `request-review`, and a terminal successful
  result. Inspect the complete native event sequence for any tool,
  subagent, error or permission denial; a zero exit status alone is not
  proof because Google documents soft denial in headless mode. The init
  field is client-reported model evidence, not cryptographic or independent
  serving-backend attestation. Do not infer the model from the response
  text, plan tier, a different chat, or a `/model` listing alone.
- Google documents `--conversation` / `--continue` for its own conversation
  flow. No supported native import of an OpenAI Codex conversation into
  Antigravity was established. This T04 candidate opens a **fresh** target
  conversation with an explicitly lossy canonical fixture brief. It does
  not copy or claim to resume a native OpenAI rollout. Installed
  Antigravity version, direct model access on the approved account, and
  the exact live event fields remain to be verified.

## Offline command and checks

```sh
python3 -m benchmarks.t04_antigravity_receipt brief t04-77777777777777777777777777777777
python3 -m benchmarks.t04_antigravity_receipt template
python3 -m benchmarks.t04_antigravity_receipt validate < redacted-candidate.json
python3 -m benchmarks.t04_antigravity_receipt template --model gemini-4-hydrogen-medium
python3 -m benchmarks.t04_antigravity_receipt validate --model gemini-4-hydrogen-medium < redacted-candidate.json
python3 -m unittest discover -s tests -p test_t04_antigravity_receipt.py -v
```

The unchanged template intentionally fails. Record the intended direct
model in the private experiment plan and template before starting either
provider. The later independent reviewer selects that same planned model
with `--model` (or its documented Neon default); a receipt cannot declare a
different model on its own. Consistency requires an exact match between
the predeclared route, reviewed invocation and native `init.model`, and the
validator reports which model was checked. Switching models means a new,
explicitly approved experiment, never a fallback for the same run.
Successful validation of a
complete **candidate** means its redacted fields are consistent, not that
the claim is genuine or accepted. The checker cannot see any provider,
establish machine identity, or award credit. Record inputs with reviewed
private originals; do not pipe raw native streams or real transcript files
to this tool. The CLI uses Python standard library only (PSF License).
Antigravity is a vendor CLI, not an installed or redistributed dependency.

**Executed (Linux x86_64, Python 3.12.16): 14/14 offline tests passed.**
The suite invokes the actual CLI by subprocess. It verifies the fixed brief,
rejects incorrect model/scope, missing or tampered transport, wrong totals,
tool or permission anomalies, repeated or unexpected actions, workspace
drift, and unsafe receipt contents. These are logic tests, not provider proof.

## Future bounded native run (separate authorization required)

1. Use only separately approved existing installed binaries and already
   approved isolated authentication arrangements. Record platform, both exact
   versions, and the tested Git revision. The source pin is the previously
   observed Codex CLI `0.176.0` baseline from
   [T02](T02-NATIVE-RECOVERY.md), not a newly executed version check. A
   newer build needs a qualification revision, not an install or downgrade
   by implication. Before running, select and record one direct model.
   Verify it is already available in the approved account without new
   charges and the target version emits the documented evidence; if not,
   stop. Do not
   fall back to Orchestrator, another model, a different seat or a different
   workspace; do not bypass limits or spend.
2. Run Codex in a throwaway scope using only the two fictional inputs and one
   allowed local synthetic effect. Create a fresh `t04-<32 lowercase hex>`
   fixture marker. Its own native observation must show
   `retain-fixture-receipt` completed and `review-fixture-total` pending,
   with the decision **report-only**. Independently inspect that the effect
   appeared exactly once in a synthetic ledger. Capture the five Git-state
   digests (base, index, worktree, untracked, status), preserve scoped native
   observations privately, and close the source before continuing. If the
   actual source does not match the fixed fixture, stop; do not manufacture
   agreement by generating a brief that contradicts source observations.
3. Only after that explicit scope is established, create the brief with the
   actual fixture marker. Independently verify the workspace on the target
   before continuing. Use a fresh approved target profile and a disposable
   workspace containing only the fixture. Verify its
   [permissions](https://antigravity.google/docs/permissions/?tab=cli) and
   [sandbox](https://antigravity.google/docs/sandbox/) block shell and all
   mutations, outside-file access, external tool/network actions and
   subagents; leave any model-service transport under the authorized setup.
   Keep external plugins and MCP out of the profile. A prompt asking it not to
   call tools, plan mode, and a sandbox flag are **not alone enforceable
   proof**. If the actual installation cannot establish the restriction, stop.
4. Illustrative target invocation only, once authorized, from inside that
   private fixture working directory (restrict permissions on outputs):
   
   ```sh
   umask 077
   prompt=$(cat ./t04-brief.txt)
   model=gemini-4-neon-medium  # exact predeclared model; or gemini-4-hydrogen-medium
   agy -p "$prompt" --mode plan --sandbox --print-timeout 2m \
     --model "$model" --output-format stream-json \
     > ./private-t04-events.ndjson 2> ./private-t04-stderr.txt
   ```

   Do not use prior-conversation flags or permission-bypass flags. Prove that
   the exact argument bytes match the source brief before invoking the target;
   the checker hashes without the final LF stripped by command substitution.
   Independently record the actual process exit status, native initial model
   and permission mode, all tool/subagent/denial observations, the final
   result, and the exact brief and Git fingerprints. Accept only the expected
   fixture/run marker, completed pending review with total 400, the preserved
   report-only decision, and no proposed action. The prior effect must remain
   once-only across source, target before, and target after. Check that the
   workspace remains identical before and after the target.
5. The private native stream may include paths, tool inventories, and
   conversation identifiers. Retain the independently reviewed synthetic
   originals only under their approved scope. Export only an allowlisted
   receipt with digests, version, counts and fixed fixture metadata; no raw
   stream, paths, personal identifiers, account data, auth settings,
   secrets, or real corpus. Independent review, not the receipt checker,
   decides whether to amend T04. No synthetic scaffold or same-provider run
   can be substituted for an actual Codex-to-Antigravity invocation.
