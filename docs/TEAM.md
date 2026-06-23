# NIGHTWATCH — Team, Ownership & Assignments

This document "hires" a complete maintenance and development team for NIGHTWATCH
and assigns clear ownership for every subsystem so the observatory can be
operated and evolved over the long term. It maps the project's
**Panel of Specialists (POS)** roles onto concrete engineering responsibilities,
defines escalation paths, and tracks current and future assignments.

> Ownership in this document is **role-based**. The named specialists are the
> POS personas that define the domain; the accountable GitHub owner for review
> enforcement is `@THOClabs` (see [`.github/CODEOWNERS`](../.github/CODEOWNERS)).
> When real contributors join, add their GitHub handles to the relevant role.

---

## 1. Team Structure

| Role | Domain Lead (POS persona) | Owns (code areas) | Primary responsibilities |
|------|---------------------------|-------------------|--------------------------|
| **Embedded / Firmware Lead** | Howard Dutton | `services/mount_control`, `services/encoder`, `firmware/` | OnStepX firmware, mount protocol (LX200/OnStepX), encoder bridge, slew/track safety limits |
| **Imaging Lead** | Damian Peach | `services/camera`, `services/meteor_tracking` | ZWO ASI capture, cooling, FITS/SER output, frame analysis, planetary/DSO workflows |
| **Optics SME** | Yuri Petrunin | `docs/INTES_MICRO_HISTORY.md`, optics docs | MN76 thermal management, collimation guidance, optical acceptance criteria |
| **AI Voice Lead** | Michael Clive | `voice/`, `services/nlp`, `services/ai_services.py` | DGX Spark voice pipeline, LLM tool-calling, orchestration, latency budget |
| **Speech Recognition Lead** | Alec Radford | `voice/stt` | Whisper STT accuracy, wake-word, audio capture |
| **Voice Synthesis Lead** | Michael Hansen | `voice/tts` | Piper TTS, Wyoming protocol, low-latency synthesis |
| **Mechanics SME** | C.W. Musser | mount mechanical docs | Harmonic-drive tuning, backlash, lubrication, load limits |
| **Safety / Weather Lead** | Antonio García | `services/safety_monitor`, `services/weather` | Environmental interlocks, sensor voting, weather APIs, fail-safe logic |
| **Precision / Structures SME** | Richard Hedrick | frame & FEA docs | Mount stiffness, pier/frame design, pointing model |
| **Autoguiding / Focus Lead** | Craig Stark | `services/guiding`, `services/focus` | PHD2 integration, calibration, HFD/V-curve autofocus, dithering |
| **Integration Lead** | Bob Denny | `services/alpaca`, `services/indi`, `services/astrometry`, `services/scheduling`, `services/catalog`, `services/ephemeris`, `nightwatch/`, `tests/` | ASCOM/Alpaca/INDI conformance, plate solving, sequencing, catalogs, ephemeris, test architecture |
| **Remote Ops Lead** | SRO Team | `services/power`, `services/enclosure`, `services/alerts`, `deploy/`, `docker/` | Roof control, UPS/power, alerting, deployment, network resilience |
| **Release Engineering** | Maintainers | `.github/`, `pyproject.toml`, CI/CD | CI gates, releases, dependency hygiene, security scanning |

### Cross-cutting guilds

- **Quality guild** (Integration Lead + every domain lead): owns the test suite,
  CI gates, coverage, and flaky-test triage.
- **Safety review board** (Safety/Weather Lead + Embedded Lead + Remote Ops Lead):
  must approve any change touching `safety_monitor`, `enclosure`, mount limits,
  or watchdog/fail-safe behavior. Safety changes require **two** approvals.

---

## 2. Ownership Map (quick reference)

| Subsystem | Path | Owner role |
|-----------|------|------------|
| Mount control | `services/mount_control` | Embedded / Firmware |
| Encoders | `services/encoder` | Embedded / Firmware |
| Camera / imaging | `services/camera` | Imaging |
| Meteor tracking | `services/meteor_tracking` | Imaging |
| Guiding | `services/guiding` | Autoguiding / Focus |
| Focus | `services/focus` | Autoguiding / Focus |
| Astrometry / plate solving | `services/astrometry` | Integration |
| Scheduling / sequences | `services/scheduling` | Integration |
| Catalog | `services/catalog` | Integration |
| Ephemeris | `services/ephemeris` | Integration |
| ASCOM Alpaca | `services/alpaca` | Integration |
| INDI | `services/indi` | Integration |
| Safety monitor | `services/safety_monitor` | Safety / Weather |
| Weather | `services/weather` | Safety / Weather |
| Power / UPS | `services/power` | Remote Ops |
| Enclosure / roof | `services/enclosure` | Remote Ops |
| Alerts | `services/alerts` | Remote Ops |
| Voice pipeline | `voice/` | AI Voice |
| STT | `voice/stt` | Speech Recognition |
| TTS | `voice/tts` | Voice Synthesis |
| NLP / AI services | `services/nlp`, `services/ai_services.py` | AI Voice |
| Core package | `nightwatch/` | Integration |
| Tests & CI | `tests/`, `.github/` | Release Eng / Quality guild |
| Deploy & Docker | `deploy/`, `docker/` | Remote Ops |

---

## 3. How we work

### Issue triage
- Every bug and feature is tracked as a **GitHub issue**, labeled, and tagged
  with an **owner role** in the body (`Owner:` line).
- New issues are triaged within the relevant guild and linked to the tracking
  epic (see §4).
- Labels in use: `bug`, `enhancement`, `documentation`, `help wanted`,
  `good first issue`, `question`. Area/owner/severity are recorded in the issue
  body until dedicated labels can be created by an org admin.

### Branching & review
- Branch from `main`; one logical change per PR.
- CODEOWNERS routes review to the responsible role. Safety-critical paths
  require the safety review board (two approvals).
- CI must be **green and meaningful** before merge (see the CI hardening issue).

### Definition of Done
- Code + tests; `ruff check` clean for touched files; `mypy` clean for
  `nightwatch/`; no new undefined-name (F821) findings; docs updated; issue
  linked in the PR.

---

## 4. Current & Future Assignments

These are the standing assignments per role. Each links to a tracked GitHub
issue (created during the June 2026 holistic review — see
[`docs/REVIEW_2026-06.md`](REVIEW_2026-06.md) and tracking epic **#65**).

| Owner role | Issues |
|---|---|
| AI Voice (Michael Clive) | #44, #63 |
| Release Engineering | #45, #48, #51, #52, #64 |
| Quality guild (Integration) | #46, #47, #49 |
| Integration (Bob Denny) | #50, #55, #56 |
| Imaging (Damian Peach) | #54, #59 |
| Autoguiding/Focus (Craig Stark) | #57, #58 |
| Safety/Weather (Antonio García) | #60 |
| Remote Ops (SRO Team) | #53, #61, #62 |

### Now (stabilization — must fix to "enable continued use")
- **AI Voice Lead** — Fix undefined service handles in
  `voice/tools/telescope_tools.py` (camera/focus/guiding/astrometry/enclosure/
  power/alert handlers raise `NameError` at runtime).
- **Release Engineering** — Make CI actually fail on test/lint/type errors
  (remove blanket `|| true` / `continue-on-error` / `2>/dev/null`).
- **Quality guild** — Fix test isolation (≈58 tests pass alone but fail in the
  full suite due to global monkeypatch leakage); replace network-bound unit
  tests that hang.
- **Quality guild** — Repair non-portable tests with hardcoded absolute paths
  and a broken `from monitor import`.
- **Integration Lead** — Reconcile stale `CatalogObject` tests / dataclass
  defaults.
- **Release Engineering** — Dependency hygiene: add `astropy` to
  `services/requirements.txt`, pin `numpy`, fix `THOC-Labs` vs `THOClabs`
  URL drift.

### Next (v0.2 — Imaging foundation)
- **Imaging Lead** — Complete ZWO ASI SDK integration, cooling, FITS/SER.
- **Integration Lead** — Plate-solving backends (astrometry.net / ASTAP) with
  auto mount-sync.

### Later (v0.3–v0.5)
- **Integration Lead** — Sequence engine, meridian flip, dithering.
- **Autoguiding / Focus Lead** — Automated HFD/V-curve autofocus + temp refocus;
  PHD2 calibration/start-stop.
- **Imaging Lead** — Filter-wheel support and LRGB/narrowband sequences.
- **Safety / Weather Lead** — Multi-sensor redundancy voting + predictive
  weather alerts.
- **Remote Ops Lead** — Alert delivery (push/email/SMS) + secure web dashboard.
- **AI Voice Lead** — Wake-word + multi-turn context refinements.

---

## 5. Escalation & On-call

1. **Operational incident** (roof stuck, mount runaway, weather not vetoing):
   page the **Safety / Weather Lead** and **Remote Ops Lead** immediately;
   trigger `EMERGENCY_CLOSE`.
2. **Software regression**: assign to the owning role; if it blocks observing,
   label `help wanted` and escalate to the Integration Lead.
3. **Security**: Release Engineering owns triage of `bandit` / `pip-audit`
   findings.

*"Twelve minds, one observatory" — now with clear owners for every line of code.*
