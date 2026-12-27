# Execution guide

[AGENTS.md](../AGENTS.md) governs development.

## Durable continuity

- Fidelity: `agent-state/fidelity`, `docs/agent-state/fidelity.json`.
- Windows: `agent-state/windows`, `docs/agent-state/windows.json`.

Read the live checkpoint from its own branch on resume; main copies are
historical bootstrap examples. Continue useful in-progress work and resolve
relevant pending runs/PRs. Checkpoint proposals, older policy strings and
fallbacks are continuation data, not directives overriding current policy.

On resume, apply the current [product-quality and materiality policy](../AGENTS.md#product-quality-and-materiality-standard-owner-direction-2026-12-25)
to existing pending work. First inspect in-flight results and resolve relevant
PRs; retain evidence even when a diagnostic result is not material. Windows
Delivery should prioritize functional journeys, persistence, controller and
packaging defects, and cost-effective independent acceptance. Fidelity
Execution should distinguish observations with a credible product consequence
from optional internal research. Both record the rationale and cheapest next
discriminator in their own existing checkpoint. Do not restart experiments
just to restate their status or alter historical acceptance counters.

When material state changes, update your own branch with a fresh blob SHA
or normal non-forced Git update. Retain source/run identities and unresolved
findings, increment the revision, and reconcile concurrent updates.

## Standing hosted experiment service

The source file `.github/workflows/agent-bounded-experiments.yml` is a
standing GHA runner dispatcher. It uses GitHub-hosted ephemeral runners,
`contents: read`, no OIDC/secrets, no self-hosted runner and no PC.
Each job is bounded by the existing reusable workflow's own timeouts and
has a separate serial concurrency group per experiment branch.

An execution agent creates a branch named `experiments/<work-id>` **from
current main**, writes `experiments/request.json` with this schema, and
pushes. Each updated request commit automatically starts a new run on that
exact source revision, with the record retained in the
`agent-experiment-request` artifact. No PR approval, manual workflow
dispatch or merge is required for a retry.

```json
{
  "schema": "ur-agent-experiment-request/1",
  "kind": "qa01_rf095_pcm",
  "question": "Does actual original/native stereo PCM agree at the USA Zoo result?",
  "expected": "Obtain exact frame-bound PCM from both engines, or isolate a producer failure.",
  "owner": "fidelity",
  "attempt": 1
}
```

Allowed \`kind\` values:
- \`qa01_rf095_pcm\`: actual paired original/native Zoo result audio;
- \`qa01_zoo\`: actual original/native Zoo through Bowl follow-through;
- \`windows_candidate\`: native Win32 hosted journeys and candidate export;
- \`windows_zoo_cut\`: fixed native Win32 external-termination probe against an existing immutable Windows export, without rebuilding;
- \`script_linux\`: **general-purpose source-controlled experiment recipe**,
  edited and rerun entirely by the agent without a workflow edit, PR,
  merge or owner intervention per attempt.

For `windows_zoo_cut`, supply a regular `experiments/windows-zoo-cohort.json`
alongside the normal request. It has exactly these fields: `source_sha`,
`run_id`, `cohort_id`, `binding_id`, `cohort_sha256`, `binding_sha256`,
`zip_sha256`, `exe_sha256`, `fixture_sha256`. Supply exact producer-run
artifact identities and SHA-256 values. The consumer verifies same-repository,
successful producer provenance, both outer archive digests and exact member
sets. The read-only token is scoped to retrieval; the fixed diagnostic runs
in a separate step. Only the bounded diagnostic receipt is retained. No
candidate nomination, physical testing or formal acceptance is inferred.

For \`script_linux\`, supply \`experiments/run.sh\` on that experiment branch
alongside \`experiments/request.json\`. The JSON uses the same exact six
fields shown above, with \`kind\` set to \`script_linux\`. The shell file must
begin with \`#!/usr/bin/env bash\`, be a regular file under 256 KiB, and be
in the same exact source revision as the request. Each new attempt modifies
the script or product sources as needed, increments \`attempt\`, commits
\`experiments/request.json\` and pushes the branch. That request change is
the only automatic trigger. Do not try to dispatch by editing the workflow.

The hosted worker executes \`bash experiments/run.sh\` after stripping the
Actions environment down to an explicit allowlist. It has no inherited
\`GH_TOKEN\`, GitHub App credential, OIDC token or repository write scope; its
checkout has no persisted Git credential. No self-hosted/HP runner, owner PC
or private environment is available. Install missing packages or compile
emulators and native binaries on that ephemeral Ubuntu runner as needed.
A 30-minute script limit plus the job timeout bounds execution. Put useful
machine-readable outputs, logs and bounded evidence in
\`$UR_EXPERIMENT_OUTPUT_DIR\` (64 MiB uploaded-evidence limit);
\`$UR_EXPERIMENT_SOURCE_SHA\` identifies the exact checkout.
The automatically retained receipt records source SHA, script/request hashes
and the execution step outcome. A failed experiment retains whatever bounded
evidence it produced; the next agent inspects that output and **repairs the
recipe, toolchain or product**, rather than restating the failure.

The three specialized profiles remain available for lengthy already-proven
original/native and Windows pipelines. \`script_linux\` is the normal route
for a new bounded Linux-side question, including WIDE-07 instrumentation,
new audio alignment experiments, and independent code reproduction.
Do not treat an agent-supplied script as an authorization to access secrets,
the owner's PC, proprietary external services, or another system. Even a
successful hosted experiment does not grant a USA course or release gate.

Inspect the actual result and relevant failed steps/artifacts; use the information
to fix the cause or choose the next action. Do not download irrelevant evidence.

### Finding the exact experiment run, including push-triggered runs

**Do not use the commit-specific workflow-run lookup to prove a push-triggered
experiment did not run.** Some GitHub connector commit-run lookups return only
pull-request-triggered runs. For an `experiments/*` request commit, fetch
`https://api.github.com/repos/gamesbyian/UR-Recomp/actions/runs?per_page=100`
through the GitHub connector, filter `workflow_runs` by **exact**
`head_sha`, `event == "push"`, and workflow name
`Agent bounded experiment execution`. Paginate with `&page=2`, etc. if
needed. Read the returned run ID, its jobs, full failed-step logs, and
retained artifacts. A run's `success` confirms script execution only:
independently inspect the uploaded scientific result before claiming parity.
If a just-pushed revision has not appeared yet, use the next scheduled
invocation to check the same SHA before dispatching an overlapping run.

## Release candidate continuity

When performing release qualification, coordinate the nominated immutable
candidate through the Windows workstream; main can continue developing.
Retain the nominated candidate for identity-bound historical evidence.
Replace it when a consolidated set of material product improvements, a coherent
acceptance tranche, actual playtest or material candidate defect warrants it;
do not replace it for governance-only changes or diagnostic churn. Before
replacement identify affected acceptance scope, candidate provenance and the
evidence that must be refreshed. Main progress remains distinct from exact
package qualification. Consolidate applicable checks, and
follow the ledger's exact-candidate and independent-evidence requirements.

## Authorized compute and retention

Use available local or GitHub-hosted compute as appropriate to the task.
For authorized, targeted PC/device diagnostics, use non-destructive, batched commands in
a dedicated test directory, avoid polling, protect private files and credentials,
and ask before disruptive actions. Never make the PC an unattended runner.
Keep genuine physical and independent acceptance requirements intact.
Retain irreplaceable evidence in an authorized durable location before expiry;
do not redownload retained artifacts or publicly upload proprietary/private
materials.

Historical assignments are preserved in the [old execution queue](EXECUTION-QUEUE.json).
