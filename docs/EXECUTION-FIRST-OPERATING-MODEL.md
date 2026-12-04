# Execution-first operating model (replacement campaign)

Owner direction, 2026-11-13: working game and honest original evidence outrank
agent-scheduling continuity, process volume, and CI infrastructure preservation.
The two scheduled execution workstreams are active; the former five-worker
shared-pool board is retired as dispatch authority. Hosted specialized and
general source-controlled experiment execution have both been demonstrated
against real original/native game data. No existing evidence or source revision
is silently discarded.

## Durable per-agent execution handoff (December 4, 2026)

The authoritative *next action* now lives in two independent persistent
state branches, `agent-state/fidelity` and `agent-state/windows`, each
holding `docs/agent-state/<owner>.json`. Read that file from its own branch
at the start of every scheduled execution, not the bootstrap copy on
`main`. Run `python3 tools/agent_execution_checkpoint.py show <owner>`
on that checkout when available. After executing the next action, write a
source/run-bound revised state to the same branch; the single-file SHA
precondition prevents silent overwrite of concurrent handoffs. If a push
experiment is still running, keep its exact SHA and run ID as the pending
action and perform independent game work, without duplicating the run.

Precedence: source authenticity and independent release ledger acceptance
always outrank anything in state; for *which task to do next*, this live
checkpoint outranks dated queue prose and old automation summaries. Work
delivery still happens through normal GitHub PR + genuine hosted execution,
not through state-file revision counts. The state branch is not itself
a qualification mechanism. Do not create new workers, self-hosted runners,
or continuous PC polling merely to operate this handoff.

The December 2 evidence already includes authentic original/native Dragster
result and selected post-result state pairing (run 46798773223), and genuine
packaged Windows 1P/2P/cold recovery journeys (run 46803681812). The
checkpoint first moves therefore begin **after those successes**, with a
reusable Dragster original/native regression and a single causal QA03
second-fixture attempt respectively. No formal course or gate credit yet.

## What a worker does

Choose one of two independent outcomes: **first fully accepted USA course**
(0/45) or **next independently accepted Windows release gate** (0/12).
The fidelity stream owns original/native behavior, audio, timing and the
course campaign. The Windows stream owns a genuinely playable candidate,
controllers, saves, multiplayer and release gates. A verifier checks concrete
results on demand and alone may recommend formal ledger changes.

Each development run MUST attempt a game-related executable observation or
repair. If blocked by a missing tool, runner, dependency, fixture or script,
**removing that blocker is the task**, provided it needs no unavailable external
authority or physical device. Install/build/repair or extend an execution
route, then retry. A failed attempt with a fresh, source-bound reproduction
is a result; repeatedly reporting the same obstacle without attempting a new
route is a coordination-system fault. If one route is truly impossible, work
the next independent ready task.

An incomplete task hands off:
- exact source SHA and workstream;
- question, previous attempted commands/run IDs, and actual observed outcome;
- blocker owner, executable next command, execution location and prerequisite;
- observable pass/fail discriminator and whether another task can proceed.

Do not write a narrative instead of doing the next available experiment.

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

For each attempt:
open Actions > Agent bounded experiment execution > branch run, inspect all
failed jobs and download their artifacts before changing source/request.
Use the failed command and its exact output as the next question.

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

Concrete previous discovery failure: WIDE-07 attempt at
`a31ec269a0034a8e4412ab8c438583a012a2f6a2` **did execute** as
[run 44121842871](https://github.com/gamesbyian/UR-Recomp/actions/runs/44121842871),
with successful `script_linux` and diagnostic artifact `14344434792`.
An empty commit-run lookup would have concealed this real execution.

### Retention-sensitive authentic evidence

GitHub Actions evidence is temporary. RF095 source-bound original/native
Zoo artifact `14088083271` (run `43532930092`, wrapper SHA-256
`c7397a2ebf08db8d8eefa050fd88ab2ebea62f592d10f59a02c988e2ab91c163`)
and paired reference/native binaries artifact `14088581780` expire
**2026-11-21 UTC**. Before that date, preserve their necessary non-ROM
measurement traces/metadata using an authorized durable evidence store, or
repeat the source-controlled genuine acquisition to obtain a new retained
witness. Never commit a source ROM or other copyrighted original-game binary
to this public repository. Distinguish a regenerated witness from byte-for-byte
preservation of the original, and preserve exact artifact/run provenance.
A different pipeline or a passing synthetic test is not a substitute for
the original source-bound audio evidence.

The initial service is a **real-compute capability**, not an automatic
research conclusion. A dispatched experiment does not qualify a course or
release gate. Evidence must be compared, reproduced when needed and judged
against behaviorally relevant, explicit acceptance criteria. Internal-state
differences are causal leads rather than automatic vetoes or automatic waivers.

## Work selection and actual delivery

**The next unit of progress is verified game behavior, not experiment volume.**
Use the delivery-first selection rule in AGENTS.md. Prefer a demonstrated
runtime defect repair and a complete, genuine player journey over another
self-test, evidence narrative or generic candidate rebuild. A measurement is
valuable only if it falsifies a plausible explanation, changes an imminent
source edit, or establishes an independently reviewable acceptance predicate.
Do not lower standards or patch games based on unsynchronized captures.

**Fidelity:** finish phase registration of actual adjacent original-USA and
native WIDE-07 moving frames, using the source-bound WIDE07 original run
44406657832 and earlier actual original/native images. Find the first real
source compositor/game mismatch, implement a narrow fix if justified and
run its authentic regression. If there is no mismatch beyond capture phase,
return to the original Zoo complete-event/audio comparison and finish a
fully played race/result/progression observation. Do not rerun identical
self-tests or another waveform-correlation calculation.

**Windows:** the immediate delivery target is **QA-03 multi-leg
tournament behavior**, starting with an actually scored second and third
leg and advancing to a 3+ entrant round robin on a source-bound Windows game.
Inspect standings, Records, History and distinct P2 state on a real cold
process. Reuse established controller journeys and change runtime code when
a real player route fails. The 24-commit C04 test branch #3372 is on HOLD:
hosted attempt 35 (run 44875961788) never opened the profile chooser, so
its hard-exit recovery is unobserved and cannot be called an implementation
fault. Preserve it for a minimal verified F2/SDL input route after QA-03
has received executable investigation; no source evidence is discarded.
Hosted tests do not substitute for owner-provided physical signoff.

**Delivery assessment:** report which of these actually happened: new merged
runtime behavior; completed authentic player journey; first independent
accepted course/gate; or only a bounded experiment/tool fix. After two
consecutive evidence-only sessions on the same question, either identify an
actual game patch or switch to a different independently executable player
journey. Exception: an explicitly identified original-source/safety
prerequisite with a concrete falsifiable next test. Avoid patch-count quotas,
false gate credit and further CI infrastructure merely for process metrics.

Draft #2873 is separate voice-7 audio work, not WIDE-07. The human-created
3D racer model remains paused pending contributors.

Do not claim metric movement for a tool test, source-only fixture, receipt,
synthetic-only Windows test or absence of a reproduced failure. The 0/45
and 0/12 counters change only upon evidence-backed qualification.

## Windows PC as a specialist station (2026-11-23)

The owner has made the Windows PC, its GitHub integration and Remote Desktop
Commander available to this project. **GitHub-hosted Actions remains the
default execution environment.** The hosted experiment dispatcher itself
remains intentionally unprivileged and never gains local PC credentials.
When a specific native Windows interaction, controller/menu sequence, real
display/GPU/audio behavior, cold process restart or filesystem witness
cannot be resolved efficiently by hosted scripts, an execution agent may
escalate one **bounded** investigation to the owner's online PC.

Before an escalation: state the exact source SHA/question, the failed hosted
run IDs, the specific interaction the PC can prove, success/failure evidence
and a command-count budget. Verify the connected plugin's current device and
tools. Desktop Commander offers terminal/process/file operations; it does
not guarantee screenshots, keyboard injection, controller emulation or
complete graphical access. Do not use the PC if the necessary capability is
absent, and do not waste repeated hourly sessions discovering that limitation.
Prefer a prepared artifact/checkout and one short batch of safe commands;
use a dedicated test directory. Keep source ROMs, secrets and personal
machine data private; prohibit persistent runner installation, startup
services, destructive cleanup, modification of unrelated files, and
exposing private contents in Actions. The goal is a reproducible diagnosis,
followed by a production code fix and hosted exact-source regression.
The PC must never become a blocking dependency or a substituted source of
formal course/release acceptance without the actual independently reviewed
requirements.

### Meaningful QA-03 progress and the known false positive

[Run 45259968883](https://github.com/gamesbyian/UR-Recomp/actions/runs/45259968883)
reported script success and printed `QA03_SECOND_GUEST_LEG=PASS`. Its script
only required first fixture commit, next fixture arm, a trace and zero process
exit; traces continued to show stock menu 01 / race state 00. **Second
scored fixture, its receipt, and complete tournament were NOT proven.**
Repair the test labels and require a real second-leg result/receipt before
claiming that result. A useful trace capture may pass as a diagnostic
experiment but cannot be called player-journey completion.

At most two consecutive **measurement-only** attempts on one question:
produce a causal product change and prove a genuine journey, or pivot to
another ready gameplay target. If new evidence has not changed the proposed
source edit or falsified an explanation, stop iterating cosmetic probes.
Keep the existing original/native source-truth and failed-test repair rules.
CI success, a trace, first fixture, or a simulated backend fixture do not
advance 0/12 or 0/45.

**Preserved on 2026-11-23:** the owner's authenticated Windows GitHub CLI
downloaded run 44954472753 artifacts 14727143188 and 14726528257
into private `%LOCALAPPDATA%\\UR-Recomp\\private-evidence\\zoo-20261121-run-44954472753`.
The download process completed successfully: 322 files, 49,435,318 bytes,
with `manifest.json` containing source SHA, artifact identities and each
file's SHA-256. The source may still expire on GitHub November 28; private
local retention is recorded, not independently replicated off-device and
not course qualification. Do not trigger redundant remote downloads or
publish any original ROM or other proprietary game binaries.

## Verified migration status, 2026-11-13

1. **Hosted service operational:** Specialized actual original/native stereo PCM
   run [43532930092](https://github.com/gamesbyian/UR-Recomp/actions/runs/43532930092)
   and real source-controlled `script_linux` WIDE-07 original Snes9x
   run [43539425650](https://github.com/gamesbyian/UR-Recomp/actions/runs/43539425650)
   and native real state run
   [43540488054](https://github.com/gamesbyian/UR-Recomp/actions/runs/43540488054)
   prove the general hosted execution route can build and run original/native
   experiments. Retry through updated request scripts; do not establish another
   execution platform as an answer to a successfully solved dependency.
2. **Original-USA-derived WIDE-07 pixels:** Merged
   [#3359](https://github.com/gamesbyian/UR-Recomp/pull/3359)
   independently predicts all 38,528 left/right 342-wide margin RGB5 samples
   at two real moving-course checkpoints from original source BG1/BG2,
   all 38,528 matching the actual native framebuffer. It does not prove other
   moving frames, true 342-pixel original-SNES rendering, sprite/HDMA
   interactions, matched absolute guest clocks or full WIDE-07/course acceptance.
   A transient 1-pixel original/native blue-arrow boundary remains to isolate.
3. **Playable Windows candidate operational:** Hosted source-controlled request
   [run 43545814590](https://github.com/gamesbyian/UR-Recomp/actions/runs/43545814590)
   succeeded against a branch from main differing only in the experiment
   request, emitted ROM-free native x64 candidate artifact 14094547287,
   controller journeys and genuine NTFS recovery evidence. Its actual
   experiment SHA is `513bc5ad42f52c790a028eb2e20a9a3d51d9c065`,
   not the `main` source SHA. Independently verify before physical playtest
   and nominate an exact-source release candidate separately when required.
4. **Coordination replacement active:** Fidelity and Windows hourly execution
   workstreams replace the five redundant shared-pool agents; the on-demand
   independent verifier remains distinct. Recurring noncritical HP/Vault/ops
   scans were retired or converted to manual. Six dormant operations/CI
   proposals (#3295, #3302, #3281, #3274, #3258, #3229) were closed with
   recoverable branches instead of remaining active reviews. Old ranked board,
   211 historical workflows and dated deep-research documents are not mandates
   to preserve process overhead. Retire a specific remaining workflow only
   after checking actual build and evidence consumers.
5. **Next actual targets:** first fully independent USA course qualification,
   then 44 more; first fully independent Windows QA gate, then 11 more.
   `docs/EXECUTION-QUEUE.json` carries exact next actions, owner,
   execution location, source runs and completion discriminators. Reuse evidence
   already captured; pursue causal first failures or additional distinct
   moving frames rather than re-observing the same source traces.

**Formal acceptance remains 0/45 USA courses and 0/12 Windows release gates**
until complete evidence-backed independent evaluation. A file count, workflow
success, correlation, two-frame positive image, hosted candidate or self-review
must not increment either counter.
