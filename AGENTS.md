# UR-Recomp development policy

Owner direction, 2026-12-15.

## Development

Deliver working, integrated software according to the [project plan](docs/PROJECT-PLAN.md)
and applicable product specifications. Continue productive work until it is
complete or new information warrants a change of direction. Resolve blockers
or advance useful independent work. Choose how to accomplish the task.

Use existing code, tools and established implementations when advantageous;
respect compatibility, licenses and provenance. Investigate when the answer
would change what you do. Finish coherent functionality before consolidated
review and hardening.

Verify changed behavior and important regressions proportionately. Use
applicable automatic checks; broader testing is appropriate for material
shared-impact risk or integrated qualification. Avoid manually dispatching
a full suite for narrow or documentation-only changes; rerun invalidated
checks rather than unrelated successes. Use matching evidence or builds
already at hand when they are sufficient.

Fix failures at their cause, including obsolete tests or broken tooling,
without masking defects or weakening required coverage. Integrate ordinary
development PRs with proportionate verification and report what was actually
tested. Preserve required repository checks.

## Continuation and execution

For scheduled work, resume from the live branch checkpoint. It records
continuity; this policy governs decisions. Record material continuation in
the checkpoint, linking existing PR/issue results rather than repeating them.
Update specifications only when their contract changes and the release ledger
only on actual qualified acceptance. No write is needed for an unchanged invocation.

The [execution guide](docs/EXECUTION-FIRST-OPERATING-MODEL.md) contains
checkpoint mechanics and the hosted experiment runner for work needing compute.

## Product-quality and materiality standard (owner direction, 2026-12-25)

Product QA evaluates observable presentation (visual and auditory), input
responsiveness, gameplay behavior and outcomes, competitive consistency,
functional correctness, stability and persistence. Evaluate differences at
the scale of human perception and observable behavior, including experienced
and competitive users, edge cases, cumulative effects and long sessions.
Internal computational equivalence is a diagnostic/research objective;
measurement alone does not establish product significance, and a lack of
casual reports does not establish harmlessness.

Apply these dispositions to discrepancies in existing QA evidence:

- **Critical:** data loss, instability, incorrect outcomes or substantial
  functional failure. Resolve before affected acceptance.
- **Material:** a meaningful detectable presentation, responsiveness or
  gameplay difference. Resolve before affected acceptance.
- **Credible latent risk:** an identified plausible mechanism for a material
  consequence not yet observed. Investigate proportionately; retain the
  affected acceptance hold until sufficiently bounded.
- **Immaterial:** evidence bounds the discrepancy and excludes credible
  material consequences for the stated scope. Record the rationale; remove
  from release-critical work, retaining the underlying diagnostic evidence.
- **Unresolved:** evidence is insufficient to decide. Define the cheapest
  meaningful discriminator and its decision endpoint; do not pursue open-ended
  research or silently award acceptance.

Document the observed discrepancy, affected requirement or plausible risk,
evidence scope, disposition and reason in the existing evidence record or
handoff. For a materiality inference, specify relevant scenarios and remaining
limitations; no arbitrary tolerances, blanket masks or unsupported claims.
Keep exact comparisons useful for diagnosis. Equality of internal state is
not independently required by product QA; exact integrity, identity and
provenance assertions remain required where they protect the contract.
Historical research findings and strict-comparison outcomes remain intact.

Prioritize known material product defects, missing functionality, stability
and integrity risks, completing player journeys, cost-effective acceptance,
then optional research. Before another investigation ask what product
decision the result changes, choose the cheapest meaningful discriminator
and act on the result. If it changes no product decision, defer it to research.
Do not restart productive in-flight work merely because policy changes.

## Formal qualification

When qualifying a release or course, follow the
[release ledger](docs/RELEASE-QUALITY-LEDGER.json) and its referenced contracts.
Use exact candidate/source identity, actual behavior and independent evidence
for the claims required. Consolidate qualification on a stable candidate.
Unfinished, simulated, skipped or diagnostic checks confer no acceptance by
themselves. Product pass claims require sufficient relevant evidence and
explicit disposition of known discrepancies; a strict diagnostic mismatch
is never by itself a product failure or a product pass.
Never self-certify a gate, claim a physical test that did not occur, or
transfer acceptance to another candidate without evidence satisfying its contract.

For course progress, use the [current acceptance register](docs/ORIGINAL-COURSE-EVENT-CENSUS.md)
and its generated product_quality_metrics. Report functional completion,
product qualification and historical strict admission separately. Update the
existing source register only when new evidence or a justified adjudication
changes a course row; regenerate and check the census in the same PR.
Fidelity owns course-row reconciliation; Windows supplies matching build and
player-journey evidence. Do not duplicate register edits or certify a release
gate on the basis of functional completion. A missing review is unadjudicated,
not a failed course. Close the cheapest meaningful product gap against a
stable candidate, instead of repeating strict machine comparisons without
an observable or credible material consequence.

## Boundaries

Protect credentials, saves, user data and repository/CI integrity. No source
ROMs, proprietary binaries or private evidence in public artifacts; keep
distributable builds ROM-free. Respect licenses and platform restrictions.
Hosted experiments must remain isolated and least-privileged. Any owner-PC
access must be authorized, bounded and non-destructive; no unattended runner,
unrelated personal files, machine changes, persistent services or destructive
fault tests. Preserve explicit owner product decisions, including the hold
on new 3D model recreation. Do not change scheduled tasks without owner direction.

## Agent model attribution

For cross-project effectiveness comparisons, include a short footer in every agent-authored PR and issue, and in substantive PR/issue comments, reviews and existing handoffs:

- `Development model: <provider and exact model/version as exposed by the runtime>`
- `Agent session: <non-sensitive session identifier, if available>`
- `Contributors: <known other models and their material roles, if applicable>`

Use the actual runtime identifier, including the exact snapshot/version when exposed; otherwise state the known model and that the version is unavailable, or `unknown`. Never infer a model from writing style, agent name or a predecessor's identity. Preserve earlier attribution when taking over a PR and credit implementation, review, repair or integration separately. For authorized direct commits without a PR, use the same model attribution in the commit message. Never publish private session URLs, tokens or sensitive identifiers.

Apply prospectively in ordinary records; no historical backfill, new reports, telemetry, CI checks or merge gates. Usage and elapsed time are separate observations: record only actual available measurements with their scope in an existing session handoff, or leave them to the owner. Do not infer progress or cost from PR counts alone.
