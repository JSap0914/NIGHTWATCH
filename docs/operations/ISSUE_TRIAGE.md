# GitHub Issue Triage Process

GitHub issues are the source of truth for NIGHTWATCH work. Roadmap ideas,
operator problems, bugs, incidents, hardware findings, and maintenance chores
should all become issues before implementation starts.

## Required issue fields

Every issue must include:

- Owner role from `docs/operations/TEAM_OWNERSHIP.md`
- Component or path
- Type: bug, feature, maintenance, incident, documentation, safety-review
- Priority: P0, P1, P2, or P3
- Safety impact: safety-critical, safety-adjacent, or none
- Acceptance criteria
- Validation plan

## Priority rubric

| Priority | Meaning | Examples |
| --- | --- | --- |
| P0 | Blocks safe operation or can damage equipment/data if unresolved | Unsafe command execution, broken emergency stop, install docs that start the wrong service |
| P1 | Blocks reliable continued use or release confidence | Non-blocking CI failures, broken deployment units, missing config examples |
| P2 | Important feature, maintainability, or operator experience work | API doc drift, roadmap cleanup, simulator enhancements |
| P3 | Nice-to-have or exploratory work | UI polish, future hardware ideas, research spikes |

## Label taxonomy

Repository admins should create and use these labels:

### Type

- `type: bug`
- `type: feature`
- `type: maintenance`
- `type: documentation`
- `type: incident`
- `type: safety-review`

### Priority

- `priority: p0`
- `priority: p1`
- `priority: p2`
- `priority: p3`

### Component

- `component: core`
- `component: safety`
- `component: hardware`
- `component: imaging`
- `component: voice-ai`
- `component: ops`
- `component: qa`
- `component: docs`
- `component: security`

### Safety impact

- `safety: critical`
- `safety: adjacent`
- `safety: none`

### Lifecycle

- `status: needs-triage`
- `status: ready`
- `status: blocked`
- `status: in-progress`
- `status: needs-validation`
- `status: done`

## Triage workflow

1. New issue arrives with `status: needs-triage`.
2. Triage lead checks for duplicates and confirms the issue has a clear problem
   statement.
3. Triage lead assigns owner role, priority, component, safety impact, and
   required validation.
4. Component owner rewrites acceptance criteria if needed.
5. Issue moves to `status: ready`.
6. Implementer links the issue in a PR.
7. Reviewer confirms acceptance criteria and validation evidence.
8. Issue closes only when linked PRs merge and any operator documentation is
   updated.

## Safety-critical issue handling

Issues with `safety: critical` require:

- Safety and Controls Lead as owner or reviewer.
- Explicit statement of fail-safe behavior.
- Simulator validation before hardware validation.
- Hardware validation checklist if real equipment is affected.
- Rollback or safe-stop instructions.

## Incident issues

Create an incident issue for any production or field event involving:

- Unsafe weather state, missed weather veto, or stale weather data.
- Unexpected mount movement, failure to park, or tracking runaway.
- Enclosure, power, or UPS fault.
- Voice command misunderstood in a way that could move equipment.
- Data loss, failed backup, or failed restore.
- Service crash during an observing session.

Each incident issue should spawn follow-up bug or maintenance issues before it is
closed.

## Seed backlog process

Use `docs/operations/ISSUE_BACKLOG.md` as the initial backlog. Create one GitHub
issue per seed item, preserve the title, labels, owner role, and acceptance
criteria, and close the seed item only when the live GitHub issue exists.
