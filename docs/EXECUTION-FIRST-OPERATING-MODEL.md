# Execution guide

[AGENTS.md](../AGENTS.md) is the development policy (2026-12-15). The
two existing workstreams provide continuity and avoid conflicting writes.
Agents have discretion over priorities, tools, implementation and verification.
No ranked board review, fixed sequence, attempt quota, or additional scheduled
verifier is required for ordinary development.

## Durable continuity

- Fidelity uses `agent-state/fidelity` and `docs/agent-state/fidelity.json`.
- Windows uses `agent-state/windows` and `docs/agent-state/windows.json`.

Read the live file from its own branch when resuming; the copies on main are
historical bootstrap examples. Reconcile pending runs/PRs that matter. Use the
next action as context, then make the best current engineering decision. Read
the other checkpoint when coordinating shared work; no routine cross-monitoring.
The [old execution queue](EXECUTION-QUEUE.json) preserves earlier priorities
and evidence; it does not assign work or require updates.

When the material state changes (including a pending run that must be resumed),
save the useful continuation to your own checkpoint with a fresh blob SHA or
normal non-forced Git update. Retain source/run identities and unresolved
findings; increment the revision when writing. Reconcile a concurrent update
rather than overwriting it. The current schema and optional validation helper,
`python3 tools/agent_execution_checkpoint.py validate <owner>`, preserve
resume/evidence integrity; they do not enforce task sequencing or effort quotas.
Use the current-main helper if working with an older state-branch checkout.
A checkpoint, PR merge or green CI run is not a release acceptance.

Use a coherent development PR and targeted verification appropriate to the
change. Separate development integration from release qualification. Windows
maintains the nominated immutable release candidate, while main can continue
to change. Reuse the same build and evidence across applicable checks;
nominate or replace a candidate when a coherent acceptance tranche, actual
playtest or material candidate defect warrants it, not merely because main
advanced. Obey the ledger's exact-candidate evidence rules. Formal acceptance is independently
adjudicated; do not transfer claims to another candidate without evidence.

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
- \`script_linux\`: **general-purpose source-controlled experiment recipe**,
  edited and rerun entirely by the agent without a workflow edit, PR,
  merge or owner intervention per attempt.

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

## Authorized compute and retention

Use available local or GitHub-hosted compute as appropriate to the task.
The owner PC and Desktop Commander are available for targeted Windows/device
diagnostics when they add real value; use non-destructive, batched commands in
a dedicated test directory, avoid polling, protect private files and credentials,
and ask before disruptive actions. Never make the PC an unattended runner.
Keep genuine physical and independent acceptance requirements intact.
Retain irreplaceable evidence in an authorized durable location before expiry;
do not redownload retained artifacts or publicly upload proprietary/private
materials. Historical evidence and prior task assignments remain available
in Git history and the existing linked research records.
