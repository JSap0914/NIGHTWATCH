# NIGHTWATCH — Holistic Codebase Review (2026-06-23)

A whole-repository review of NIGHTWATCH covering architecture, code health,
testing, CI/CD, dependencies, security, documentation, and repo hygiene. It ends
with a prioritized, owner-assigned action plan that maps every finding to a
GitHub issue and a team owner (see [docs/TEAM.md](../TEAM.md) and
[`.github/CODEOWNERS`](../../.github/CODEOWNERS)).

- **Repo:** `THOClabs/NIGHTWATCH`
- **Reviewed branch:** `main`
- **Scope:** 97 Python modules across `services/`, `voice/`, `nightwatch/`; 86 test files; docs, CI, deploy, firmware config.

---

## 1. Executive summary

NIGHTWATCH is an ambitious, well-structured autonomous-observatory platform. The
architecture (local-first, microservice-per-subsystem, safety-monitor veto,
voice front-end) is sound and the documentation surface is unusually rich. The
code is broad and mostly importable, and the unit suite is large (~2,460 tests).

The project is **not yet in a "continuously usable" state**, primarily because of
**process/quality-gate gaps rather than deep architectural problems**:

1. **CI cannot fail.** Test, lint, and type steps swallow their exit codes
   (`|| true`, `continue-on-error`, `|| echo …`), so the pipeline is green even
   when checks fail. This masks every other problem below.
2. **The package does not install cleanly.** `services/requirements.txt` pins
   `pyindi-client~=2.0.8`, which is not available on PyPI (only `0.2.x` and
   `2.1.x+` exist), and `astropy` (imported by tests) is absent while `numpy` is
   unpinned. A fresh `pip install` fails.
3. **Test collection is broken** for 3 modules due to hardcoded absolute paths
   (`/home/user/NIGHTWATCH/...`) and a bad import — which means the
   **safety monitor is effectively untested** in CI.
4. **A confirmed runtime bug** exists in the voice tool handlers
   (`NameError` on undefined `mount_controller` / `camera_client` /
   `guider_client`).

None of these are hard to fix, and once CI is made gating and the install path
is repaired, the remaining items become normal, ownable backlog. A standing team
and ownership map have been established to drive that work (see §8).

**Overall health: Yellow.** Strong foundation; blocked on quality gates and a
small number of correctness/portability bugs.

---

## 2. Architecture

```
Voice (STT → wake-word → LLM intent → tool calls → TTS)
        │
        ▼
Orchestrator (nightwatch/orchestrator.py)  ── command queue, cancellation tokens
        │
        ├── Safety interlock / watchdog / emergency_response  ← veto authority
        │
        └── Services (services/*)
             mount_control · encoder · camera · guiding · focus · astrometry
             weather · safety_monitor · enclosure · power · alerts
             catalog · ephemeris · scheduling · meteor_tracking · nlp
             alpaca · indi · simulators
```

**Strengths**
- Clear separation between the orchestration core (`nightwatch/`) and device/domain services (`services/`).
- Safety is a first-class, centralized concern (`safety_interlock.py`, `watchdog.py`, `emergency_response.py`) with recent hardening commits (cancel-before-close ordering, dual-redundant rain voting, hardware watchdog fail-safe).
- Typed boundaries: `nightwatch/types.py`, `tool_params.py` (Pydantic), `py.typed` marker, Protocol-based device interfaces.
- Device abstraction via ASCOM Alpaca and INDI plus simulators enables hardware-free development.

**Risks / watch-items**
- `nightwatch/orchestrator.py` and `voice/tools/telescope_tools.py` are very large (multiple thousands of lines). They are correctness-critical and should be the first candidates for decomposition and focused test coverage.
- Many service directories are single-file foundations; the gap between "foundation" and "working against real hardware" is uneven across subsystems.

---

## 3. Code health & correctness

| Finding | Severity | Evidence | Issue | Owner |
|---|---|---|---|---|
| Voice tools reference undefined `mount_controller` / `camera_client` / `guider_client` → `NameError` at runtime | **High** | `ruff F821` in `voice/tools/telescope_tools.py` (e.g. `what_am_i_looking_at`, lines ~2041–2137, ~3207+); confirmed by reading source | [#68]/[#44] | Voice/AI lead |
| Session log saved twice during safe shutdown | Medium | `test_save_session_log` fails: `_save_session_log` called 2× | [#70] | Integration lead |
| `CatalogObject` API drift breaks 7 catalog tests (`objects_by_type(min_magnitude=…)` removed; dataclass now needs 5 positional args; empty-string lookups return objects) | Medium | `pytest tests/unit/test_catalog.py` → 7 failed, 50 passed | [#74]/[#50] | Integration lead |
| PEC status reports `ready` incorrectly while playing | Medium | tracked finding | [#71] | Integration lead |
| ~191 `F821` undefined-name results (mostly missing `typing` imports like `Tuple` in annotations) | Medium | `ruff --select F821` | [#76] | Ops lead + area owners |
| `TODO(concurrent-commands)` in orchestrator (overwrite behavior undecided) | Low | `nightwatch/orchestrator.py:1790` | (track under [#82]) | Integration lead |

> Net unit result (excluding the 3 non-collecting files): the suite is mostly
> green per-file (e.g. `test_orchestrator.py` 107 passed / 1 failed), with the
> catalog file the main red.

---

## 4. Testing

| Finding | Severity | Evidence | Issue | Owner |
|---|---|---|---|---|
| 3 test files fail to **collect** (hardcoded `/home/user/NIGHTWATCH/...` paths + `from monitor import …`); safety monitor untested | **High** | `pytest --co` errors on `test_whisper_service.py`, `test_piper_service.py`, `test_safety_monitor.py` | [#69]/[#47] | Ops lead |
| Suite is slow (~4 min) and not isolated — real `sleep`s and network I/O cause long runs/hangs (`test_emergency_response.py` ~35 s alone; full run can abort) | Medium | timed per-file runs; power/focus async hangs | [#75]/[#49], [#72], [#73] | Ops lead + Safety lead |
| Full-suite run aborts/segfaults under resource pressure when run all-at-once | Medium | `pytest tests/unit` aborts; per-file runs succeed | [#75]/[#49] | Ops lead |

**Recommendation:** introduce a controllable clock / fake timers, mark network
tests and gate them behind a marker, and fix the portability bugs so collection
is clean. Then wire a real coverage gate (the CI already computes coverage but
only emits a warning).

---

## 5. CI/CD

| Finding | Severity | Evidence | Issue | Owner |
|---|---|---|---|---|
| **CI is non-gating** — unit/lint/type/integration steps end in `|| true`, `|| echo …`, or `continue-on-error: true`; coverage threshold only warns | **High** | `.github/workflows/ci.yml` (e.g. lines 55, 79, 190, 195–196, 237, 246) | [#66]/[#45] | Ops lead |
| Lint job ignores `E501,F401,F841` and never fails | Medium | `ci.yml` lint step | [#76] | Ops lead |
| Type-check job warns only | Medium | `ci.yml` type-check step | [#52] | Ops lead |

**Recommendation:** make at least `unit-tests` and `lint` blocking on `main`/PRs,
keep integration/e2e/simulator jobs as `continue-on-error` (they legitimately
depend on external images), and turn the coverage warning into a hard threshold
once collection is fixed.

---

## 6. Dependencies & packaging

| Finding | Severity | Evidence | Issue | Owner |
|---|---|---|---|---|
| `pyindi-client~=2.0.8` is unsatisfiable on PyPI (available: `0.2.x`, `2.1.x+`); blocks `pip install -r services/requirements.txt` | **High** | `pip install` error | [#67]/[#48] | Ops lead |
| `astropy` imported in tests but not declared; `numpy` unpinned | Medium | collection import error; requirements review | [#67]/[#48] | Ops lead |
| `pyproject.toml` + multiple `requirements*.txt` + `uv.lock` can drift | Low | repo layout | [#67]/[#48] | Ops lead |

---

## 7. Security & repo hygiene

| Finding | Severity | Evidence | Issue | Owner |
|---|---|---|---|---|
| Wyoming STT/TTS servers bind `0.0.0.0` — document/limit exposure | Medium | tracked finding | [#53] | Ops lead |
| ~63 stale remote branches (mostly NEO/meteor experiments) clutter the repo | Low | `git branch -r` (63) | [#79] | Ops lead |
| Repo slug inconsistency `THOClabs` vs `THOC-Labs` → broken CHANGELOG links | Low | `CHANGELOG.md:126–127` vs actual `THOClabs/NIGHTWATCH` | [#78]/[#51] | Maintainers |
| Version/date drift across README ("v0.1 in progress"), CHANGELOG (0.1.0 @ 2024-01-19), ROADMAP (v0.5 "Complete" Jan 2025), git history (Opus 4.8 reviews dated 2026) | Low | doc cross-read | [#77]/[#64] | Maintainers |

No hardcoded secrets were surfaced by the CI secret scan patterns; the security
job already runs Bandit + pip-audit (non-gating).

---

## 8. Team & ownership (the "hired team")

A standing maintenance team has been defined to keep the system continuously
usable. Full detail in [docs/TEAM.md](../TEAM.md); enforced via
[`.github/CODEOWNERS`](../../.github/CODEOWNERS).

| Owner role | Domain |
|---|---|
| Firmware / Mount lead | OnStepX, mount control, encoders |
| Integration lead | ASCOM/INDI/Alpaca, orchestration, scheduling, catalog/ephemeris |
| Imaging lead | Camera pipeline, meteor capture |
| Guiding & astrometry lead | PHD2, plate solving, autofocus |
| Safety lead | Weather, safety monitor, enclosure, power, watchdog |
| Voice / AI lead | Voice pipeline, LLM, NLP, tool handlers |
| STT lead | Whisper |
| TTS lead | Piper |
| Ops / SRE lead | CI/CD, deploy, docker, deps, simulators, alerts, test harness |
| Maintainers | Docs, methodology, release |

---

## 9. Prioritized action plan

**P0 — unblock "continued use" (do first):**
1. Make CI gating — [#66]/[#45] (Ops)
2. Fix dependency manifests so install/import works — [#67]/[#48] (Ops)
3. Fix non-portable tests so collection passes; restore safety-monitor coverage — [#69]/[#47] (Ops)
4. Fix `telescope_tools` `NameError` runtime bug — [#68]/[#44] (Voice)

**P1 — stabilize:**
5. Fix catalog API drift / tests — [#74]/[#50] (Integration)
6. Session-log double-save — [#70]; PEC status — [#71] (Integration)
7. De-flake & speed up tests (fake clocks, gate network, fix hangs) — [#75]/[#49], [#72], [#73] (Ops/Safety)
8. Ruff sweep incl. `F821`; incremental mypy — [#76], [#52] (Ops)

**P2 — hygiene & docs:**
9. Reconcile docs/version/slug — [#77]/[#64], [#78]/[#51] (Maintainers)
10. Prune stale branches — [#79]; document network binding — [#53] (Ops)

**Roadmap (owned, scheduled after stabilization):** v0.2 imaging [#80]/[#54],
[#81]/[#55], [#85]; v0.3 sequences/guiding/focus/filters [#82]/[#56], [#58],
[#57], [#59]; v0.4 safety/alerts/web [#83]/[#60], [#84]/[#61], [#62]; v0.5
voice [#63].

---

## 10. Notes on the issue tracker

The holistic-review backlog was generated more than once, so several issues are
**duplicated** (e.g. [#44]≈[#68], [#45]≈[#66], [#47]≈[#69], [#48]≈[#67],
[#50]≈[#74], [#51]≈[#78], [#54]≈[#80], [#55]≈[#81], [#60]≈[#83], [#61]≈[#84],
[#64]≈[#77], and epics [#65]≈[#86]). Probe issues [#42], [#43], [#87] are noise.
A maintainer with write access should close the duplicates and probes, keeping
the lower issue number as canonical. This review treats the lower number as
canonical throughout.

<sub>Reviewed 2026-06-23.</sub>
