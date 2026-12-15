# UR-Recomp development policy

Owner direction, 2026-12-15. Deliver working software and preserve the declared
product requirements. Complete coherent functionality first, with proportionate
verification as you work; consolidate broad testing, review and hardening when
the feature or candidate is ready. Optimize for useful integrated outcomes, not
reports, tests, PR counts, or infrastructure for its own sake.

## Authority and autonomy

- [Project plan](docs/PROJECT-PLAN.md) and applicable subsystem specifications
  define the intended product. [Release ledger](docs/RELEASE-QUALITY-LEDGER.json)
  and its referenced acceptance contracts define formal qualification.
- Agents choose implementation, architecture, tools, task order, research depth,
  review and delegation according to the problem. The [Skills library](skills/CAPABILITY-ARCHITECTURE.md)
  and engineering guides are optional references; no prescribed methodology,
  document length, investigation quota, or arbitrary number of attempts.
- Prefer suitable existing implementations, libraries, and tested tools over
  bespoke engineering. Verify compatibility, licenses and provenance; do not
  copy proprietary material. Investigate only what would change a decision.
- The two existing scheduled workstreams remain useful coordination defaults.
  Consult the live branch checkpoint for continuity, not as a rigid assignment.
  See the brief [execution guide](docs/EXECUTION-FIRST-OPERATING-MODEL.md).
  Historical boards, dated queue entries, research plans, and progress records
  are references, not mandatory dispatch steps.

## Development and verification

Work from current source and relevant in-flight changes. Pick the most valuable
actionable outcome; implement meaningful changes and finish or integrate work
rather than creating another plan. Repair missing tooling when it blocks
delivery; otherwise choose independent productive work when waiting or blocked.

Use local, hosted or other authorized execution where appropriate. Verify
changed behavior and the important regressions with the cheapest trustworthy
tests. Reuse valid evidence and existing builds when their inputs match.
Run the broad suite when shared or uncertain impact, required checks, or
integrated candidate qualification warrants it; do not manually dispatch the
full suite simply because a documentation-only or narrowly scoped PR did not
trigger it. Let applicable automatic checks run once on a coherent revision;
rerun failed or invalidated checks, not unrelated successes.

Diagnose failures at their cause (implementation, test, fixture or environment).
Correct or retire obsolete tests when justified, without hiding real defects
or weakening required coverage to manufacture a pass. A test may be targeted
or deferred during development; state what was actually exercised. Ordinary
development PRs can be integrated with appropriate verification and risk-based
review, without separate intermediate reviewers or a formal release witness
for each change. Keep genuine security, data-integrity, licensing, and required
repository checks intact.

## Qualification and boundaries

Formal release/course acceptance is separate from development integration.
The release ledger remains authoritative: use exact candidate/source identity,
real behavior and independent evidence for the claims required by its contracts.
Unfinished, simulated, skipped or diagnostic checks do not confer acceptance.
Consolidate candidate review across applicable requirements and reuse evidence
only where its scope and identity support the claim. Never self-certify a gate
or claim a physical test that did not happen.

Protect credentials, saves, user data and repository/CI integrity. No source
ROMs, proprietary binaries or private evidence in public artifacts; respect
licenses and platform restrictions. Keep distributable builds ROM-free.
Hosted experimental code must remain isolated and least-privileged. The owner's
PC is an optional, bounded, non-destructive test station, not an unattended
runner; no unrelated personal files, machine changes, persistent services or
destructive fault tests. Preserve explicit owner product decisions, including
the current hold on new 3D model recreation.

## Handoff

Use the PR/issue and existing workstream checkpoint for material results,
pending execution, blockers and next useful actions. Do not duplicate the
same status across the queue, scorecards, diary, prompts and specialist docs;
update specs only when the contract changes and the ledger only on actual
qualified acceptance. No mandatory report or checkpoint write for a no-change
invocation. Record evidence honestly, and leave enough context to resume.
