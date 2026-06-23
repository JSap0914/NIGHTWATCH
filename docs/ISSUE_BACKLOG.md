# NIGHTWATCH GitHub Issue Backlog

This backlog converts the holistic repository review into issue-ready work.
GitHub write access is not available from this environment, so these entries are
prepared for maintainers to create as real GitHub issues. Each issue should be
opened with the listed owner, labels, priority, and acceptance criteria.

Recommended creation order:

1. Create the labels listed in `docs/OWNERSHIP.md`.
2. Create the GitHub teams listed in `docs/OWNERSHIP.md`.
3. Open the P0 issues below first.
4. Link each implementation PR to its issue with `Fixes #<issue>`.

## P0: Keep the App Safe and Usable

### 1. Fix simulator quickstart and missing CLI references

- **Owner:** `@THOClabs/nightwatch-platform-runtime`
- **Support:** `@THOClabs/nightwatch-docs-product`
- **Labels:** `bug`, `area:platform-runtime`, `area:docs-product`, `needs-triage`
- **Why:** README and docs reference `python -m nightwatch.cli --simulate`, but
  the package exposes `nightwatch.main` with `--simulator`.
- **Acceptance criteria:**
  - README and quickstart docs use commands that exist.
  - Simulator startup command is validated in a clean environment or documented
    with exact prerequisites.
  - Any stale `nightwatch.cli` references are removed or backed by a real CLI.

### 2. Resolve production Docker healthcheck mismatch

- **Owner:** `@THOClabs/nightwatch-devops-release`
- **Support:** `@THOClabs/nightwatch-platform-runtime`
- **Labels:** `bug`, `area:devops-release`, `area:platform-runtime`, `safety`
- **Why:** Production compose files and preflight docs reference HTTP health
  endpoints, but the core runtime does not expose an HTTP server.
- **Acceptance criteria:**
  - Docker healthchecks match an implemented health surface, or docs/compose are
    corrected to use a supported check.
  - Preflight checklist reflects the same command.
  - Failure behavior is documented for live observatory operations.

### 3. Fix systemd service lifecycle drift

- **Owner:** `@THOClabs/nightwatch-devops-release`
- **Support:** `@THOClabs/nightwatch-platform-runtime`, `@THOClabs/nightwatch-safety-reliability`
- **Labels:** `bug`, `area:devops-release`, `area:safety-reliability`, `safety`
- **Why:** `deploy/systemd/nightwatch.service` declares `Type=notify`,
  `WatchdogSec=30`, and `--shutdown`, but the application does not implement
  `sd_notify` or a `--shutdown` CLI flag.
- **Acceptance criteria:**
  - systemd unit matches application behavior, or application implements the
    advertised lifecycle hooks.
  - Safe shutdown behavior is tested or manually validated.
  - Deployment docs describe operator expectations.

### 4. Make unit-test CI fail on test failures

- **Owner:** `@THOClabs/nightwatch-devops-release`
- **Support:** `@THOClabs/nightwatch-test-infrastructure`
- **Labels:** `bug`, `area:devops-release`, `area:test-infra`
- **Why:** Unit tests currently suppress pytest failure with
  `|| echo "Tests completed"`, so green CI can hide broken tests.
- **Acceptance criteria:**
  - Unit-test job fails when pytest fails.
  - Coverage artifacts still upload on failure.
  - Any intentionally flaky tests are explicitly skipped or moved to a separate
    advisory job with a tracking issue.

### 5. Make lint and typecheck CI meaningfully blocking

- **Owner:** `@THOClabs/nightwatch-devops-release`
- **Support:** `@THOClabs/nightwatch-platform-runtime`
- **Labels:** `maintenance`, `area:devops-release`, `area:platform-runtime`
- **Why:** Ruff and mypy jobs emit warnings or use `continue-on-error`, which
  makes quality gates advisory even on regressions.
- **Acceptance criteria:**
  - Blocking checks use the same configuration as `pyproject.toml`.
  - Known legacy exceptions are documented with explicit ignores.
  - New code cannot add untracked lint/typecheck regressions.

### 6. Establish GitHub teams, labels, and CODEOWNERS enforcement

- **Owner:** `@THOClabs/nightwatch-maintainers`
- **Support:** `@THOClabs/nightwatch-devops-release`
- **Labels:** `maintenance`, `area:devops-release`
- **Why:** Ownership is now documented locally, but GitHub teams and labels must
  exist for CODEOWNERS review and issue routing to work.
- **Acceptance criteria:**
  - Teams from `docs/OWNERSHIP.md` exist or CODEOWNERS is updated to actual
    usernames.
  - Labels from `docs/OWNERSHIP.md` exist.
  - Branch protection requires CODEOWNERS review and required status checks.

## P1: Release and Maintenance Hygiene

### 7. Reconcile version strings across package, runtime, and releases

- **Owner:** `@THOClabs/nightwatch-devops-release`
- **Support:** `@THOClabs/nightwatch-platform-runtime`
- **Labels:** `bug`, `area:devops-release`, `area:platform-runtime`
- **Why:** Version data differs across `pyproject.toml`, `nightwatch/__init__.py`,
  `nightwatch/constants.py`, and release workflow-generated files.
- **Acceptance criteria:**
  - One source of truth for versioning is documented and enforced.
  - Release workflow no longer creates conflicting version artifacts.
  - Tests or build checks verify the runtime version matches package metadata.

### 8. Consolidate dependency sources and document lockfile usage

- **Owner:** `@THOClabs/nightwatch-devops-release`
- **Support:** `@THOClabs/nightwatch-platform-runtime`, `@THOClabs/nightwatch-voice-ai`
- **Labels:** `maintenance`, `area:devops-release`
- **Why:** Dependencies are split across `pyproject.toml`, requirements files,
  and `uv.lock`, but installation and CI do not clearly use one authority.
- **Acceptance criteria:**
  - The chosen dependency workflow is documented in README and install docs.
  - CI uses the same dependency source as local development.
  - Services and voice dependencies are kept in sync with the lock strategy.

### 9. Add Dependabot or Renovate

- **Owner:** `@THOClabs/nightwatch-devops-release`
- **Support:** `@THOClabs/nightwatch-safety-reliability`
- **Labels:** `maintenance`, `security`, `area:devops-release`
- **Why:** There is no automated dependency or GitHub Actions update workflow.
- **Acceptance criteria:**
  - Python dependency update automation is configured.
  - GitHub Actions update automation is configured.
  - Safety-sensitive dependency updates require appropriate review.

### 10. Broaden vulnerability scanning

- **Owner:** `@THOClabs/nightwatch-devops-release`
- **Support:** `@THOClabs/nightwatch-voice-ai`
- **Labels:** `security`, `area:devops-release`, `area:voice-ai`
- **Why:** Current `pip-audit` scans only `services/requirements.txt`, skipping
  voice and development dependencies.
- **Acceptance criteria:**
  - Vulnerability scanning covers service, voice, and dev dependency surfaces.
  - High or critical findings fail CI unless explicitly waived.
  - Waivers include expiration dates and owner approval.

### 11. Merge contradictory contributor guidance

- **Owner:** `@THOClabs/nightwatch-docs-product`
- **Support:** `@THOClabs/nightwatch-maintainers`
- **Labels:** `documentation`, `area:docs-product`
- **Why:** Root `CONTRIBUTING.md` says the project is not accepting large code
  contributions, while `docs/CONTRIBUTING.md` describes a full PR workflow.
- **Acceptance criteria:**
  - One authoritative contributor path is documented.
  - Root and docs references agree about project maturity and accepted work.
  - Safety-critical contribution requirements are preserved.

### 12. Fix documentation config path drift

- **Owner:** `@THOClabs/nightwatch-docs-product`
- **Support:** `@THOClabs/nightwatch-platform-runtime`
- **Labels:** `bug`, `documentation`, `area:docs-product`, `area:platform-runtime`
- **Why:** Docs cite `config/nightwatch.yaml`,
  `deploy/scripts/config.yaml.example`, and other paths that do not exist.
- **Acceptance criteria:**
  - Docs consistently reference actual config search paths.
  - Missing templates are added or references are removed.
  - Installation and preflight docs use the same config path language.

### 13. Align Python version badges and requirements

- **Owner:** `@THOClabs/nightwatch-docs-product`
- **Support:** `@THOClabs/nightwatch-devops-release`
- **Labels:** `documentation`, `area:docs-product`, `area:devops-release`
- **Why:** README badge says Python 3.10+, while `pyproject.toml` requires
  Python 3.11+.
- **Acceptance criteria:**
  - README, docs, CI, and package metadata state the same supported versions.
  - Unsupported versions are not implied in badges or quickstart commands.

### 14. Standardize GitHub organization slug references

- **Owner:** `@THOClabs/nightwatch-docs-product`
- **Support:** `@THOClabs/nightwatch-maintainers`
- **Labels:** `documentation`, `area:docs-product`
- **Why:** Repository URLs alternate between `THOClabs` and `THOC-Labs`.
- **Acceptance criteria:**
  - README badges, package URLs, changelog links, and docs use the canonical
    repository owner.
  - Redirecting aliases are removed unless intentionally documented.

### 15. Register all pytest markers in one place

- **Owner:** `@THOClabs/nightwatch-test-infrastructure`
- **Support:** `@THOClabs/nightwatch-hardware-integration`
- **Labels:** `maintenance`, `area:test-infra`, `area:hardware-integration`
- **Why:** `alpaca` and `indi` markers are registered dynamically in integration
  test code, while pytest uses strict markers from `pyproject.toml`.
- **Acceptance criteria:**
  - All supported markers are declared in `pyproject.toml`.
  - Marker usage is documented for local and CI runs.
  - Unknown markers fail tests as intended.

### 16. Document hardware test execution and skip policy

- **Owner:** `@THOClabs/nightwatch-test-infrastructure`
- **Support:** `@THOClabs/nightwatch-hardware-integration`, `@THOClabs/nightwatch-safety-reliability`
- **Labels:** `area:test-infra`, `blocked:hardware`, `safety`
- **Why:** Hardware tests exist but are not run in CI, and operators need a clear
  policy for when and how to run them.
- **Acceptance criteria:**
  - Hardware test prerequisites and skip behavior are documented.
  - Safety precautions are listed for each live-hardware category.
  - CI clearly separates simulator, integration, e2e, and hardware jobs.

### 17. Use the test compose file or remove drift

- **Owner:** `@THOClabs/nightwatch-test-infrastructure`
- **Support:** `@THOClabs/nightwatch-devops-release`
- **Labels:** `maintenance`, `area:test-infra`, `area:devops-release`
- **Why:** `docker/docker-compose.test.yml` exists, but CI primarily uses the dev
  compose file.
- **Acceptance criteria:**
  - CI uses the test compose file, or the unused file is removed.
  - Simulator service names and health assumptions are documented.
  - Local test commands match CI topology.

### 18. Fix pre-commit hook drift

- **Owner:** `@THOClabs/nightwatch-devops-release`
- **Support:** `@THOClabs/nightwatch-docs-product`
- **Labels:** `maintenance`, `area:devops-release`, `area:docs-product`
- **Why:** `doc8` targets RST while docs are Markdown, and commitizen is present
  without project configuration.
- **Acceptance criteria:**
  - Pre-commit hooks match repository file types and commit policy.
  - Commitizen is configured or removed.
  - Local pre-commit and CI checks are consistent.

## P2: Architecture and Product Evolution

### 19. Plan orchestrator decomposition behind stable interfaces

- **Owner:** `@THOClabs/nightwatch-platform-runtime`
- **Support:** `@THOClabs/nightwatch-safety-reliability`
- **Labels:** `maintenance`, `area:platform-runtime`, `area:safety-reliability`
- **Why:** `nightwatch/orchestrator.py` is a large central module, increasing
  coupling and review burden.
- **Acceptance criteria:**
  - A design issue identifies boundaries for lifecycle, registry, command, and
    safety coordination responsibilities.
  - No safety behavior changes occur without tests.
  - Refactor work is split into small follow-up issues.

### 20. Plan voice tool decomposition

- **Owner:** `@THOClabs/nightwatch-voice-ai`
- **Support:** `@THOClabs/nightwatch-safety-reliability`
- **Labels:** `maintenance`, `area:voice-ai`, `area:safety-reliability`
- **Why:** Telescope voice tools are large and safety-sensitive.
- **Acceptance criteria:**
  - Tool categories and shared confirmation/safety patterns are documented.
  - Refactor preserves existing tool names and responses unless explicitly
    changed by linked issues.
  - Safety-critical commands retain confirmation requirements.

### 21. Deduplicate simulator implementations

- **Owner:** `@THOClabs/nightwatch-test-infrastructure`
- **Support:** `@THOClabs/nightwatch-hardware-integration`
- **Labels:** `maintenance`, `area:test-infra`, `area:hardware-integration`
- **Why:** Simulator code appears under both `services/simulators/` and
  `docker/simulators/`, making ownership and lifecycle unclear.
- **Acceptance criteria:**
  - Simulator inventory documents purpose and owner for each simulator.
  - Duplicate behavior is consolidated or justified.
  - CI and local docs point to the canonical simulator path.

### 22. Update roadmap to current project state

- **Owner:** `@THOClabs/nightwatch-docs-product`
- **Support:** `@THOClabs/nightwatch-maintainers`
- **Labels:** `documentation`, `area:docs-product`
- **Why:** Roadmap and release docs include stale dates and conflicting v0.1
  status language.
- **Acceptance criteria:**
  - Roadmap reflects current alpha status without stale calendar promises.
  - Release readiness criteria are issue-driven.
  - Completed, active, and future work are clearly separated.

### 23. Add a unified local development entrypoint

- **Owner:** `@THOClabs/nightwatch-devops-release`
- **Support:** `@THOClabs/nightwatch-test-infrastructure`
- **Labels:** `enhancement`, `area:devops-release`, `area:test-infra`
- **Why:** There is no Makefile, tox config, or equivalent single entrypoint for
  common local commands.
- **Acceptance criteria:**
  - Common commands exist for setup, unit tests, lint, typecheck, simulator
    tests, and docs checks.
  - README and contributing docs reference the same commands.
  - CI uses or mirrors the same command set.

### 24. Add release readiness dashboard issue

- **Owner:** `@THOClabs/nightwatch-devops-release`
- **Support:** `@THOClabs/nightwatch-maintainers`
- **Labels:** `maintenance`, `area:devops-release`
- **Why:** Release readiness is spread across changelog, release checklist,
  roadmap, and CI.
- **Acceptance criteria:**
  - A tracking issue lists release blockers and links child issues.
  - Release checklist uses current package/build workflow.
  - The release issue is closed only after tags, changelog, docs, and artifacts
    are validated.

### 25. Add observability requirements for remote operation

- **Owner:** `@THOClabs/nightwatch-platform-runtime`
- **Support:** `@THOClabs/nightwatch-safety-reliability`, `@THOClabs/nightwatch-devops-release`
- **Labels:** `enhancement`, `area:platform-runtime`, `area:safety-reliability`
- **Why:** Remote observatory use depends on clear health, logging, and operator
  visibility, but health surfaces and docs are inconsistent.
- **Acceptance criteria:**
  - Required health signals are listed for runtime, safety, devices, and voice.
  - Deployment healthchecks are mapped to implemented signals.
  - Operator docs describe how to inspect and respond to degraded states.

### 26. Create issue epic for safety interlock regression coverage

- **Owner:** `@THOClabs/nightwatch-safety-reliability`
- **Support:** `@THOClabs/nightwatch-test-infrastructure`
- **Labels:** `safety`, `area:safety-reliability`, `area:test-infra`
- **Why:** Safety tests exist, but every safety-changing PR should map to a
  regression case or explicit non-applicability statement.
- **Acceptance criteria:**
  - Safety-critical paths have documented regression-test expectations.
  - PR template points contributors to the safety issue template and test areas.
  - Missing safety tests are tracked as child issues.

### 27. Clarify local AI model lifecycle ownership

- **Owner:** `@THOClabs/nightwatch-voice-ai`
- **Support:** `@THOClabs/nightwatch-devops-release`
- **Labels:** `maintenance`, `area:voice-ai`, `area:devops-release`
- **Why:** Whisper, Piper, and LLM model handling span runtime code, deployment,
  and docs.
- **Acceptance criteria:**
  - Model download, cache, update, and compatibility policy is documented.
  - GPU/CPU fallback behavior is clear.
  - Deployment docs identify disk and accelerator requirements.

### 28. Add operator runbooks for common failure modes

- **Owner:** `@THOClabs/nightwatch-docs-product`
- **Support:** `@THOClabs/nightwatch-safety-reliability`
- **Labels:** `documentation`, `safety`, `area:docs-product`
- **Why:** Troubleshooting docs exist, but issue-driven operator runbooks should
  cover weather failure, mount comms loss, enclosure fault, and voice outage.
- **Acceptance criteria:**
  - Each runbook lists symptoms, immediate safe action, diagnosis, and recovery.
  - Runbooks reference implemented commands and logs.
  - Safety owner reviews all operator mitigation language.

### 29. Create public project board lanes

- **Owner:** `@THOClabs/nightwatch-maintainers`
- **Support:** `@THOClabs/nightwatch-docs-product`
- **Labels:** `maintenance`
- **Why:** A visible issue board will keep current and future assignments from
  becoming invisible in merged PR history.
- **Acceptance criteria:**
  - Board lanes include Triage, Ready, In Progress, Needs Hardware, Review,
    Blocked, and Done.
  - Issues are grouped by area label and priority.
  - P0 issues from this backlog are added first.

### 30. Clean up capability-probe issues

- **Owner:** `@THOClabs/nightwatch-maintainers`
- **Support:** none
- **Labels:** `maintenance`
- **Why:** The repository currently has open test issues titled
  `TEST: capability probe (will close)` and `TEST - delete me (capability probe)`.
- **Acceptance criteria:**
  - Confirm whether the issues are still needed.
  - Close or delete them if they are only probes.
  - Replace probe issues with the real backlog issues above.
