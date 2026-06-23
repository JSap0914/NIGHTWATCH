# NIGHTWATCH — Holistic Repository & Codebase Review

**Date:** 2026-06-23
**Reviewer:** Automated holistic review (Cursor cloud agent)
**Scope:** Entire repository — source (`nightwatch/`, `services/`, `voice/`), tests, CI/CD,
packaging, deployment, documentation, and project governance.
**Goal:** Establish a clear, evidence-backed picture of project health, stand up an ownership
structure ("a complete team"), and seed a GitHub-issue backlog so features and bugs are
actively attended to.

---

## 1. Executive Summary

NIGHTWATCH is an ambitious, genuinely impressive autonomous-observatory system: ~64k lines of
Python across 97 source modules and 86 test files, covering mount control, imaging, guiding,
focus, weather, safety interlocks, scheduling, NLP, and a local voice pipeline. The breadth and
documentation quality are well above what is typical for a hobby/early-stage project.

However, the project is **not currently in a "continued, confident use" state**, primarily
because the quality gates that should protect it are **non-gating**, and several **runtime and
test defects are masked** as a result. The single most important theme of this review:

> **The CI pipeline reports green regardless of failures.** Unit-test, lint, and type-check
> steps all swallow their exit codes. As a result, real bugs (undefined names that raise
> `NameError`, broken test imports, API drift, hanging async tests) have accumulated without
> surfacing.

Fixing the quality gates first will make every subsequent fix verifiable. The backlog created
alongside this review (see `docs/governance/ISSUE_BACKLOG.md`) is ordered to do exactly that.

### Health scorecard

| Dimension | Rating | Notes |
|-----------|:------:|-------|
| Architecture & module structure | 🟢 Good | Clear service decomposition, orchestrator, cancellation tokens, safety interlocks. |
| Documentation breadth | 🟢 Good | Extensive `docs/`, build package, ADR folder started. |
| Test suite breadth | 🟡 Fair | 2,500+ passing tests, but 16 failing + 3 uncollectable + slow (~4 min) + non-gating. |
| CI/CD effectiveness | 🔴 Poor | Exit codes swallowed; pipeline cannot fail on real defects. |
| Dependency hygiene | 🔴 Poor | Unsatisfiable pin (`pyindi-client~=2.0.8`), runtime deps missing from manifest. |
| Runtime correctness | 🟡 At risk | 191 `F821` undefined-name flags; many are real `NameError`s in voice tools. |
| Release/version coherence | 🟡 Fair | Roadmap/README/CHANGELOG version & date claims are inconsistent. |
| Governance & ownership | 🔴 Missing | No `CODEOWNERS`, no maintainers/triage process (addressed by this PR). |

Severity legend: 🔴 critical/blocker · 🟠 high · 🟡 medium · 🔵 low/polish.

---

## 2. Method & Evidence

All findings below were reproduced in this environment (Python 3.12.3):

- `pytest tests/unit/` (with per-test `--timeout`) → **2,500 passed, 16 failed**, plus **4
  collection errors** (3 distinct root causes), wall time **~226 s**.
- `ruff check services/ voice/ nightwatch/` (full configured ruleset) → **2,675 findings**
  (1,818 auto-fixable). Top rule: `F821` undefined name (**191**).
- `ruff format --check` → **72 of 97 files** would be reformatted.
- `pip install -r services/requirements.txt` → **fails** on `pyindi-client~=2.0.8`.
- Import of `nightwatch` with only `services/requirements.txt` installed → **fails** (`pydantic`
  not declared there).
- Static read of `.github/workflows/ci.yml` confirming swallowed exit codes.

Commands are repeatable from the repo root with `PYTHONPATH=$(pwd)`.

---

## 3. Critical Findings (🔴 blockers)

### 3.1 CI/CD cannot fail — quality gates are cosmetic
`.github/workflows/ci.yml` neutralizes its own checks:

- Unit tests: `pytest ... 2>/dev/null || echo "Tests completed"` — stderr is discarded and a
  non-zero exit is converted into a success.
- Coverage threshold: emits `::warning::` only; never fails.
- Lint: `ruff check ... || true`.
- Type-check, integration, docker, security, e2e: `continue-on-error: true`.

**Impact:** A green check on `main`/PRs provides *no* signal. Regressions merge freely.
**Recommendation:** Make unit tests + lint (curated ruleset) + format-check **blocking**; keep
genuinely environment-dependent jobs (Alpaca/INDI simulators) non-blocking but visible.

### 3.2 Dependency manifest is broken / incomplete
- `services/requirements.txt` pins `pyindi-client~=2.0.8`, which **does not exist** on PyPI
  (available: `0.2.x`, `2.1.3+`). A clean `pip install` aborts.
- The core package imports `pydantic` and `PyYAML` (`nightwatch/config.py`), and the plate
  solver imports `astropy`, but `services/requirements.txt` lists none of them. Only
  `pyproject.toml` extras do. CI installs `services/requirements.txt`, so the imports it needs
  are absent — and the failure is hidden by §3.1.

**Impact:** Fresh installs and CI cannot import the package; "Quickstart" in the README does not
work as written.
**Recommendation:** Make one source of truth (prefer `pyproject.toml` extras), fix the INDI pin,
and ensure CI installs an environment that can actually import every package under test.

### 3.3 Undefined names in voice tools → guaranteed `NameError`s
`voice/tools/telescope_tools.py::create_default_handlers(...)` declares parameters
`mount_client`, `roof_controller`, `indi_client`, `alpaca_*`, etc., but numerous inner handler
bodies reference names that **do not exist in scope**:
`mount_controller`, `camera_client`, `guider_client`, `phd2_client`, `enclosure_service`,
`power_service`, `alpaca_client`. Example — `what_am_i_looking_at()` calls
`mount_controller.get_ra()` while the parameter is `mount_client`.

These are a large share of the 191 `F821` flags. Each affected voice command raises
`NameError` the moment it is invoked. Because the voice pipeline is the primary UX, this
directly blocks "continued use of the app."
**Recommendation:** Rename to the real parameters (or thread the missing services in), then add a
regression test that constructs all handlers and smoke-invokes each.

---

## 4. High-Priority Findings (🟠)

### 4.1 Failing unit tests (16) reveal real defects, not just stale tests
Representative root causes captured during this review:

| Test | Symptom | Likely root cause |
|------|---------|-------------------|
| `test_orchestrator.py::test_save_session_log` | `_save_session_log` called **2×**, expected 1× | Double-save during shutdown path (idempotency bug). |
| `test_onstepx_extended.py::test_pec_status_playing` | `ready` is `False` while playing | PEC status `ready` derivation incorrect. |
| `test_power.py::test_simulate_power_failure` | **hangs → timeout** | `await` that never completes in the simulated-failure path. |
| `test_focuser_service.py::test_move_to` (+others) | **hangs → timeout** | Async move/settle waits on something that never resolves under test. |
| `test_catalog.py::test_ra_hms_format` (+6) | `CatalogObject.__init__()` missing 5 required args | Model gained required fields; tests/callers not updated (API drift). |

The hanging tests are the most concerning: they imply code paths (power-failure handling, focuser
moves) that can block indefinitely, which is dangerous for an unattended observatory.

### 4.2 Three test files cannot even be collected (hardcoded absolute paths)
- `tests/unit/test_safety_monitor.py` → `sys.path.insert(0, "/workspaces/NIGHTWATCH/services/safety_monitor")` then `from monitor import ...`.
- `tests/unit/test_whisper_service.py` → loads `"/home/user/NIGHTWATCH/voice/stt/whisper_service.py"`.
- `tests/unit/test_piper_service.py` → loads `"/home/user/NIGHTWATCH/voice/tts/piper_service.py"`.

**Impact:** The **safety monitor** — the most safety-critical subsystem — has **zero** test
coverage executing in CI, and two voice services likewise. The tests exist but never run
anywhere except the original author's machine.
**Recommendation:** Replace machine-specific paths with package-relative imports
(`from services.safety_monitor.monitor import ...`) and fixtures.

### 4.3 Test-suite runtime (~4 min for unit tests) signals real sleeps
Several unit tests block on real time/IO rather than fake clocks, contributing to both the long
runtime and the hangs in §4.1. Unit tests should use injected clocks / `asyncio` time control.

---

## 5. Medium-Priority Findings (🟡)

- **2,675 ruff findings** with the configured ruleset; 1,818 auto-fixable and 72/97 files need
  formatting. The CI lint command also *ignores* `F821`/`F401`/`F841`, hiding the very
  undefined-name defects in §3.3. Recommend a one-time `ruff --fix` + `ruff format` sweep, then
  enforce.
- **Repository slug inconsistency:** badges/links use `THOClabs/NIGHTWATCH`; `pyproject.toml`
  URLs use `THOC-Labs/NIGHTWATCH`. One is wrong.
- **Roadmap/version incoherence:** `ROADMAP.md` marks **v0.5.0 "Complete (January 2025)"** while
  v0.2–v0.4 remain unchecked, README says "Released January 2024", `pyproject` is `0.1.0-dev`,
  and `RELEASE_v0.1.0.md` exists. The published narrative of what is done is contradictory.
- **Branch sprawl:** ~70 remote branches, many near-duplicate (`feat/neo-*`, `hourly-scan-*`).
  This makes it hard to know the true state of work. Recommend pruning merged/stale branches.
- **Secret-scan is regex-only** and non-blocking; consider `gitleaks`/`trufflehog` + dependency
  review that can actually fail.

---

## 6. Low-Priority / Polish (🔵)

- Only one ADR (`docs/decisions/001-llm-model-selection.md`); the architecture would benefit from
  ADRs for the safety state machine, cancellation model, and device-abstraction layer.
- `docs/` lacks a top-level index/table-of-contents mapping each doc to a subsystem owner.
- `CONTRIBUTING.md` says the project is "not yet at the stage of accepting large code
  contributions," which conflicts with the active multi-service codebase and roadmap.

---

## 7. What's Genuinely Good (keep doing)

- Clean service-oriented decomposition with explicit `CancelToken` propagation and a dedicated
  `safety_interlock` / `safety_monitor` / `watchdog` / `emergency_response` cluster.
- Strong simulator story (`services/simulators/`, `docker/`) enabling hardware-free testing.
- Thoughtful domain modeling (meteor tracking, ephemeris, catalogs, scheduling).
- Extensive prose documentation and the "Panel of Specialists" design narrative, which we reuse
  below as the basis for ownership squads.

---

## 8. Recommended Sequence (drives the issue backlog)

1. **Make CI gating** (unblocks verification of everything else). — §3.1
2. **Fix dependency manifests** so the package installs and imports. — §3.2
3. **Repair uncollectable tests** so the safety monitor is actually tested. — §4.2
4. **Fix undefined-name voice-tool bugs** + add a handler smoke test. — §3.3
5. **Fix the 16 failing unit tests** (esp. the two hangs). — §4.1
6. **Lint/format sweep** and enforce. — §5
7. **Reconcile version/roadmap/slug** docs. — §5
8. **Resume roadmap features** (imaging, sequences, safety/monitoring) with owners. — `ROADMAP.md`

Each item above is filed as a GitHub issue with an owning squad; see
`docs/governance/ISSUE_BACKLOG.md` for the mapping.

---

*This review is a snapshot; re-run the commands in §2 after the CI gate lands to track progress.*
