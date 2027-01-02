# Integrated release QA campaign

> **2026-12-25 controlling QA policy:** [AGENTS.md](../AGENTS.md) defines
> observable product quality and proportionate discrepancy dispositions.
> Preserve the twelve gate identities, independent witnesses, physical tests,
> functional and data-integrity invariants, candidate identity, and existing
> evidence. Exact computational comparisons remain valuable diagnostics;
> their failure must be linked to a product requirement or credible risk
> before it obstructs product acceptance. Older unconditional diagnostic
> thresholds in the historical campaign require reconciliation, not automatic
> reruns or automatic acceptance. No gate or event credit follows from this
> policy change alone.
>
> Track three separate course measures over the unchanged inventory:
> functional completion (legitimate entry through result and applicable
> progression/persistence), product qualification (functional completion plus
> sufficient observable product evidence and explicit disposition of known
> discrepancies), and reference-equivalence research. The current headline is
> product qualification; the historical strict count remains separately available. Never imply
> that a policy reclassification is a newly executed test. Preserve a
> course-specific evidence scope, build identity, scenario/outcome, known
> discrepancy and rationale, missing evidence and cheapest remaining check.

**2027-01-01 register migration:** Read the [current course census](ORIGINAL-COURSE-EVENT-CENSUS.md) and generated product_quality_metrics for course progress. The initial review records four functionally complete USA courses, five product reviews pending (including partial Monster), and zero independently product-qualified courses. The exact release nominee and release gate counts remain unchanged. Older strict admission rules in the historical sections and linked QA01 documents are research guidance only unless connected to a current product consequence or an actual integrity requirement.

**2026-12-15 development policy:** [AGENTS.md](../AGENTS.md) supersedes
historical research timeboxes, agent-hour allocations, checkpoint reviews,
and procedural admission rules below. These are planning data, not authority
to stop useful implementation or require a new budget/review before continuing.
Retain all actual release acceptance thresholds, independent and physical
witnesses, required test durations and candidate binding. Development can
integrate narrowly verified functionality before comprehensive release
qualification; consolidate the final campaign around shared real evidence.

**October 17 clean stacked V0 Windows packaged candidate is source-bound, but visual QA remains held.** Independently downloaded [green Windows run 39006194921](https://github.com/gamesbyian/UR-Recomp/actions/runs/39006194921), actual tested synthetic source **`00a9ec1aea3a1be20bffe108caf70e20a1daf6fe`** for stacked graphics [draft #1760](https://github.com/gamesbyian/UR-Recomp/pull/1760), original portable artifact `12090874202` outer ZIP SHA256 **`b8690857f4b082a6ea48495a914967480fb1f6634961830e2e7ad4caa2ffd1fb`**, inner four-member ROM-free ZIP SHA256 **`1612ccf2b90f0133c990f6851956c9871f4c436f334b8b8a4036d7212e1d9c70`**. Original separate build binding `12091600413` agrees on tested SHA, ROMless ZIP, and PE32+ AMD64 EXE **`a79f04d830febce5c755dea43ddecd92f749c0eb48e8368b3ceb281778adae35`** (20,279,808 bytes); original extracted Windows launcher logs artifact `12091640189` retained. Independent QA made **48 zip CRC/path, manifest, hashed immutable member, tested source, actual PE-header and launcher assertions, zero failures**. The clean executable is *not* the instrumented V0 A/B pixel-captured PE and therefore inherits neither source RGB5 parity nor physical acceptance. Its launcher SHA **`da052f558f979e1645fcc5ddd11ffe89c51d004f3c613a64e5ff666d17b51416`** is the **pre-Modern P0** launcher and lacks #1713 R/T/S/Q and #1751 save-exit-8 warning; do not combine this graphic result with the draft Modern recovery and call it an integrated beta. Strict 263-frame source V0 A/B remains research support, not proof for this separately compiled clean PE. #1755/#1760 remain draft/hold, QA-08/10 and ledger **0/12**, USA events **0/45**.

**October 17 QA-08 independent full-original raster audit, HOLD (no QA gate):** Read-only QA independently downloaded [original 263-frame Snes9x raw archive 12075111053](https://github.com/gamesbyian/UR-Recomp/actions/runs/38966089749/artifacts/12075111053) (ZIP SHA256 `3475ee87b5b20768f9377d8d1c787927955c33ee6d4388dae008f5486a81370e`) and real Windows [RF-017 firstline-only 2P source archive 12091090244](https://github.com/gamesbyian/UR-Recomp/actions/runs/39004198644/artifacts/12091090244) (ZIP `c23a86336149084ca636ebd35a0d070f8e62cdb9b91a7f9178a90462ef3bd764`, exact guest PE `b0aba7c8c654750a929cf35a09d688d84d0b93c2d65c6fac40ac1fe8d76b934f`). Independently recomputing 263 original callback BGRX image SHA256 values and 263 source-complete Windows P7 SHA256 values, callback **f−1 ↔ guest f**, 256×224, RGB5 high five bits/channel, **no cropped pixels, tolerance, invented frame, masked register, or input rephase**, yields **132/263 exact frames and 1,251,290 differing RGB5 pixel positions of 15,081,472**. The earlier *broader experimental candidate on a different native/guest source epoch* was independently reproduced against the same Snes9x raw frames at its original **203/263 exact and 385,373 wrong pixels**. This is a cross-candidate **visual observation, not a controlled source-clock regression or release veto solely from the totals**. The native guest4016 result prematurely unblanks: 53,667 wrong RGB5 positions despite 4000 black; Snes9x original frame4015 was forced black.

**Controlled V0-only causal discriminator, no release admission:** In held [research PR #1759](https://github.com/gamesbyian/UR-Recomp/pull/1759), actual [Win32 run 39005184516](https://github.com/gamesbyian/UR-Recomp/actions/runs/39005184516) artifact `12090308473` ZIP `91e0bf8f5d7b86b188526740d825af890a99b02ecc05093f9a2143fa56ce49cd` and exact PE `4fe97f22480e858f7e1cca0fbdd98e67e5204e3c2df771186448bfe06bccb89c` retain the **identical long two-pad controller-script SHA `ef74ec51…` and complete 5484-frame guest CRC `b735b018…`** relative to RF-017 firstline control. Independent 263-frame original comparison: V0-only **890,205 wrong RGB5**, an improvement of **361,085 formerly wrong pixel locations and zero newly wrong locations**, exactly 15 changed source P7 frames (guest3648..3872 stride16), all other 248 unchanged. Strict exact count remains 132/263, guest4016 still differs, and all **261** 1P frames also remain byte-identical on the V0 candidate. This is a bounded real PPU causal positive, **not** independent CPU/NMI/source physical proof, 1P original parity, 2P result completion, 7:6, 4×, approved HD art or QA-08/10 acceptance. Retain held instrument #1745, clean product #1755 and research #1759 separately; recompile/independently compare the final clean executable and source before shipping. **Ledger remains 0/12, USA complete events 0/45.** Independent offline QA replay: 2,117 original-epoch hash/visual assertions and 802 controlled V0 assertions, all passed.

**Modern #1510 reconciliation:** The failed 36,000-frame MIKE/ANDREW `0,1` source picker route is preserved as a negative Windows artifact; the owning Modern agent has switched the prospective connected source-scored route to two **frontend-created MIKE/MARTIN** profiles (`0,2`) using the already-proven guest P2 Down selection. Independent QA now requires exact source modal preset1→preset2→MARTIN, real original scored `0,2` outcome and player-relative fresh Records for both. Keep fixture-selected fifth-game profile distinct from human-accessible shipping profile-selection acceptance. No broad soak or new heavy factory until new exact-head product Windows evidence appears.

**2026-10-14 bounded replay priority:** Avoid repeating the old fixture-created 2P probe or increasing GHA runner load. The latest real #1510 newly created MIKE/ANDREW two-seat **played** Windows route failed its second original `$0053==8610` condition (36,000-frame timeout; [negative QA report](QA-FIRST-CREATED-PAIR-NEGATIVE-AND-RECORDS-CONSUMER-20261014.md)); owning Modern must source-discriminate the *P2 stock-picker navigation edge* against the successful old #1490 GO route before retrying. Independent QA now has a read-only six-file report+five-native-log consumer to test the next green candidate, including original source rider `0,1`, a single guest-scored result, paired digest record, and correct distinct MIKE WIN/LOSS/time vs ANDREW WIN/LOSS/time in new Records processes. This remains hosted functional evidence until CI-created raw pair bytes, actual controller-first P2 selection UI, faults and physical hardware are accepted. Preserve all pre-existing 0/45 original-USA and ledger gate decisions; no new unscoped soak dispatch.

**Joint execution priority (2026-10-09):** Baldosa native-core incorporation and the remaining QA are **one candidate and evidence programme**. Feature owners deliver real Windows Modern guest/UI/presentation/data outputs; independent QA tests settled original/native events, source-visible P1/P2 art, controller/audio, persisted profiles/records and physical Windows behavior on the **same exact build**. Existing input scripts, replay/process fixtures and renderer tests must be reused. A 2,473-frame WRAM CRC match, clean CI build or upstream route exit alone earns no course/release gate credit. [WORK-QUEUE.md](WORK-QUEUE.md) owns live priorities; [RELEASE-QUALITY-LEDGER.json](RELEASE-QUALITY-LEDGER.json) alone owns gate status.



Status: active joint Baldosa/QA resource and witness policy, revised 2026-10-09. Applies to QA-01..QA-12. This document **does not waive** the release criteria in `ADVERSARIAL-QA-AND-RELEASE-READINESS.md`, promote any ledger gate, or assert that unexecuted journeys pass. It sets a cost-controlled **first campaign** and an explicit decision point, not an unconditional promise of release readiness.

## One Baldosa/Modern candidate, multiple independent QA oracles

| Shared route / artifact | Producer already working | Independent acceptance |
|---|---|---|
| Original + native settled Race, Circuit and scored Stunt | Gameplay/QA-01/07, original Snes9x/Baldosa, merged #1079 stable-but-not-equal Zoo paired result witness | Real course identity, active-to-terminal result, time/score/laps; only then expand 45 USA |
| Human P1/P2, real native pause/resume, Modern root, Restart Return | merged #1086 genuine 2P live pause and #1056 original-host frontend, integration remains | QA-05/06/09: controller focus, guest held-button release and audible resumption |
| 2P moving riders, true new world pixels, HD/Original fallback, 4K output | existing presenter, merged #1082 342-world and merged #1045 per-instance OBJ | QA-08/10: actual per-rider source OBJ, visible extra world, calibrated 7:6 PAR and physical resolution |
| Completed tournament/result after crash/disk outage and fresh process | existing host stores, merged #1058 in-process exact-attempt receipt retry | QA-02/03/11: exactly one genuine award, no lost legitimate run, no stale actor win |
| Profile → original gameplay → result → Records/replay → Repeat/Quit in a portable Windows build | Baldosa adapter + existing Modern product, Windows packager | QA-04/05/06/09/10/12: same candidate ZIP/hash, real gamepad/audio/display, physical checks where required |

Each completed candidate may feed multiple gate assertions but cannot substitute one for another. Never build separate generalized harnesses for these rows or credit a design spec as executable output. The initial 300 productive-agent-hour QA tranche remains checkpointed at 100/200/300, **not** a forecast to finish everything.

## Corrective QA-of-QA policy: outcome-first execution

[QA-AUDIT-OF-AUDIT-20261008.md](QA-AUDIT-OF-AUDIT-20261008.md) is a dated **planning critique**, including defect/evidence/feature classification, open PR status at review, dependency order and cost checkpoint template. It does not supersede the release ledger or historic measurements below.

**Meaning of 300h:** one *initial aggregate productive engineering tranche*, not a completion forecast or unconditional budget to finish every release gate. When a genuine new P0 is found, fix it or record the new required estimate; neither a six-hour exploratory cap nor tranche exhaustion closes a known defect. Count actual productive agent-hours and link work to concrete PR/witness/finished journeys; do not count CI queue time as engineering output. Resource shortages and physical human tests must be called out separately, not quietly assumed automatable.

**Criticality before raw gate number:** (1) proven data loss, wrong winner, guest input contamination, or fabricated graphics; (2) a missing feature blocking an ordinary player from completing a named journey; (3) the cheapest missing original/native or packaged witness for that journey; (4) breadth expansion; (5) speculative hardening. This ordering is constrained by release stage: a private technical alpha can document incomplete Modern UX/Remastered while an advertised consumer-facing beta cannot.

**Product-feature dependency:** `MODERN-FRONTEND-SHIPPING-STATUS.md` still identifies the five-destination root as an unintegrated typed model; [implementation issue #1053](https://github.com/gamesbyian/UR-Recomp/issues/1053) now owns the missing visible feature. QA-09 cannot pass until a frontend **implementation** lane supplies discoverable controller-first Play/Practice/Multiplayer/Records/Options routes through existing authorities. The 55h graphics/UX/input budget funds targeted QA and small necessary fixes; a larger full art/menu build-out is an **explicit separate scope and resource decision**, not free work implied by QA. Do not test an unimplemented root repeatedly or invent a parallel router.

**Latest defects and ownership:** Restart Return→guest Start/audio silence (#890, frontend PR #1056) still requires real default-key audible native/packaged acceptance. Rider phantom/source-OBJ mismatch (#1045) needs real moving P1/P2 pixel proof. The live tournament fixture OS lease proposed in #1052 and 2P storage-fixture work in #1054 have **merged**, so do not reimplement them; only their actual guest-raced Windows/fault scenarios remain, with receipt retry on open #1058. Contact/timer microanalysis (#1043) is not a complete Circuit result.

**QA-02/QA-03 integration update (2026-10-09):** #1052 and #1054
are merged with scoped green native process, local-multiplayer and boot
acceptance. Cooperating simultaneous game-store processes now hold a
crash-released live fixture lease, and explicit replacement of an active
tournament must acquire the incumbent lease before mutating the pointer.
The existing process fixture also completes a 3-leg duel (3 results) and a
3-entrant 2-leg round robin (6 results), including a C14 mid-event crash,
uncredited Records preservation, fresh restore, standings and History.
These are simulated stock-result **storage** journeys, not actual guest-raced
full tournaments. Highest
yield now is exact-package real two-pad leg 2/3 and 3+ completion, C04
selector/SRAM recovery, C16/C17 disk/version faults and cross-process
Windows Busy/crash observations. Preserve QA02 and QA03 P0/L4.

**First completions before deepening theory:** the 45 USA rows remain the release denominator. Immediately obtain a valid original/native terminal result for a non-Dragster Race, multi-lap Circuit and timed Stunt (three mechanics families, retaining Race A/B and Circuit A/B identities in the later full census). Build any generalized 45-course runner **from** those verified event producers. Stop investing in detailed contact traces that do not change correctness or unlock a terminal result.

**Four reusable journeys and a fault overlay:** Campaign A (course/event/reference + expert/replay), B (real tournament/records/storage), C (moving visual/camera/input), D (physical Windows/audio/UX/soak); the earlier Campaign E is *fault-injection cuts layered on B/D*, not an independent full integration suite. Each evidence reuse still requires a named oracle, source independence and an exact identity manifest. A product run may satisfy several gates but never automatically satisfies them all.

**Checkpoints:** after each 100 productive hours, report actual hours by outcome, new full-game results (Race/Circuit/Stunt and tournament), #890/#1052/#1045 disposition, 45-course complete/partial/blocked denominator, physically available testers, remaining P0s and marginal yield. If no new full-event completion, prioritize **entry/terminal-result producers** before any new generalized test harness. At 300h stop automatic expenditure and issue evidence-based reforecast. Keep separate feature implementation, physical-human capacity and legal/public-distribution decisions in the plan.

## December 25 gate-policy review

Review scope: governing QA standard and existing ledger claims, not newly
executed tests or individual gate certification. All twelve gate identities
and L4/L5 minima remain unchanged. The ledger is the authority for actual
admission; historical strict predicates and counters are not silently
reinterpreted as product evidence.

| Gate | Product concern retained | Internal diagnostic role |
| --- | --- | --- |
| QA-01 | Complete functional journeys, valid outcomes, progression and applicable persistence; sufficient reviewed product evidence | Exact internal comparisons are research evidence unless linked to a material risk |
| QA-02 | Cross-artifact recovery, isolation, durability and data integrity | Exact data/transaction assertions stay mandatory when they protect integrity |
| QA-03 | Correct tournament outcomes, multi-leg/session completion, persistence | Internal comparison only where it protects actual scoring, ownership or durability |
| QA-04 | Actual physical Windows consumer-package validation and environment diversity | Hosted or simulated diagnostics cannot substitute for physical tests |
| QA-05 | Controller functionality, ownership, response and cross-feature navigation | Internal traces aid fault localization; observed response and ownership remain binding |
| QA-06 | Observable music/SFX correctness and required physical auditory witness | Measured signal differences require a justified product significance assessment |
| QA-07 | Expert behavior, unusual scenarios and competitive consistency | Targeted deterministic traces can disclose material or latent risks; no generic bit-identity requirement |
| QA-08 | Observable moving-scene correctness, advertised presentation options and fallback | Pixel/register comparisons remain diagnostics unless they protect an actual requirement |
| QA-09 | Comprehensible usable and accessible interface on required devices | Internal widget or state equality alone is not usability evidence |
| QA-10 | Stability, session duration and machine resilience | Exact integrity checks remain binding where they establish corruption or leakage |
| QA-11 | Correct functioning replay/ghost features and durable records | Exact replay/record identity remains required wherever the contract requires integrity or outcomes; other differences need a materiality decision |
| QA-12 | Independent, honest, current evidence attribution and package/source identity | Exact hashes and attribution checks remain binding, not optional research |

### Recorded baseline and migration boundary

The December 14 ledger recorded five in-progress gates and seven unverified
gates, with no passed gates. No hardware certification or release decision
was recorded. A documentation-only policy change cannot transfer or promote
any of those statuses. Keep the frozen December 14 candidate as an immutable
evidence identity, and assess a consolidated successor against material
product changes and affected journey requirements before a nomination.
Do not build a replacement solely due to this policy.

The existing course register records four partial primary rows and 41
unverified rows; its historical strict admission count is 0/45.
The revised functional and product qualification metrics require independent
review of actual evidence. Until that review and corresponding tooling
migration, report **no newly admitted functional or product passes** and
**45 not adjudicated under the new standard**, rather than asserting 45
functional failures. Continue to label the old automated 0/45 output as
historical strict admission, not the new product headline. Progress
reclassification is distinct from new execution.

## Objective and budget

Optimize for **player-visible correctness per productive agent-hour**, rather than number of tests, fixtures, archaeological facts, or PRs. Initial capacity planning target: **300 aggregate productive agent-hours**, with mandatory checkpoints at 100, 200 and 300 measured productive hours. This is a *planning hypothesis*, not time tracking or a claim that release can be completed for that amount. Review the last 100 hours' reproduced defects, severity, coverage gained, duplicate work, and remaining blockers at every checkpoint. Do not silently authorize further work when the evidence has weak yield.

Suggested initial allocations (total 300; reallocate by evidence at checkpoints):
- 100h course and expert original/native event fidelity (QA-01 + QA-07).
- 55h storage, tournament and replay integrated journeys (QA-02 + QA-03 + QA-11).
- 55h moving-scene graphics, visual UX and controller/input review (QA-05 + QA-08 + QA-09), including the smallest repairs that unblock a player journey; any larger unfinished product-feature work must be separately estimated.
- 35h audio, physical Windows candidate and session longevity (QA-04 + QA-06 + QA-10).
- 25h independent QA oracle, candidate/repro/coverage instrumentation (QA-12, supports all).
- 30h contingency for **reproduced P0/P1 defects only**; unused contingency returns to the pool.

Counts are agent effort, not elapsed-clock estimates. Hardware players, shipping design/art work, unpredictable new ROM archaeology, and large new animation families may exceed this allocation; expose them explicitly rather than disguising them as existing QA fixes.

## One campaign, multiple gates: shared witness matrix

A test run has one immutable manifest: candidate commit; ROM edition/hash; ZIP/checksum; fixture/script; OS/GPU/controllers/audio/display; profile/root and initial state; frame-aligned source/native observations; outcomes; artifact/recovery inventory; logs/screenshots; reproducibility; unsupported/blocked exclusions. Record **one authoritative run ID** and link that evidence from every gate it actually exercises. Do not duplicate a costly packaged journey merely to satisfy separately owned QA rows.

| Shared campaign | Journey(s) | Gates that may reuse evidence | One coherent execution |
| --- | --- | --- | --- |
| A. Authentic course/event completion | J-09, J-15 | QA-01, QA-07, QA-11 where replay exercised, QA-12 | Original and native from valid start to settled result; frame-relative checkpoints, laps, timer, score, event class, finish; run replay on selected completed cases |
| B. Stateful multiplayer tournament | J-03..J-08, J-14 | QA-02, QA-03, QA-05, QA-11, QA-12 | Two pads/profiles; held modal input, seat swap, leg 2/3 and three entrants; clean restart; duplicate/kill at selected commit boundaries; Records and replay reconciliation |
| C. Moving-scene product capture | J-13, J-16, J-19 | QA-05, QA-08, QA-09, QA-12 | Existing 1P/2P/VS scripts at Original/Remastered, 4:3/16:9; source-OBJ visibility, priority, framewise HD availability/fallback, camera, split seam, UI/readability |
| D. Physical packaged user session | J-01, J-02, J-10, J-17..J-20 | QA-02, QA-04, QA-05, QA-06, QA-09, QA-10, QA-12 | Clean portable ZIP; uncoached controller journey, save/reload, music/SFX, focus/suspend/replug, multi-hour use, actionable errors, different machines |
| E. Fault-recovery matrix | J-02, J-07, J-08 | QA-02, QA-03, QA-11, QA-12 | Representative interruption points chosen from a **transaction graph**; intact prior record, no phantom credit and deterministic recovery are shared invariants |

Evidence reuse is conditional: one run may cover multiple gates, but no gate is passed until **its own distinct stop condition and required source independence** are satisfied. Physical hardware cannot be inferred from CI. An art fallback cannot count as HD coverage. Do not equate a source-model consistency test with a second independent oracle.

## Course coverage without 45 bespoke investigations

Keep the **45-USA primary course denominator** and the separate **90 regional-comparative cases** in the ledger. Do not lower it or report partial cases as complete. First build a data-driven completion runner and compact per-course manifest using existing ROM/course corpus, bot and emulator assets. Group courses by **race/stunt/event type, lap/checkpoint topology and geometry**. Complete one *end-to-end* original/native comparison per family before expanding the same harness to all 45 USA courses. The runner must record genuinely unsupported routes instead of manufacturing completion. Only divergent or unusually high-risk courses get full per-course instruction-time archaeology.

A course counts complete only from legitimate entry to settled authoritative result, including checkpoint/lap/finish or scoring/timer as applicable. Keep scene-relative physics and expert stress seeds as **targeted counterexamples**, not 45 independent TAS research projects. Frame-2903 contact remains disputed until instruction-time evidence; do not overwrite observation with hypothesis.

If an event family cannot execute, log its exact blocker and an owner, then continue other families. Prioritize **breadth of event classes** before polishing a sixth Dragster-like fixture. For PAL, establish targeted differential discriminators first; the 90 comparisons remain unverified unless actually run.

## Admission and stopping rules

A new task must state (a) a plausible player-visible or data-integrity failure, (b) a named existing oracle or lowest-cost new oracle, (c) an observable stop condition, (d) the smallest independent test sample, and (e) which *shared campaign* collects evidence. No speculative framework, new format, research apparatus, UI system, or broad ROM archaeology without a discriminating case and owner-approved expected gain.

Prioritize: **reproduced critical defect > blocked core journey > high-information evidence gap > cosmetic refinement > speculation**. Source-confirmed races are legitimate defects even if the UI manifestation has not yet been observed; retain that classification. Cap exploratory spikes at **6 agent-hours per hypothesis** before documenting result, closing it, or escalating with evidence. Cap a family-validation investigation at **12 agent-hours** without a new counterexample, reusable runner, or event completion. Never force a failed investigation into a fake pass.

**Do not reopen accepted archaeology** solely to improve confidence. Reopen when an independent original/native divergence, player-visible artifact, security/data-loss defect, or genuinely missing product behaviour shows the accepted abstraction insufficient. Do not rebuild fixture harnesses when existing ones can be adapted. Do not add tests that assert only the test fixture's own predictions.

**Graphics**: first correct source/foreground priority and false riders. Choose coherent high-frequency animation families by measured moving sequence fallback and transition reduction. Stable Original and Upscaled are legitimate first-release options; wider Remastered coverage is feature scope, not a reason to indefinitely block an honest non-Remastered beta. Never enable visibly incoherent HD merely to increase a coverage percentage.

**Audio/UX**: test representative full user sessions first; fix audible/reproducible flaws, dead ends, controller failures and illegible text. Avoid making every possible skin, obscure host setup, accessibility preference or optional cosmetic feature an unconditional first-beta gate. Preserve known limitation statements.

**Persistence**: prioritize consistency invariants through a minimal transaction-graph fault set covering precommit, committed-but-unpaired and postcommit states plus concurrency. Don't multiply every fault point by every mode/OS without a failure demonstrating the need. Any ambiguous duplicate credit or old-data destruction remains a hard blocker.

## Release decision and escalation

- **Private playtest**: documented exact candidate, reproducible core 1P and 2P starts/results, known limitations, basic recovery and no known P0 corruption. May explicitly ship Original/Upscaled while HD remains experimental.
- **External beta**: QA programme's existing P0 and representative P1 criteria remain authoritative; independently observed physical hardware is still mandatory for the applicable *individual* beta claims. Three dissimilar Windows environments with at least two physical PCs are a **separate release-quality milestone**, not a prerequisite to a playable external beta. A documented waiver may narrow *optional* feature exposure, not excuse loss of valid saves or false results.
- **Release candidate/public release**: preserve the stricter gate ledger and human decision. This 300-hour campaign cannot automatically certify it.

At each 100-hour checkpoint, independently answer: new reproduced defects and severity; previously blocked journeys now usable; distinct course families/full completions; moving-scene fallback/false-draw improvements; real packaged systems observed; unclosed P0s; and marginal yield. If the work is dominated by speculative test infrastructure, **stop and rescope**. If major systemic failures emerge, re-estimate publicly with concrete evidence and a fresh budget rather than quietly extending the campaign.

## Work ownership

One QA integrator owns candidate manifests, shared journey selection, witness indexing, and ledger truth. Feature lanes own only their production repairs. The gameplay lane owns A, tournament/persistence lanes co-own B/E, graphics/UI owns C, physical test coordinator owns D. Do not schedule separate expensive runs for each QA number. Keep CI speed improvements and optional Racer Studio/cosmetics out of the QA-critical path except where proven release blockers.

Canonical refs: [ADVERSARIAL-QA-AND-RELEASE-READINESS.md](ADVERSARIAL-QA-AND-RELEASE-READINESS.md), [QA-PLAYER-JOURNEYS.md](QA-PLAYER-JOURNEYS.md), [RELEASE-QUALITY-LEDGER.json](RELEASE-QUALITY-LEDGER.json), [ORIGINAL-COURSE-EVENT-CENSUS.md](ORIGINAL-COURSE-EVENT-CENSUS.md), [WORK-QUEUE.md](WORK-QUEUE.md).
