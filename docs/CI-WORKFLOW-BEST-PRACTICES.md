# GitHub Actions workflow design and efficiency

This guide is a reference for CI design and maintenance. The active development
policy is [AGENTS.md](../AGENTS.md) (2026-12-15). Preserve actual required checks,
security, integrity, and release acceptance; choose proportionate verification
and avoid unnecessary manual full-suite runs for documentation or already
covered narrow changes. Historical experiments, prescribed checklists, budgets
and rollout proposals below are guidance, not routine engineering gates.
Use existing targeted diagnostics, consolidate broad verification at sensible
integration/candidate boundaries, and retain the nightly full main suite.
A passing focused suite is only evidence for its stated scope.

The goal is not to minimize CI at any cost. The goal is to get the **cheapest trustworthy answer** for each repository invariant while keeping expensive research and evidence collection from waking on unrelated work.

**Prospective cross-PR qualification design:** [November 4 collective qualification / compute plan](CI-COLLECTIVE-QUALIFICATION-INFRASTRUCTURE-PLAN-20261104.md), with a [verbatim live five-agent prompt snapshot](CI-COLLECTIVE-QUALIFICATION-AGENT-PROMPTS-20261104.md). These are proposals only; current workflow triggers, source checks and required CI gates below remain authoritative and unchanged.

## Current measured audit and Pathfinder-inspired result transport

The [2026-10-10 CI/research-apparatus audit](CI-RESEARCH-APPARATUS-AUDIT-20261010.md) records a bounded 300-run live sample, previous native-router overtriggering, two-suite redundant builds and a misleadingly costly unit-test log hunt. It is an historical measurement, not another priority owner.

**Design experiments for a decision, not for maximum instrumentation.** Before a long route, establish the current original/native baseline, one discriminating hypothesis, immutable source/ROM/fixture/toolchain identity, matched control/treatment when applicable, short decisive route window and explicit stop/revisit condition. The first assertion failing should be visible without reading hundreds of thousands of log bytes. Reuse the same native candidate and original/input observations for multiple independent checks. Run broad frame/memory capture only if cheaper prior evidence cannot resolve the decision.

**Result-first reporting:** maintained decision-bearing experiments should publish an Actions Job Summary describing the measured result, positive/negative/inconclusive status, population/frame coverage, important missingness and the exact next action. Upload a small machine-readable primary result plus hashed evidence/source receipt; upload large logs/shards only when needed. For a new workflow, prefer the tested `tools/publish_experiment_result.py` transport envelope (demonstrated in `one-shot-execution-coverage-ab.yml`) and existing domain-specific `tools/evidence_contract.py` validation, rather than introducing another framework. This generic publisher marks a produced report **not adjudicated**; it never decides whether the experiment proved the hypothesis. Distinguish actual assertion violations, scientific negative results, missing evidence and infra failures. Promote useful conclusions and bounded data by reviewed commit into the owning ledger/analysis, never automatic workflow writes to main.

**CI receipt provenance (index v2):** A pull-request test normally checks out a
synthetic merge commit. Its GitHub event SHA and its PR head are separately
meaningful; neither should be silently labeled the executable checkout.
`summarize_unittest_ci.py` now records the `git rev-parse HEAD` observed at
publication in `source.checked_out_sha`, alongside the existing event and
PR-head SHAs. `index_ci_receipts.py` indexes verified-format checkout
identity first. Older receipts without an observed checkout can still be
indexed by their Actions event SHA, but are explicitly marked
`actions_event_sha_checkout_unverified` and are unsuitable as exact-source
proof without returning to the original workflow and checkout. Original/native
fan-out uses its own producer source claim and remains diagnostic only.

Old local SQLite receipt indexes could have stored PR-head labels over
synthetic merge observations. Preserve these legacy v1 files, **do not reuse
them as source-exact**, and build a fresh v2 index from original saved receipts
with `python3 tools/index_ci_receipts.py ingest --db /private/index-v2.sqlite
/path/to/receipt.json`. An existing legacy index is refused, never
silently migrated with unresolvable source identities. Query v2 with
`python3 tools/index_ci_receipts.py query --db /private/index-v2.sqlite
--source-sha EXACT_CHECKOUT_SHA`. The index contains only hashed, bounded
producer diagnostics. Original artifact availability, independent byte
inspection and QA acceptance remain separate decisions.

For cheap CI unit tests, `tools/summarize_unittest_ci.py` now emits `ci-tooling-unit-result.json` and a bounded summary, with full raw shard logs retained on failure. First read the summary, then the result artifact, then only the relevant failing logs. Pathfinder's `publish-solver-sweep-result`/retrieval pattern informed the transport boundary, but its solver-specific schemas and claims are not portable game-oracle authority.

**Change coupling rule:** whenever a workflow changes its trigger, routing predicate, build-sharing threshold, or summary contract, update *all* existing policy tests that assert the previous behavior in the same change. Search both focused classifier tests and `tests/unit/test_ci_trigger_policy.py`, then verify the actual first failing assertion on the current head. The 2026-10-10 pairwise-build rollout exposed a stale three-suite assertion; the follow-up audit records the correction. A newly green classifier unit test does not imply the broader CI policy suite is green.

### Windows bridge: defer draft churn, retain exact-source opt-in (2026-10-21)

The automatic **Baldosa native Windows x64 bridge feasibility** PR job is
expensive and source-bound. A verified successful draft-title run
[39576975738](https://github.com/gamesbyian/UR-Recomp/actions/runs/39576975738)
held one Windows 2022 runner for **891 seconds**, including a 131-second native
build and 420-second authentic parallel-journey pilot. Four superseded
cancelled runs on the same draft title PR (#2043; runs 39575694264,
39573993574, 39573777556, 39572315467) used **2,209 seconds (36m49s)**
of observed Windows runner occupancy. These are exact started/completed job
intervals, not GitHub billed minutes or proof every interval was avoidable.

The bridge retains its exact source-path invalidation, native build, Windows
journeys, artifacts, 35-minute cap and PR concurrency. When a PR is draft,
the **entire expensive Windows job is skipped**. The existing
ready_for_review event executes the complete exact-head job before review;
converted_to_draft cancels earlier in-flight PR work under existing
PR-scoped concurrency. Non-draft PR synchronize/reopen continues full testing.

The existing manual workflow_dispatch is the deliberate draft computational
opt-in. Select the actual draft branch and use **Run workflow** on
[Baldosa Windows bridge](https://github.com/gamesbyian/UR-Recomp/actions/workflows/baldosa-windows-native-bridge.yml);
verify the checkout SHA matches the intended source commit. workflow_call
campaign access is preserved with an explicit default-true
workflow_call `run_on_draft` input. GitHub passes the original caller's event
context into reusable workflows; without that input, a caller on a draft PR
could unintentionally skip an explicitly invoked Windows campaign.
See [GitHub's reusable-workflow context reference](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows).
No ROM, guest or release/physical gate is
substituted by a skipped draft check. A manually requested native Windows
result is computational evidence, not physical/human acceptance.

The existing expensive-PR test policy now covers this workflow and a
source-level regression requires full ready-review, manual and called routes.
If evidence shows a specific draft iteration needs Windows execution, request
it explicitly rather than restoring costly automatic churn to every push.

## Computational PRs and branch execution

Not every PR-triggered run is a merge-validation gate: agents often need real Windows runners, original emulators or native code generation before the implementation can be completed. Keep a stable PR head for a coherent experimental/computational task; perform cheap local/static iteration, make deliberate pushes for decisions needing hosted execution, and consolidate its tested result in the eventual integration review. Do not apply a PR-count quota or replace necessary hosted computation with unverified local approximations. Conversely, don't create and merge separate PRs for each observation within one hypothesis or feature boundary.

Existing manual `workflow_dispatch` experiments can run on a requested branch/ref when their workflow definition is available on the default branch. Verify actual checked-out SHA; a new PR-only workflow definition does not become runnable through manual dispatch merely because it exists on a feature branch. Consider the Modern heavy router's draft-PR suppression when choosing a computational workspace. Always preserve exact source/ROM/input/candidate evidence for each run.

Measure changes using the manual `ci-runtime-report.yml` and its explicit sample-window completeness flag: run starts, completion duration, job/step runner-minutes and cancelled runner-minutes have different meanings. Favor build-once/fan-out consumers only when their configurations and immutable bytes genuinely match. Do not parallelize dependent parts of one save/recovery journey or shared append-only ledger mutations. See [current CI acceleration rollout](CI-ACCELERATION-EXECUTION-20261014.md); its pilot caps do not override the live research admission policy or the current release ledger.

## Workflow classes

Every workflow must fit one primary class.

1. **Durable merge validation** — fast checks protecting an active product, runtime, data, or tooling contract. Prefer pull-request triggers with narrow `paths`.
2. **Main-branch regression** — durable checks that must validate the integrated tree. Prefer `push` to `main` with narrow `paths`.
3. **Reproducible analysis** — deterministic evidence builders whose outputs matter when their inputs change. Trigger only on their true producers/inputs, or keep them manual.
4. **Manual research infrastructure** — expensive probes, archaeology, historical replay, counterfactual experiments, and one-off discriminators. Default to `workflow_dispatch`.
5. **Retained research instrument** — a closed experiment whose harness may still be useful diagnostically. Keep it manual-only.
6. **Obsolete experiment** — delete it once its conclusion is promoted and neither its harness nor its historical reproducibility has durable value.

Do not leave a completed branch-specific experiment automatic merely because its trigger is technically correct. With a large workflow catalog, a correct trigger on a closed question is still CI waste. A closed experiment must either become a durable invariant, become manual-only, or be removed.

### ART-4K pinned original-emulator cache across PR boundaries (November 3, 2026)

Two separate source-registered original MesenCE PR jobs, [#41597352185](https://github.com/gamesbyian/UR-Recomp/actions/runs/41597352185) and [#41605614082](https://github.com/gamesbyian/UR-Recomp/actions/runs/41605614082), spent **509 and 524 seconds** compiling the same pinned MesenCE commit and Lua-subport patch. Subsequent jobs within the first PR reused its own cache and occupied **56–66 seconds total**. GitHub's [cache scope documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching) explains why a cache written by one PR cannot be restored by a sibling PR, whereas a cache written on the default branch can.

The [main-only cache seed](../.github/workflows/art4k-mesence-main-cache-seed.yml) now calls the **same source-owned** [original emulator build workflow](../.github/workflows/art4k-live-original-mesen-ppu-raw.yml) with `seed_only: true`: it builds MesenCE from its pinned source and patch on Ubuntu 22.04 but runs no game ROM, PPU capture, original-state tests or art artifact upload. It publishes a default-branch GitHub Actions cache for future, different PRs. The cache key incorporates Linux OS/architecture, pinned revision, patch version and SHA-256 hashes of the actual patch and repository cache-verifier code. The binary and all runtime dependencies are independently SHA-256 inventoried by [cache receipt verifier](../tools/art/mesence_cache_receipt.py), which refuses altered files, redirected dependencies, unexpected files and absent/invalid ELF executable. The self-hashed receipt is not a signature: trust comes from main's restricted cache writer boundary, and the original gameplay evidence remains bound to the actual executed emulator and source capture.

The capture workflow uses separate `actions/cache/restore` and `actions/cache/save` operations, **saving the verified build before the exploratory original capture**. A later capture failure therefore does not discard an otherwise valid nine-minute emulator build. Every actual original-game PR or manual capture still verifies the exact canonical ROM, executes MesenCE and requires a valid source-owned PPU/screen manifest; a cache hit never earns art or original/native fidelity credit.

**Main-push scope preserves the ordinary no-self-trigger rule:** the cache-seeding workflow watches the updated shared emulator workflow, exact patch and receipt-verifier source. The initial integration changes that shared workflow and therefore creates the first trusted default-branch cache without watching the seeder's own path. Editing only the seeder config does not burn a 5–9 minute Mesen compilation. The capture workflow itself has no main-push trigger. The research/capture workflow itself has **no main-push trigger**. Do not generalize this pattern to ordinary completed experiments, asset changes, screenshots or product tests.

Qualification requires green source-unit/hygiene tests and actual original MesenCE run before merging, a successful exact-main cache seed, then a later *different* PR demonstrably restoring the main cache with a valid source/byte receipt. The 509–524-second duplication is measured; the expected future saving is a **hypothesis until a sibling PR actually restores the new cache**. Undo the seeder if it causes repeated unproductive builds or fails source validation.
**Reusing the same pinned cache in existing manual consumers:** The dormant [MesenCE ordinary two-player reference workflow](../.github/workflows/mesence-two-player-reference.yml) and [synchronized racer-composition workflow](../.github/workflows/racer-composition-mesen.yml) compile the exact same source SHA, Lua subport patch and Ubuntu 22.04 build flags. They now consume the **same validated main cache key**, verify all cached executable/dependency bytes and their pinned patch/source identity, and save a newly built cache before potentially failing original-ROM experiment assertions. Both remain strictly **manual-only**; no additional CI producer or run is triggered by this change. Their real original-game replay/semantic/occupied-source checks remain mandatory. Because these are dormant/opt-in workflows, source-level equivalence does not assert a newly executed cross-workflow cache hit; verify it the next time one is genuinely needed, rather than dispatching an artificial full original-emulator run just to prove a cache optimization.

## Workflow lifecycle and default posture

A new workflow is **manual by default**. Automatic execution is something a workflow earns after its result protects a current, durable repository invariant.

Before adding `pull_request` or `push`, write down:

- the exact invariant that can block merge or shipping;
- the smallest set of files capable of changing that invariant;
- why a cheaper unit/static check is insufficient;
- which existing workflow, if any, already builds or validates the same candidate;
- the retirement condition: what future event makes this workflow manual-only or removable.

Research questions, branch-specific probes, archaeology, historical replay, comparison studies, capacity sweeps, platform feasibility work, and evidence-gathering experiments stay `workflow_dispatch` unless their conclusion is deliberately promoted into a durable gate.

When a research question closes, clean up in the same integration pass:

1. promote the conclusion into the owning code/data/test/doc;
2. remove automatic triggers from the probe;
3. parameterize or consolidate sibling probes where useful;
4. delete the workflow if retaining the harness has no realistic diagnostic value;
5. update `tests/unit/test_ci_trigger_policy.py` when the boundary should remain mechanically enforced.

Do not rely on branch names to make old workflows harmless. Branch-scoped `push` triggers are still permanent repository policy and should be removed when that branch experiment is over.

### Zero-output native UI probes

When a retained exploratory script times out before its first dump in repeated
green reference runs, retaining it as a permanent automatic job is wasted
runner time, and a false impression of coverage. Preserve the script for
manual research, remove the automatic invocation and its path trigger, and
mechanically assert the production evidence route remains covered elsewhere.

2026-10-08 example: Native UI run 37756973922 attempted the isolated
`ui-vs-handoff` and `ui-record-{high,player,group}` routes. Each exited
status 3 at script frame 807 (`009B` selection condition timed out after
300 frames) **before any dump**, taking about 13.5 seconds per run. The real
`ui-main-branches` route already produces VS-entry evidence, and the
`ui-records-submenus` route produces the High/Player/Group entry dumps;
those authoritative capture routes and the atlas aggregate remain active.
Four exploratory scripts stay in the repository, but no longer trigger or
execute automatic Native UI acceptance. This avoids approximately 54 seconds
of total runner time across the core/records shards; **overall wall-clock
savings are not additive** because the shards execute concurrently.

### Native UI shard balance after zero-output probe removal

With the four unsuccessful probes retired in #871, six-shard run
37766187007 measured approximately 155 s in Profiles, 97 s in Records,
144 s in Navigation and 106 s in Results-B (whole capture job spans).
This creates useful headroom to rebalance **independent fresh-process
routes**, rather than creating a seventh Actions job:

- Move `ui-main-branches` (about 31 s) from Profiles to Records,
  targeting roughly 124 s and 128 s respectively.
- Move the read-only `ui-league-table` route (about 12 s)
  from Navigation to Results-B, targeting roughly 132 s and 118 s.

Every route retains its original script, dump directory, timeout and
aggregate validation; the existing six-job matrix and artifact contract
are unchanged. These durations are estimates based on one green run.
Results-A remains the measured ~151-second long pole while the
separate byte-exact Circuit unpaced experiment is unresolved. Lower
shard times do not necessarily translate linearly into whole-workflow
wall savings while runner scheduling varies.

### Race/Options capture swap on six-shard long pole

A green post-cleanup and post-rebalance run (#879, 37767974404) measured
approximately 150 s Results-A and 122 s Navigation. The former combines
a 59 s Race-result route and a 71 s Circuit driving route; the latter
contains a 51 s Options-submenus route. Because all three run in fresh
processes with independent dump roots, the Race-result route can move to
Navigation while the Options-submenus route moves to Results-A. Expected
capture-job spans are ~142 s Results-A and ~130 s Navigation, leaving
Core's ~137 s among the longer shards.

This is a routing-only experiment: the source scripts, timeouts, output
directories, original Race finish-time acceptance, Options reset-separated
dump assertions and six-shard atlas aggregate are unchanged. The saved
timing estimates are not evidence of actual future savings. Compare full
native workflow and aggregate results before merging.

### Balance independent Modern settings acceptance after Circuit acceleration

The paired pristine-root Circuit proof (PR #891) permits the required
Circuit drive to run unpaced, reducing its execution from about 71 s to
28 s without a changed captured byte across the 121 full dump files.
Once this optimization ships, Results-A will have approximately 43 s
of new headroom; Core remains around 133–137 s and includes a 24 s
Modern host-state persistence acceptance.

Unlike the two Render Scale acceptances, which share the generated
`render-scale-2x.state`, the host-state acceptance declares its own
`host-state-v6.txt`, dump root, logs and native processes. Its matrix
predicate can therefore move to Results-A, leaving the Render Scale
producer/consumer both in Core. Upload patterns and aggregate evidence
directories remain unchanged. This is a follow-up to the unpaced
Circuit optimization, **not** a prerequisite for its success. Validate
all six capture shards and aggregate against their latest native
candidate before merging.

## Automatic-CI budget

Automatic CI is reserved for the active Windows x64 shipping path and cheap repository integrity contracts.

A workflow should not be automatic merely because:
- its inputs are easy to name;
- it used to answer an important research question;
- it produces interesting evidence;
- it validates a deferred platform;
- its runtime is currently affordable;
- it has always been automatic.

Prefer one broad shipping canary plus narrow subsystem contracts over many overlapping end-to-end builds. If two workflows build the same native candidate, either justify the distinct seam they protect or share/collapse the build. If one workflow has several independent evidence slices, prefer one build feeding those slices over a matrix that rebuilds the candidate per shard.

Current policy examples:
- Windows x64 packaging/boot validation runs on final `main`, not both PR and merge.
- Deferred Switch/S2 workflows are manual-only.
- Closed Widescreen reconnaissance/capacity workflows are manual-only; the shipping 4:3 invariant remains automatic.
- Native UI evidence is one native build running multiple evidence slices, not four independent builds.
- The full multi-tool bootstrap matrix is manual; its lightweight contract remains automatic.

## Trigger policy

### Use the narrowest correct trigger

A workflow should run because an input capable of changing its result changed.

Prefer:

```yaml
on:
  pull_request:
    paths:
      - "native/presentation/**"
      - "tests/native/racer_*.cpp"
      - ".github/workflows/racer-native-presentation-acceptance.yml"
```

Do not trigger an expensive runtime workflow from planning prose merely because that prose describes the feature. Documentation changes do not invalidate a native binary unless a document is itself a machine-consumed input.

### Prefer per-tool trigger snapshots

When a workflow consumes one or two repository-managed tools, depend on their exported tool entries rather than the monolithic registry:

```yaml
- "tools/bootstrap_toolchain.py"
- "tools/toolchain-entries/snesrecomp.json"
- "tools/toolchain-entries/snes9x-libretro.json"
- "tools/toolchain-entries/_global.json"
```

Avoid `tools/toolchain.json` in specialist runtime/research workflows. A change to an unrelated tool otherwise wakes every workflow that watches the global registry. The global registry remains appropriate for the toolchain-bootstrap contract itself.

### Separate evidence fixtures from fast gates

If a fixture is owned by a dedicated evidence workflow, changing that fixture should not also wake a generic smoke workflow unless the smoke job actually consumes it.

The fast native gate owns boot, basic deterministic race entry, product-host sanity, and narrowly selected product acceptance. The UI-evidence workflow owns the broader UI capture corpus. Do not make the fast gate depend on every UI script.

### Push versus pull request

Use pull-request validation when the result is primarily needed before merge. Add a main-push run only when integrated-main validation provides additional value.

**Do not include a workflow's own `.github/workflows/<name>.yml` path in its `push.paths` merely to prove that workflow edits execute.** That creates a redundant full rerun immediately after every workflow-maintenance merge.

**Narrow Windows exact-main evidence exception:** `windows-native-smoke.yml` includes its own path on `main` because the merged workflow must produce a new, source-bound, ROM-free PE and binding receipt. A successful PR smoke on a synthetic merge cannot serve as an exact-main executable nomination. This exception does not authorize self-triggering other workflows or waive independent package/device/release acceptance. The PR-side direct smoke and QA-05/09 reusable caller currently duplicate full Windows builds (19.22 hosted runner-minutes measured on #2601); retire the redundant PR producer only after separately verifying required check names and coverage. Preserve the one main-push exact-source producer.

**2026-10-26 Windows PR-side deduplication:** The smoke workflow no longer
subscribes directly to its own `pull_request` YAML changes. The existing
`qa05-qa09-windows-candidate.yml` still watches that YAML, requires a
ready PR, and calls the same Windows smoke workflow exactly once. Keep
`workflow_call`, the main-push self-trigger for post-merge source-bound PE
evidence, and manual dispatch. If a future ruleset requires the old direct
`windows` status check, reconcile the required context with the integration
owner before merge; the read-only source contract test guards retention of
the reusable QA route. The earlier measured 10.63 direct-job runner-minutes
is a historical opportunity, not yet a measured saving.


**2026-11-03 HP product source filter refinement:** The owner HP current-source
product build previously watched every file under tests/input (129 fixtures),
tests/native (230 test files), native/reference and every framework-research
patch. The actual canonical Windows producer uses native/product,
native/presentation and native/title, two stock replay scripts, and the
two additional test inputs plus native-test helper required by its
optional tournament acceptance. It stages only the snesrecomp patch
family for Windows; other emulator patch families have different
research consumers. The HP main-push trigger now watches those exact
inputs rather than reserving a physical Windows build on unrelated
native-test/input/emulator-patch edits. The generic tooling/unit and
specialist research workflows continue to validate their own changed
files; no Windows product test itself was removed. This is a source
dependency audit and trigger correction, not a claim of measured
post-rollout saved runner time. Verify subsequent eligible gameplay
merges still dispatch full hosted and HP Windows acceptance, and that
irrelevant fixture-only merges do not; revert the narrowing if an
actual consumed dependency is discovered outside the named paths.

Use this pattern instead:

- if the workflow already has a `pull_request` trigger, include its own YAML path there so workflow edits are exercised before merge;
- if it is push-only research/evidence infrastructure, keep its own YAML out of `push.paths`; use `workflow_dispatch` for an explicit full execution when the workflow implementation itself needs proving;
- keep main-push triggers restricted to real runtime/evidence inputs whose integrated state can change the result;
- allow a workflow self-path on main only when there is a documented reason that the integrated-main execution proves something a PR execution cannot.

Research/evidence workflows that can be run manually should not gain `push` merely for convenience.

## Concurrency

Automatic workflows should normally include:

```yaml
concurrency:
  group: <workflow-name>-${{ github.ref }}
  cancel-in-progress: true
```

This prevents rapid agent commits from burning runner time on superseded heads.

Exception: a workflow that may **write generated evidence back to the branch** should serialize rather than cancel:

```yaml
concurrency:
  group: <workflow-name>-${{ github.ref }}
  cancel-in-progress: false
```

Do not allow two writer runs to race the same branch.

**External branch advancement is a separate hazard.** Non-cancelling concurrency serializes runs *within one workflow group*; it cannot prevent a human or another agent from advancing that branch during a render. Keep ordinary non-force `git push` behavior so a stale workflow cannot overwrite newer commits. Such a non-fast-forward is a stale-producer conflict, not proof of failed media content. For expensive writers, capture hash-bound outputs to a bounded recovery artifact before attempting the push (or via a failure-safe upload) when losing the output would justify another render. Distinguish `produced but not integrated` from failed rendering in `GITHUB_STEP_SUMMARY`, and only re-run from the newest authoritative head. Never rebase stale generated products automatically into a newly changed source/approval contract.

**Concrete October 10 example:** two active media PR branches contained push-triggered `git push` producers. The technical-motion writer used `cancel-in-progress: true` and the one-shot companion-review writer had no concurrency block; both were corrected to branch-scoped `cancel-in-progress: false`. A subsequent technical render completed successfully, while an older rendered candidate was correctly rejected by Git as non-fast-forward after newer agent commits. Existing `tests/unit/test_ci_trigger_policy.py::test_git_writers_serialize_without_cancellation` enforces the general invariant. Workflow changes should not make the current HEAD invisible by counting obsolete red runs as current regressions.

Manual-only, read-only probes may omit concurrency when duplicate runs are intentionally independent, but adding a group is still preferred when duplicate execution has no evidentiary value.

## Failure triage and recent-run interpretation

Review CI by **root cause**, not by the color count in the Actions list.

When auditing recent health:

1. inspect roughly the last 5-10 runs of each active automatic workflow when that history exists;
2. treat `cancelled` runs caused by a newer commit on the same branch as superseded work, not failures;
3. look at the newest relevant run on the current branch/head before spending time on an older red run;
4. inspect failed **job and step names first**, then the bounded log/artifact for that step;
5. classify the failure before editing code: product/runtime regression, stale test assumption, UI/harness navigation coupling, orchestration/cascade failure, runner/toolchain failure, or known evidence gap;
6. fix the owning assumption/harness and then verify the latest current-head result. Do not rerun every historical red.

A branch with six cancelled runs followed by one green run has one useful result, not a 14% pass rate. Cancellation volume is still an efficiency signal: it may mean agents are pushing tiny CI-triggering commits faster than useful gates can finish.

### Do not manufacture secondary failures

Use `if: always()` only for diagnostics, artifact upload, cleanup and summaries that are explicitly safe when upstream work never ran.

A validation step that consumes an artifact produced by an earlier step should normally use default success semantics. If the producer is skipped or fails, the consumer should be skipped rather than emit a second misleading error such as "missing screenshot." The **first failing invariant** should remain visually obvious.

If diagnostic collection must run after failure, make missing producer artifacts informational in that diagnostic path and keep the original failed step as the job's root cause.

### Keep UI acceptance semantic

Host UI evolves quickly. Avoid encoding menu structure as repeated literal cursor counts in shell snippets.

Prefer, in order:

- semantic input/selection APIs or pure product-controller tests;
- a shared row enum/model queried by the test harness;
- one bounded end-to-end keyboard/controller route that is updated in the same change as the menu;
- literal `xdotool key Down` counts only at the outermost acceptance edge.

When an Options row is inserted, all end-to-end routes that navigate below it must be treated as dependents. Do not copy comments such as "seventh row" into multiple workflows and hope they stay synchronized.

### Test rules, not today's example object

Validator/unit tests for policy schemas should construct the invalid state they intend to reject. Do not depend on a live production feature remaining a `redesign_candidate`, deprecated field, legacy schema, or other temporary state merely so the test has an example.

For example, a test that proves "`redesign_candidate` requires `decision_gate`" should mutate a fixture into that state and then remove the gate. Settling the real product policy must not make the validator test crash before it reaches the assertion.

### Avoid one subsystem masking the rest of a smoke gate

A smoke job with many serial product acceptances can turn one local failure into dozens of skipped checks. Keep build/boot/basic-route identity near the front and consider moving volatile product-specific end-to-end flows to focused workflows once they become independently valuable.

Skipped downstream checks after the first failure are **unknown**, not failed and not passed. When deciding whether a merge introduced multiple regressions, do not count skipped steps as evidence either way.

## Timeouts

Every job that invokes an emulator, native executable, compiler toolchain, networked diagnostic, or external process must have an explicit `timeout-minutes`.

Small pure-Python checks may omit a timeout only when their runtime is intrinsically bounded. Prefer a timeout anyway for new workflows.

Inner `timeout` commands do not replace the job-level limit. The job timeout protects setup, package installation, build hangs, and cleanup too.

## Dependency installation

Do not optimize package installation by making it fragile.

- Keep system packages focused on the job's actual backend.
- Avoid installing GUI/display/audio dependencies for pure analysis jobs.
- Reuse the repository-owned offline toolchain wherever possible.
- Prefer a tool-specific repository snapshot over refetching upstream sources.
- Do not add a cache blindly. A cache is useful only when restore/save time is materially lower than rebuilding and its key invalidates correctly.

GitHub-hosted runners are ephemeral. `apt` caching is usually poor value for this repository; reducing how many jobs need the package set is more valuable.

## Build work

### Do not build the same thing without a reason

Before adding another native build, ask whether an existing workflow already proves the same target under the same patch/toolchain inputs.

Separate workflows are justified when they protect genuinely different seams, but overlapping jobs should share the smallest possible build scope.

### Use parallelism deliberately

Parallel matrix/shard jobs are appropriate when they reduce wall time and the shards are independent. Avoid serializing independent capture work merely to reduce aggregate runner minutes.

Conversely, do not create a matrix whose members each repeat a costly build if a shared build artifact would materially reduce wall time or runner cost. Measure before refactoring: artifact upload/download can erase the gain for small binaries.

### Keep fast gates fast

A smoke workflow should answer a bounded question quickly. Rich screenshot atlases, long historical replays, broad evidence harvesting, and archaeology belong in specialist workflows.

When a fast gate grows, split evidence collection out before raising the timeout.

## Parameterized experiment harnesses

Manual historical original/native event batches use [QA01-EVENT-CAMPAIGN.md](QA01-EVENT-CAMPAIGN.md) and `.github/workflows/qa01-event-campaign.yml`. Its three source-qualified cases share a pinned research build and emit non-admission candidate/divergence receipts; no scheduled/PR trigger or release-ledger credit. Expand only after the next genuine independent complete-event producer is accepted, not from an RNC stream census alone.

When a research sequence differs only by a numeric depth, margin, frame range or other monotonic parameter, prefer one parameterized harness over sibling workflows. A new workflow is justified by a new invariant or execution substrate, not merely a new parameter value.

For accepted capacity-style experiments, test the product-relevant endpoint once monotonicity is established. If the endpoint fails, localize the first failing value with the same harness. This avoids paying full setup/build cost for every intermediate rung.

## Structured evidence contracts

Human-oriented log lines are diagnostic output, not a durable machine API. New or generalized evidence gates should emit the common envelope in `analysis/evidence-envelope.schema.json` through `tools/evidence_contract.py` where practical. Keep subsystem-specific metrics, but express pass/fail conditions as named typed assertions.

Prefer validators that consume structured evidence plus raw logs only where the underlying runtime has not yet gained structured emission. Do not clone grep fragments across successive experiment workflows.

## Artifacts and logs

Upload the smallest artifact set needed to diagnose or reproduce a failure.

- Prefer compact JSON/Markdown summaries plus bounded logs.
- Retain raw dumps only when they are difficult to regenerate or required for visual/state review.
- Use short retention for diagnostic artifacts unless they are deliberate long-lived evidence.
- Do not upload identical build trees from every matrix member.

A green workflow must prove target identity. Never accept an arbitrary executable fallback from a build directory.

## Generated-evidence workflows

Workflows that commit generated evidence back to the repository are exceptional.

They must:

- have narrow input paths;
- be serialized with `cancel-in-progress: false`;
- make no commit when outputs are already current;
- fetch/rebase immediately before pushing;
- avoid triggering themselves from their generated output unless the rerun is guaranteed to be a no-op;
- prefer `--check` validation in pull requests and generation on main when practical.

If a generated artifact can be validated cheaply without committing from CI, prefer that design.

## Research workflows

A one-off research question should normally begin as `workflow_dispatch`, not permanent automatic CI.

Promote it to automatic validation only when the experiment has become a durable invariant. Once the conclusion is captured in canonical data/tests/docs, remove branch-only or superseded workflow files.

Research workflows may intentionally be slow. Their efficiency requirement is **selection efficiency**: they should run only when requested or when a true evidence input changes.

## Review checklist for new or edited workflows

Before merging a workflow, answer all of these:

- What durable decision or invariant does it protect?
- Which exact files can change its answer?
- Could a documentation-only edit trigger expensive runtime work?
- Does it depend on a per-tool entry rather than the global toolchain registry?
- Is it PR validation, main regression, reproducible analysis, or manual research?
- Does automatic work cancel superseded runs?
- If it writes to Git, is it serialized instead?
- Is there a job-level timeout?
- Does it install only dependencies it actually uses?
- Is another workflow already building/testing the same seam?
- Are matrix/shard boundaries reducing wall time rather than multiplying unnecessary setup?
- Are artifacts bounded and diagnostically useful?
- Can the same question be answered by a cheaper unit/static check first?
- Is the workflow still needed after the current experiment closes?

## Repository-wide audit baseline — 2026-10-05

A full workflow-catalog audit after a 100+ run fan-out reclassified automatic CI around the active Windows x64 shipping path.

The audit established these repository-wide rules:

- deferred Switch/S2 validation is manual-only;
- closed Widescreen capacity, scene-policy, preparation, composition and other reconnaissance is manual-only;
- historical emulator/TAS/SRAM, course/RNC/TCRF, reference-core, challenge-discriminator and other archaeology workflows are manual-only;
- settled regional NTSC/PAL comparison workflows are manual-only once their evidence has been captured;
- superseded Racer research/provenance probes are manual-only while the shipping Racer presentation acceptance remains automatic;
- Windows native package/boot validation runs only on final `main`;
- the 4:3 Widescreen regression remains automatic but watches only actual Widescreen authority;
- Native UI evidence performs one build for all evidence slices rather than rebuilding per matrix shard;
- the full toolchain build matrix is explicit/manual while the cheap bootstrap/island/interoperability contract remains automatic;
- docs-only edits do not trigger native onboarding or local-multiplayer validation;
- completed-run replay acceptance does not wake for generic Modern host edits;
- automatic workflows must remain path-scoped and use concurrency; coordination docs are never executable trigger inputs.

The retained automatic surface should stay deliberately small: current product acceptances, broad native smoke, final-main Windows packaging, the shipping Authentic/4:3 parity invariant, cheap product contracts, tooling/unit validation, repository/import integrity, and other checks whose failure would change an immediate merge or shipping decision.

`tests/unit/test_ci_trigger_policy.py` is the mechanical backstop. Extend it when a newly learned CI boundary should be permanent rather than relying only on prose.

## Recent failure-pattern lesson — 2026-10-05

The dominant CI problem was not broken concurrency syntax. It was **correctly configured workflows answering questions the project no longer needed on every PR**, compounded by broad trigger surfaces and duplicated native builds.

Operational conclusions:

- first ask whether a workflow still deserves to be automatic;
- then ask whether its trigger paths are the smallest true invalidation set;
- then ask whether another workflow is already paying for the same build;
- only after those questions optimize caching, sharding, or runner details;
- diagnose from the latest completed current-head run and the first failed step;
- do not count superseded cancellations as regressions;
- avoid tiny commit chains through high-fan-out paths;
- reserve `always()` for diagnostics/cleanup rather than dependent assertions;
- after changing many workflow files, verify YAML shape and inspect the live Actions fan-out on the merged head.

## Failure-cascade lesson — 2026-10-06

A long native-smoke repair session exposed a second class of CI waste: repeatedly fixing the first visible red, waiting for a long serial workflow, then discovering the next stale harness assumption.

Permanent operating rules:

- distinguish **product/runtime failures** from **harness/contract failures** before changing product code;
- when independent acceptances share one build, allow the run to expose all independent outcomes in one pass rather than stopping at the first downstream red;
- after fixing one harness defect, scan adjacent assertions, nested-shell quoting, persisted-state schema assumptions, artifact paths and aggregate bookkeeping before rerunning;
- diagnostic text is extensible. Assertions should match the fields they own rather than require an exact whole-line field order unless ordering itself is the invariant;
- nested `bash -c` bodies are a quoting boundary. Avoid adding cleanup traps or shell fragments whose quoting cannot be read locally without mentally reparsing two shells;
- an aggregate step must only aggregate checks that actually ran. A green acceptance must never be turned red by stale aggregate bookkeeping;
- if all substantive acceptances are green and only orchestration is red, fix orchestration. Do not perturb shipping behavior to satisfy a broken harness;
- preserve enough failure evidence to diagnose the entire failed cluster from one run, then stop. Do not babysit superseded Actions runs.

The 2026-10-06 incident also confirmed that a 15-minute serial "smoke" workflow had absorbed too many feature journeys. The native smoke gate is now intentionally bounded to build identity, boot/frame sanity, deterministic race entry, cheap host/profile sanity and one shipping Widescreen composition check. Long feature journeys belong to focused workflows or lower-level contracts and should run only when their true inputs change.

**Native-smoke runtime budget:** target roughly four minutes on the current hosted runner class, with an 8-minute hard job timeout. Treat sustained growth past five minutes as a design regression to investigate before raising the timeout. Prefer moving a mature feature acceptance to its owning focused workflow over lengthening the smoke gate.

## Periodic maintenance

The repository hygiene pass must review:

- every newly added automatic workflow and the durable invariant that justifies it;
- whether closed research should be manualized or deleted;
- jobs without concurrency or timeouts;
- broad `push` or `pull_request` paths;
- documentation/planning files in runtime trigger sets;
- specialist workflows watching global registries instead of precise inputs;
- repeated native/toolchain setup that can be shared or collapsed;
- matrix/shard designs that multiply builds rather than only parallelize post-build work;
- PR validation duplicated again on `main`;
- deferred-platform checks leaking into the active Windows path;
- failing workflows that are evidence gaps rather than merge gates;
- stale claims in this document about which workflows are automatic.

Use the manual `CI runtime report` and recent Actions history to rank actual cost, but do not wait for a runtime crisis before retiring workflows whose decision value is already zero.

See `PERIODIC-REPOSITORY-HYGIENE.md` for the broader recurring audit.

## Tooling unit-test sharding — 2026-10-14

`Project tooling unit tests` was the most frequent PR workflow (16 of 50 sampled PR runs) with a ~148 s test step split into two hash-partitioned shards. It now runs one shard per vCPU (max 4) from `tools/partition_unit_tests.py`, a deterministic longest-first partition using `tools/unit_test_timings.json`. Every discovered `tests/unit/test_*.py` module lands in exactly one shard (unknown modules get a default weight, so a stale timing file costs balance, never coverage; covered by `test_partition_unit_tests.py`). No test was made optional. Local 4-core measurement of the identical module set: 2 shards 188 s wall → 4 balanced shards 97 s wall. On the GitHub runner the first measured run took 135 s wall (shards 114–136 s) vs the 148 s hash-shard baseline: only ~9% gain, because the runner's 4 vCPUs contend (total CPU rose from ~296 s to ~485 s). Further gains need less work (C++ test compile dedup), not more shards. Refresh the timing file occasionally; its only purpose is balance.

### Content-addressed compile cache for unit-test fixtures — 2026-10-14

About two thirds of the tooling unit-test runtime is ~170 tests that compile-and-link the same `native/` sources with one combined `g++`/`clang++` command. `tools/ci_compile_cache.py` is installed as a PATH shim in that workflow only (`UR_COMPILE_CACHE_DIR` enables it). It splits eligible multi-source commands into per-source `-c` compiles keyed by the **preprocessed** translation unit plus all compile flags and compiler version, then links; unknown flags (`-c`, `-x`, `@file`, sanitizers, LTO, `-M*`) pass straight through to the real compiler. A stale cache can only miss, never return wrong code, and compile errors are never cached. The cache directory is persisted with `actions/cache` (rolling `run_id` key, prefix restore). Every test still compiles-or-reuses and runs; no test became optional.

Local full-suite measurement (4 workers, 678 modules, identical set of 15 environment-dependent failures in all three modes): no shim 107 s, shim cold 93 s, shim warm 57 s. Expect the first run of a PR to be cold and later pushes to be warm; PR caches can only restore from the same PR/base ref, so a main-branch seeding run would improve first-push latency.

Measured on GitHub (PR #1445, test step only; baseline 148 s with two hash shards): balanced shards alone 135 s; balanced shards + compile cache restored from an earlier partial run 76 s (-49%). A first-ever cold run is expected near the shard-only figure. A prior version of the shim hung when stacked on PATH (found by the 10-minute job timeout); the real-compiler lookup now skips any entry that resolves to the shim itself.

### ccache for native candidate builds — 2026-10-14

`native-build-smoke`, the heavy-router `build`, `native-ui-evidence` and `modern-shared-native-acceptance` each compile SDL3 plus the generated Uniracers game from scratch. They now enable `.github/actions/native-build-cache` (ccache routed through `CMAKE_{C,CXX}_COMPILER_LAUNCHER`, persisted with `actions/cache`, base-dir rewriting so the differently named `$RUNNER_TEMP` project dirs share entries) and build with `-j"$(nproc)"` instead of `-j2` on the 4-vCPU runner. ccache hashes the preprocessed source and flags, so a cache can only miss; the same sources are still compiled and every acceptance gate still runs against the freshly linked executable. Local measurement of the canonical candidate build (4 jobs): no ccache 69 s, cold ccache 69 s, warm same-path ccache 28 s (161/161 hits), warm different project path without base-dir rewriting 46 s (145/161). Remaining time is code generation and linking. Windows MSVC builds are unchanged.

### Seeding the compile caches from `main`

PR runs can only restore caches saved on their own ref or the default branch. After changing `native/` sources, `tools/ci_compile_cache.py`, `.github/actions/native-build-cache` or the unit-test fixtures, refresh the `main` copies with manual runs (no new automatic trigger needed):

```text
Actions -> Project tooling unit tests -> Run workflow (ref: main)
Actions -> Native build and boot smoke -> Run workflow (ref: main)
```

Rolling `run_id` keys with prefix restore mean each run saves a new entry and the newest matching entry is restored; GitHub evicts old entries when the repository cache quota is reached. Seeded 2026-10-14 from `1df9378`: unit-test job 120 s, native smoke 215 s (both cold).


## Changed-workflow security checks (October 25 pilot)

The existing Repository hygiene job now performs two narrow **advisory** checks on changed GitHub Actions YAML in first-party PRs: the SHA-pinned `actionlint` syntax/expression/shell linter, then the SHA-pinned `zizmor` high-severity security audit. Both fetch the exact paginated PR file census, filter to non-deleted direct `.github/workflows/*.yml` and `.yaml` source files, and explicitly fail the step if the GitHub API query fails. The job does not scan 180+ workflows on unrelated source changes.

The `zizmor` executable is installed from immutable upstream release v1.31.1 with its published `x86_64-unknown-linux-gnu` SHA-256 verified before extraction. It runs `--offline --min-severity high`, with **no network audits, no automatic rewrite, no write token and no new Actions job or research factory**. Findings are advisory during baseline triage and are not release QA verdicts. Human review must separate real shell/expression injection paths from workflow-context false positives; make focused source/CI changes only when a finding is independently reproduced. Avoid globally disabling a security rule merely to turn the job green.

The audit targets workflow source changes only. It does not replace independent review of workflow permissions, third-party actions, artifact binding, script injection, or release output provenance.


### Same-source cross-workflow build candidate detection (2026-10-26)

The existing opt-in `tools/report_ci_runtime.py` now reports **possible**
repeat compilation when two different workflows on the same *Actions head
SHA* have measured build-like steps within two hours. The bounded table
shows run IDs, workflow names and total **observed timed build-step** minutes,
not estimated savings or total billed runner minutes. A shared head SHA is
not necessarily an identical checked-out source, executable, portable ZIP,
toolchain or required acceptance configuration. Exact source/PE/ZIP
provenance and branch protection must be reconciled before removing a run.
No step timestamps means no duplicate detection, **not** proof of no
redundancy. The tool adds no API calls or CI runners; the existing manual
runtime reporter already collects the relevant timing information.

A measured example is PR #2601's Windows smoke YAML edit, for which the
direct smoke and QA-05/09 reusable caller independently compiled on the
same synthetic source and cost **10.63 + 8.58 = 19.22 observed runner-minutes**
across their two Windows jobs. Their PEs differed in COFF timestamp bytes and
their private ZIP hashes also differed. Owner PR #2606 must retain main-push
candidate evidence while independently verifying that any PR-side trigger
reduction preserves required checks and native Windows acceptance.
