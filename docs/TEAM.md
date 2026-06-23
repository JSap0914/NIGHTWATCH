# NIGHTWATCH — Team & Ownership

This document defines the **operating team** for NIGHTWATCH and assigns clear
ownership for every part of the system, so the project can be maintained and
extended continuously rather than as a one-off build.

It turns the conceptual [Panel of Specialists](../pos/README.md) (a design-time
deliberation device) into a **standing maintenance team** with named owners,
review responsibilities, and concrete current/future assignments tracked as
GitHub issues.

> **How to read this:** each owner is a *role*. The GitHub handles in
> [`.github/CODEOWNERS`](../.github/CODEOWNERS) are placeholders
> (`@nightwatch-<role>-lead`) that should be replaced with the real GitHub
> usernames of the people filling each role. Until then, this document and
> CODEOWNERS are the authoritative, human-readable ownership map.

---

## Roles & domains

| Role (placeholder handle) | POS Specialist | Domain | Owns (paths) |
|---|---|---|---|
| **Firmware / Mount lead** (`@nightwatch-firmware-lead`) | Howard Dutton | OnStepX firmware, mount control, encoders | `firmware/`, `services/mount_control/`, `services/encoder/` |
| **Integration lead** (`@nightwatch-integration-lead`) | Bob Denny | ASCOM/INDI/Alpaca standards, orchestration, scheduling, catalog/ephemeris | `services/alpaca/`, `services/indi/`, `services/scheduling/`, `services/catalog/`, `services/ephemeris/`, `nightwatch/orchestrator.py`, `nightwatch/tool_executor.py` |
| **Imaging lead** (`@nightwatch-imaging-lead`) | Damian Peach | Camera pipeline, capture workflow, meteor/fireball capture | `services/camera/`, `services/meteor_tracking/` |
| **Guiding & astrometry lead** (`@nightwatch-guiding-lead`) | Craig Stark | PHD2 autoguiding, plate solving, autofocus | `services/guiding/`, `services/astrometry/`, `services/focus/` |
| **Safety lead** (`@nightwatch-safety-lead`) | Antonio García | Weather sensing, safety interlocks, enclosure, power, watchdog | `services/weather/`, `services/safety_monitor/`, `services/enclosure/`, `services/power/`, `nightwatch/safety_interlock.py`, `nightwatch/watchdog.py`, `nightwatch/emergency_response.py` |
| **Voice / AI lead** (`@nightwatch-voice-lead`) | Michael Clive | Voice pipeline, LLM inference, NLP, tool handlers | `nightwatch/voice_pipeline.py`, `nightwatch/llm_client.py`, `nightwatch/response_formatter.py`, `services/nlp/`, `services/ai_services.py`, `voice/tools/` |
| **STT lead** (`@nightwatch-stt-lead`) | Alec Radford | Whisper speech-to-text | `voice/stt/` |
| **TTS lead** (`@nightwatch-tts-lead`) | Michael Hansen | Piper text-to-speech | `voice/tts/` |
| **Ops / SRE lead** (`@nightwatch-ops-lead`) | SRO Team | Deploy, Docker, CI/CD, simulators, alerts, dependency manifests, test harness | `deploy/`, `docker/`, `.github/`, `services/simulators/`, `services/alerts/`, `pyproject.toml`, `services/requirements.txt`, `tests/conftest.py`, `tests/fixtures/`, `tests/mocks/` |
| **Maintainers** (`@THOClabs/maintainers`) | — | Docs, methodology, release, anything unmatched | `docs/`, `pos/`, `README.md`, `ROADMAP.md`, `CHANGELOG.md`, default owner |

Two additional POS specialists contribute as **advisory reviewers** rather than
day-to-day code owners, and should be requested on relevant hardware/optics PRs:

- **Yuri Petrunin** — Russian optics / thermal management (advise on `services/focus/` thermal behavior, optics docs).
- **C.W. Musser** — Harmonic-drive mechanics (advise on `services/mount_control/`, mount mechanical docs).
- **Richard Hedrick** — Precision mount structure / FEA (advise on mount stability, frame design docs).

---

## Responsibilities of an owner

Each owner is accountable for their area's:

1. **PR review** — review and approve changes touching their paths (CODEOWNERS auto-requests review once real handles are filled in).
2. **Backlog grooming** — keep their assigned GitHub issues triaged, labeled, and prioritized.
3. **Quality gates** — keep their area's tests green and lint/type-clean; no merging on red once CI is gating (see issue [#66] / [#45]).
4. **Safety sign-off** — any change that can move hardware, open the enclosure, or affect a weather/power decision additionally requires Safety-lead review.

---

## Current assignments (open backlog)

The issue tracker already contains a holistic-review backlog. Owners below are
the **single responsible party** for each item. (Several items are duplicated in
the tracker because the review was run multiple times; the lower issue number is
treated as canonical and the duplicate is noted.)

### Safety lead (Antonio García) — *highest priority; gates "continued use"*
- [#72] Power-failure simulation hangs (never-completing await) — *blocks safety test confidence*
- [#73] Focuser move/settle async tests can hang indefinitely
- [#83] / [#60] v0.4 — Advanced safety & multi-sensor redundancy voting + predictive weather (dup)
- Standing: own `safety_monitor`, watchdog, enclosure, power interlocks.

### Integration lead (Bob Denny)
- [#70] Session log saved twice during safe shutdown
- [#71] PEC status `ready` computed incorrectly when playing
- [#74] / [#50] CatalogObject API drift breaks 7 catalog tests (dup)
- [#82] / [#56] v0.3 — Observation sequence engine (dup)

### Voice / AI lead (Michael Clive)
- [#68] / [#44] Undefined names (`mount_controller`, `camera_client`, `guider_client`) in `voice/tools/telescope_tools.py` cause runtime `NameError` (dup) — *confirmed bug*
- [#85] v0.2 — Imaging voice commands
- [#63] v0.5 — Wake-word + multi-turn context refinements

### Imaging lead (Damian Peach)
- [#80] / [#54] v0.2 — Camera integration (ZWO ASI SDK), cooling, FITS/SER (dup)

### Guiding & astrometry lead (Craig Stark)
- [#81] / [#55] v0.2 — Plate solving (astrometry.net + ASTAP fallback) (dup)
- [#58] v0.3 — PHD2 calibration + guiding start/stop with imaging
- [#57] v0.3 — Automated HFD/V-curve autofocus + temperature refocus

### Ops / SRE lead (SRO Team)
- [#66] / [#45] Make CI actually gating — exit codes are currently swallowed (`|| true`), so CI can't fail (dup) — *high priority; false-green hides everything else*
- [#67] / [#48] Fix dependency manifests so the package installs & imports (`pyindi-client` pin unsatisfiable, `astropy`/`numpy` missing/unpinned) (dup)
- [#69] / [#47] Three unit-test files fail to collect due to hardcoded `/home/user/...` paths + bad import — *safety_monitor currently untested* (dup)
- [#75] / [#49] Unit suite is slow (~4 min) and not isolated due to real sleeps / network I/O (dup)
- [#76] Ruff sweep + enforce; stop ignoring `F821` in CI
- [#52] Adopt incremental mypy gating
- [#79] Prune ~70 stale remote branches
- [#53] Document/limit Wyoming STT & TTS servers binding `0.0.0.0`

### Maintainers (docs/release)
- [#77] / [#64] Reconcile version/roadmap/changelog inconsistencies (dup)
- [#78] / [#51] Repo slug inconsistency: `THOClabs` vs `THOC-Labs` (broken changelog links) (dup)
- [#84] / [#61] v0.4 — Alert system (push/email/SMS, escalation) (dup)
- [#62] v0.4 — Secure remote web dashboard
- [#59] v0.3 — Filter wheel support + LRGB/narrowband sequences

> Epics [#86] / [#65] track the overall holistic-review program (duplicated).
> Probe issues [#42], [#43], [#87] are noise from capability tests and should be
> closed by a maintainer with write access.

---

## Future assignments (roadmap → owners)

| Roadmap milestone | Lead owner | Supporting owners |
|---|---|---|
| v0.2 Imaging foundation (camera, plate solve, imaging voice) | Imaging lead | Guiding lead, Voice lead |
| v0.3 Automated sequences (sequence engine, autofocus, guiding, filter wheel) | Integration lead | Guiding lead, Imaging lead |
| v0.4 Advanced safety & monitoring (redundancy, alerts, web dashboard) | Safety lead | Ops lead, Maintainers |
| v0.5 AI enhancement (scheduling, image scoring, NL improvements) | Voice / AI lead | Integration lead |
| Continuous: CI/CD, deps, branch hygiene, security | Ops / SRE lead | all |

See [ROADMAP.md](../ROADMAP.md) for milestone detail and
[docs/reviews/CODEBASE_REVIEW_2026-06-23.md](reviews/CODEBASE_REVIEW_2026-06-23.md)
for the full health assessment that produced these assignments.

---

## Triage process

1. New bugs/features are filed via the issue templates in `.github/ISSUE_TEMPLATE/`.
2. The matching **area owner** (per CODEOWNERS) triages within their domain:
   label, prioritize, and either schedule or close.
3. Anything touching hardware/safety is co-reviewed by the **Safety lead**.
4. The **Ops lead** keeps CI green and the dependency/release pipeline healthy.
5. Owners link their PRs to the issue they close (`Closes #NN`).

<sub>Last updated: 2026-06-23.</sub>
