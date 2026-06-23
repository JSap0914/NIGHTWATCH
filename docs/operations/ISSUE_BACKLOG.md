# Seed GitHub Issue Backlog

Create one GitHub issue per item below. Preserve the title, owner role, labels,
priority, safety impact, and acceptance criteria when opening the issue.

Live issue creation requires GitHub write access. If using `gh`, create issues
with `gh issue create --title "<title>" --body-file <body-file> --label ...`.

## P0 and P1 operational issues

### 1. Fix documented simulator startup commands

- Owner role: Core Platform Lead
- Labels: `type: bug`, `priority: p1`, `component: docs`, `component: core`, `safety: adjacent`
- Problem: `README.md` and `docs/QUICKSTART.md` reference `python -m nightwatch.cli --simulate`, but the current entrypoint is `nightwatch.main` and the current flag is `--simulator`.
- Acceptance criteria:
  - All quickstart commands use an entrypoint that exists.
  - Simulator flag spelling matches `nightwatch.main`.
  - A smoke test or documented command verifies startup help output.

### 2. Fix systemd stop behavior and `--shutdown` drift

- Owner role: Operations and Reliability Lead
- Labels: `type: bug`, `priority: p0`, `component: ops`, `component: safety`, `safety: critical`
- Problem: `deploy/systemd/nightwatch.service` defines `ExecStop=... --shutdown`, but the CLI parser does not support `--shutdown`.
- Acceptance criteria:
  - systemd stop behavior invokes a supported graceful shutdown path.
  - Emergency park/close behavior is documented.
  - Validation covers `systemctl stop nightwatch` or an equivalent simulator test.

### 3. Fix Wyoming systemd service entrypoint

- Owner role: Voice and AI Lead
- Labels: `type: bug`, `priority: p1`, `component: voice-ai`, `component: ops`, `safety: adjacent`
- Problem: `nightwatch-wyoming.service` references `voice.wyoming_server`, but the repository contains `voice/wyoming/stt_server.py`, `voice/wyoming/tts_server.py`, and `voice/wyoming/startup.py`.
- Acceptance criteria:
  - systemd service starts real repository modules.
  - STT and TTS ports are documented.
  - Service startup is validated without telescope hardware.

### 4. Add checked-in example configuration

- Owner role: Core Platform Lead
- Labels: `type: maintenance`, `priority: p1`, `component: core`, `component: docs`, `safety: adjacent`
- Problem: Install docs reference example config files that are not present.
- Acceptance criteria:
  - Repository includes a sanitized example config matching `NightwatchConfig`.
  - Install docs point to that example.
  - Example defaults are simulator-safe or clearly marked for hardware editing.

### 5. Make unit tests fail CI on real failures

- Owner role: Test and Validation Lead
- Labels: `type: maintenance`, `priority: p1`, `component: qa`, `component: ops`, `safety: adjacent`
- Problem: CI unit test steps currently mask failures with `|| echo "Tests completed"`.
- Acceptance criteria:
  - Unit test job exits non-zero when tests fail.
  - Known flaky or hardware-only tests are explicitly skipped or separated.
  - PR template names the blocking check.

### 6. Make lint and format checks actionable

- Owner role: Test and Validation Lead
- Labels: `type: maintenance`, `priority: p1`, `component: qa`, `component: core`, `safety: none`
- Problem: Ruff lint and format checks are advisory in CI.
- Acceptance criteria:
  - Repository has a clear baseline for ruff checks.
  - CI fails for new lint/format regressions in scoped paths.
  - Contributor docs list exact local commands.

### 7. Establish a single version source of truth

- Owner role: Core Platform Lead
- Labels: `type: maintenance`, `priority: p1`, `component: core`, `component: ops`, `safety: none`
- Problem: Version values differ across `pyproject.toml`, package `__init__` files, and release automation.
- Acceptance criteria:
  - Runtime, package metadata, and release workflow use one version source.
  - Tests verify `nightwatch --version`.
  - Release docs are updated.

### 8. Align API reference with current modules

- Owner role: Documentation Lead
- Labels: `type: documentation`, `priority: p1`, `component: docs`, `component: core`, `safety: adjacent`
- Problem: API docs reference module names that appear stale relative to current service files.
- Acceptance criteria:
  - API docs import paths match repository files.
  - Removed or renamed modules are documented in a migration note.
  - Docs review includes affected component owners.

### 9. Add disaster recovery and restore validation

- Owner role: Operations and Reliability Lead
- Labels: `type: maintenance`, `priority: p1`, `component: ops`, `component: safety`, `safety: adjacent`
- Problem: Backup/upgrade scripts exist, but restore validation and disaster recovery procedures are not consolidated.
- Acceptance criteria:
  - Runbook explains backup scope, restore steps, and validation commands.
  - Restore drill creates an issue or checklist result.
  - Captures, configs, logs, and service state are explicitly covered.

### 10. Define hardware commissioning gates

- Owner role: Hardware Integration Lead
- Labels: `type: safety-review`, `priority: p0`, `component: hardware`, `component: safety`, `safety: critical`
- Problem: The repo has simulator and hardware plans, but real-equipment readiness gates need explicit owner signoff.
- Acceptance criteria:
  - Hardware gate checklist exists for mount, weather, enclosure, power, camera, and voice.
  - Each gate names simulator validation, bench validation, and field validation.
  - Safety and Controls Lead signoff is required before real motion.

### 11. Convert release workflow tests to blocking

- Owner role: Operations and Reliability Lead
- Labels: `type: maintenance`, `priority: p1`, `component: ops`, `component: qa`, `safety: adjacent`
- Problem: Release workflow tests mask failures during validation.
- Acceptance criteria:
  - Release candidate cannot build artifacts if validation tests fail.
  - Failure output remains readable.
  - Release checklist matches CI behavior.

### 12. Align configuration path docs with runtime discovery

- Owner role: Core Platform Lead
- Labels: `type: bug`, `priority: p1`, `component: core`, `component: docs`, `safety: adjacent`
- Problem: Configuration docs mention paths not searched by `get_config_paths()`.
- Acceptance criteria:
  - Docs and runtime discovery list the same default paths, or the difference is explicitly explained.
  - Tests cover default config path ordering.
  - Install docs use a supported path.

## P2 backlog

### 13. Deduplicate and reconcile contributor docs

- Owner role: Documentation Lead
- Labels: `type: documentation`, `priority: p2`, `component: docs`, `safety: none`
- Problem: Top-level `CONTRIBUTING.md` and `docs/CONTRIBUTING.md` overlap and differ.
- Acceptance criteria:
  - One document is canonical.
  - The other links to the canonical document or is removed.
  - Branch, test, issue, and owner guidance are consistent.

### 14. Resolve roadmap and status drift

- Owner role: Observatory Program Lead
- Labels: `type: documentation`, `priority: p2`, `component: docs`, `safety: none`
- Problem: README status and ROADMAP release status disagree.
- Acceptance criteria:
  - README and ROADMAP describe the same current release state.
  - Completed, planned, and speculative work are separated.
  - Roadmap items link to live GitHub issues.

### 15. Add simulator smoke test workflow

- Owner role: Test and Validation Lead
- Labels: `type: maintenance`, `priority: p2`, `component: qa`, `component: ops`, `safety: adjacent`
- Problem: Continued operation needs a fast no-hardware validation path.
- Acceptance criteria:
  - CI has a simulator smoke test job.
  - Job validates startup, health, weather, safety veto, and one harmless voice/tool command.
  - Hardware-only tests remain opt-in.

### 16. Define alert escalation and on-call routing

- Owner role: Operations and Reliability Lead
- Labels: `type: maintenance`, `priority: p2`, `component: ops`, `component: safety`, `safety: critical`
- Problem: Alert code exists, but operator escalation policy is not clearly documented.
- Acceptance criteria:
  - Runbook defines alert severity and escalation order.
  - Critical alerts include who is paged and expected operator action.
  - Alert tests cover at least one critical path.

### 17. Add observability expectations

- Owner role: Operations and Reliability Lead
- Labels: `type: maintenance`, `priority: p2`, `component: ops`, `safety: adjacent`
- Problem: Metrics and logs are referenced, but service-level expectations are not documented.
- Acceptance criteria:
  - Define minimum logs, metrics, health checks, and retention.
  - Document dashboards or commands used during observing sessions.
  - Add follow-up issues for missing instrumentation.

### 18. Add issue/project board automation

- Owner role: Observatory Program Lead
- Labels: `type: maintenance`, `priority: p2`, `component: ops`, `safety: none`
- Problem: Issue lifecycle labels exist in process docs, but no automation routes new issues.
- Acceptance criteria:
  - New issues receive `status: needs-triage`.
  - Issue templates set type/component labels.
  - Project board columns mirror triage lifecycle.

### 19. Add dependency update workflow

- Owner role: Security and Supply Chain Lead
- Labels: `type: maintenance`, `priority: p2`, `component: security`, `component: ops`, `safety: adjacent`
- Problem: Dependency update cadence and validation requirements are not documented.
- Acceptance criteria:
  - Dependabot is configured for Python and GitHub Actions.
  - Update PRs require unit tests and simulator smoke tests.
  - Security updates have an expedited review path.

### 20. Document operator incident review

- Owner role: Operations and Reliability Lead
- Labels: `type: incident`, `priority: p2`, `component: ops`, `component: docs`, `safety: adjacent`
- Problem: Incidents need a repeatable follow-up process.
- Acceptance criteria:
  - Incident template captures timeline, impact, root cause, and follow-up issues.
  - Runbook links to the template.
  - Closure requires all P0 follow-ups to be filed.

## Feature backlog seeds

### 21. Complete imaging camera integration

- Owner role: Imaging Systems Lead
- Labels: `type: feature`, `priority: p2`, `component: imaging`, `safety: adjacent`
- Acceptance criteria:
  - Camera detection, exposure, gain, binning, cooling, and metadata are implemented or explicitly stubbed.
  - Simulator tests cover capture success and failure.
  - Operator docs include safe camera startup and shutdown.

### 22. Add local plate solving backend selection

- Owner role: Imaging Systems Lead
- Labels: `type: feature`, `priority: p2`, `component: imaging`, `safety: adjacent`
- Acceptance criteria:
  - Solver backend selection supports local Astrometry.net and ASTAP where available.
  - Solve failures do not trigger unsafe mount sync.
  - Results include enough metadata for downstream mount sync review.

### 23. Implement observation sequence executor gates

- Owner role: Core Platform Lead
- Labels: `type: feature`, `priority: p2`, `component: core`, `component: safety`, `safety: critical`
- Acceptance criteria:
  - Sequence execution checks cancellation and safety state between every motion/capture step.
  - Failed weather, mount, enclosure, or camera steps produce safe stop behavior.
  - End-to-end simulator tests cover a complete sequence and an interrupted sequence.

### 24. Add multi-sensor weather voting policy

- Owner role: Safety and Controls Lead
- Labels: `type: feature`, `priority: p2`, `component: safety`, `component: hardware`, `safety: critical`
- Acceptance criteria:
  - Weather voting policy is documented and tested.
  - Sensor disagreement fails safe.
  - Operator docs explain override restrictions.

### 25. Define secure remote dashboard scope

- Owner role: Observatory Program Lead
- Labels: `type: feature`, `priority: p3`, `component: ops`, `component: security`, `safety: adjacent`
- Acceptance criteria:
  - Dashboard scope separates read-only monitoring from manual override controls.
  - Security requirements are documented before implementation.
  - Safety-critical actions require explicit confirmation and owner review.
