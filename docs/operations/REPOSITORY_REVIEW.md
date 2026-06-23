# NIGHTWATCH Repository Review

Review date: 2026-06-23

This review covers the repository structure, operational process, documentation,
CI posture, and maintainability risks needed for continued use of the app.

## Executive summary

NIGHTWATCH has a broad Python codebase for autonomous observatory control, with
core runtime orchestration in `nightwatch/`, device integrations in `services/`,
voice support in `voice/`, and a substantial test suite under `tests/`.
The repository already has architecture, install, troubleshooting, hardware, and
preflight documentation.

The main operational gap is not lack of technical ambition; it is lack of an
enforced ownership and issue-management system. For a safety-sensitive hardware
application, the repository needs clear decision owners, mandatory issue triage,
stronger CI gates, and operator runbooks before relying on it for continued
observatory use.

## Repository map

| Area | Purpose | Review notes |
| --- | --- | --- |
| `nightwatch/` | CLI, config, orchestrator, safety interlock, health, watchdog, emergency response | Central runtime surface. Ownership should default to Core Platform, with Safety review for any command, interlock, or shutdown behavior. |
| `services/` | Device and domain services: mount, weather, camera, guiding, focus, catalog, ephemeris, alerts, power, enclosure, simulators | Broad hardware surface. Component ownership should be explicit and issue labels should identify the affected subsystem. |
| `voice/` | Wyoming STT/TTS servers, Whisper/Piper services, voice tools | Strong user-facing surface. Changes should include transcript/response examples and simulator validation. |
| `tests/` | Unit, integration, hardware, e2e, mocks, fixtures | Good breadth, but CI currently treats several quality gates as advisory. Safety-critical behavior needs blocking tests. |
| `deploy/`, `docker/` | systemd units, install/upgrade scripts, Docker Compose | Operationally important and currently affected by doc/runtime drift. |
| `.github/` | CI, release workflow, PR and issue templates | Good starting point; needs owner, priority, safety-impact, and triage workflow discipline. |
| `docs/` | Architecture, API, install, config, quickstart, troubleshooting, preflight, release, hardware plans | Extensive, but some paths and commands appear stale relative to current code. |

## Key findings

### 1. Ownership is not enforceable yet

- No CODEOWNERS file existed before this review.
- Issue templates had no required owner, component, severity, or safety impact.
- Safety-critical documentation asks for extra review, but the repository did not
  provide machine-readable ownership routing.

Action: create GitHub teams listed in `docs/operations/TEAM_OWNERSHIP.md`, keep
`.github/CODEOWNERS` current, and require CODEOWNERS review on protected
branches.

### 2. Issue tracking is not yet a working operating system

- Existing live issue list contained only two test/capability-probe issues.
- There was no visible triage lifecycle, priority rubric, component taxonomy, or
  seed backlog for maintainers to work from.

Action: use `docs/operations/ISSUE_TRIAGE.md` and
`docs/operations/ISSUE_BACKLOG.md` to seed one GitHub issue per backlog item and
assign each to the responsible component owner.

### 3. CI quality gates are partially advisory

Several CI steps use `|| true`, warnings, or `continue-on-error`, including unit
test execution, integration tests, ruff checks, formatting checks, mypy checks,
and release test execution. Advisory checks are useful while bootstrapping, but
they should not be the final state for a hardware-control system.

Action: convert the most important gates to blocking in priority order:
unit tests, core lint/format, safety-critical tests, release validation, then
integration/simulator smoke tests.

### 4. Documentation and runtime commands have drifted

Examples found during review:

- `README.md` and `docs/QUICKSTART.md` reference
  `python -m nightwatch.cli --simulate`, but the current runtime entrypoint is
  `nightwatch.main` and the current flag is `--simulator`.
- `deploy/systemd/nightwatch.service` uses `--shutdown`, but the CLI parser does
  not define that flag.
- `deploy/systemd/nightwatch-wyoming.service` references
  `voice.wyoming_server`, but the repository contains Wyoming STT/TTS modules
  under `voice/wyoming/`.
- Docs reference example config files that are not present in the repository.
- Some API docs reference module names that do not match current file names.

Action: file and resolve the corresponding backlog items before relying on the
install docs or systemd units for production operation.

### 5. Version metadata has multiple sources of truth

Observed values include `0.1.0-dev` in `pyproject.toml`,
`0.1.0` in `nightwatch/__init__.py`, and `0.5.0` in `services/__init__.py`.
The release workflow also writes `nightwatch/__version__.py`, while the runtime
imports `__version__` from `nightwatch`.

Action: choose one version source and update release automation and runtime
imports to use it consistently.

### 6. Operational continuity needs a runbook

The repository has preflight and troubleshooting guides, but it needs a clear
incident response and ongoing operations process: owner rotation, escalation,
backup/restore validation, dependency updates, CI failures, and hardware
commissioning gates.

Action: maintain runbooks and issue templates as first-class operational
artifacts; do not treat them as optional docs.

## Recommended operating rhythm

1. Weekly triage: review new issues, assign owner, priority, and acceptance
   criteria.
2. Safety review queue: review all safety-critical issues and PRs separately.
3. Dependency review: process Dependabot updates with simulator smoke tests.
4. Release readiness: every release candidate must pass unit tests, core lint,
   simulator smoke tests, and documented operator checks.
5. Post-incident review: every operational incident gets an incident issue and
   follow-up bug/task issues before closure.

## Immediate next step

Seed the GitHub issue backlog from `docs/operations/ISSUE_BACKLOG.md`, create the
GitHub teams from `docs/operations/TEAM_OWNERSHIP.md`, and make branch protection
require owner review and passing CI for `main`.
