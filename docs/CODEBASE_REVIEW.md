# NIGHTWATCH — Holistic Codebase Review

**Review date:** June 2026
**Scope:** Entire repository — services, voice pipeline, core orchestration,
firmware config, deployment, CI/CD, tests, and docs.
**Status of the system:** Simulator-validated, pre-hardware. No service has
driven real ASI / OnStepX / PHD2 hardware. The hardware program is the real
gate to "operational."

This review establishes a shared, honest baseline so the project can be
operated and extended with a clear owner for every area (see
[`TEAM.md`](TEAM.md)) and a tracked issue for every gap (see
[`ISSUE_BACKLOG.md`](ISSUE_BACKLOG.md)). It synthesizes a fresh full-tree pass
with the existing Panel-of-Specialists capability review in
[`pos/OPUS48_CAPABILITY_REVIEW.md`](../pos/OPUS48_CAPABILITY_REVIEW.md), which
remains the authoritative leverage ranking.

---

## 1. Executive summary

NIGHTWATCH is a substantial, well-structured Python observatory-control system:
~20 domain services, a voice→LLM→tools→TTS pipeline, a deterministic safety
stack, a scoring scheduler, and a large simulator + test suite (86 test files).
The individual primitives are largely built and green in simulation.

**The dominant gap is integration and stabilization, not raw capability.** Three
themes:

1. **No conductor.** Every acquisition primitive exists (slew, focus, solve,
   sync, guide, dither, capture), and the scheduler produces scored targets —
   but nothing chains them into an autonomous night. The scheduler output is
   consumed only for narration.
2. **The abort path is narrower than the system assumes.** `CancelToken`
   reaches only the camera and safety monitor today; the orchestrator serializes
   on a single global lock and *rejects* a second context rather than
   coordinating. A self-driving loop on top of partial cancellation is *more*
   dangerous than today's command-at-a-time operation.
3. **Stabilization debt obscures verification.** Stale defaults, non-collecting
   tests, soft-failing CI, a self-contradictory roadmap, and a tool surface that
   is advertised to the LLM but only partially wired together make it hard to
   trust "green."

None of these are blockers to *continued use* — they are a prioritized,
owner-assigned backlog. The immovable guardrails (no LLM/cloud in the
hard-safety loop; runtime stays local/deterministic; simulator-only until
hardware is approved) are intact and must stay intact.

---

## 2. Architecture at a glance

```
voice/stt (Whisper) ─▶ nightwatch/voice_pipeline ─▶ llm_client (local Llama)
                                  │                        │
                                  ▼                        ▼
                          response_formatter        tool_executor ──▶ orchestrator
                                  │                                        │
                              voice/tts (Piper)                            ▼
                                                        ┌──────────────────────────────────┐
                                                        │ services/: mount, camera, focus,  │
                                                        │ guiding, astrometry, weather,     │
                                                        │ enclosure, power, scheduling,     │
                                                        │ catalog, ephemeris, meteor, indi, │
                                                        │ alpaca, nlp, alerts               │
                                                        └──────────────────────────────────┘
                                                                          ▲
                  deterministic SAFETY stack (sole stop authority) ───────┘
        safety_monitor + safety_interlock + emergency_response + watchdog
```

- **Builder vs. runtime authority** is kept distinct and must stay so: the LLM
  *proposes*; the deterministic safety stack *disposes*.
- The orchestrator (`nightwatch/orchestrator.py`, ~3.4k LOC) is the service
  registry, event bus, and lifecycle manager. Its only run loop today is
  `_health_loop` (supervision), not a night executor.

---

## 3. Area-by-area health

| Area | Maturity | Notes |
|------|----------|-------|
| Mount control / encoders | Solid (sim) | LX200 + OnStepX extensions; strong unit coverage. Untested on hardware. |
| Camera / imaging | Solid (sim) | ASI wrapper + frame analyzer; exposure/cooling/FITS present. |
| Astrometry | Solid (sim) | solve-field + ASTAP backends; solve→sync wired. Hardcoded solver paths. |
| Autoguiding | Solid (sim) | PHD2 JSON-RPC: calibrate/guide/dither/settle. Not `CancelToken`-aware. |
| Focus | Solid (sim) | V-curve/HFD autofocus, temp comp. Uses its own cancel flag, not the shared token. |
| Weather / safety | Strong | Large, deterministic; dual rain-sensor voting; hysteresis/holdoff. Sole stop authority. **Do not bundle changes.** |
| Enclosure / power / alerts | Built (sim) | Roof GPIO control, UPS/PDU, alert lifecycle. Not yet token-aware. |
| Scheduling | Built | Scored, time-sliced `ScheduleResult` — but consumed only by narration. |
| Catalog / ephemeris / meteor | Built | Fuzzy lookup, Skyfield, fireball clients. Meteor alert has no actuation path (by design, for now). |
| Voice STT/TTS/Wyoming | Built | Whisper + Piper + Wyoming servers. Some tests hardcode absolute paths. |
| LLM orchestration / tools | **Partial wiring** | ~77 tool schemas vs ~18 executor handlers; default `_get_tools()` imports a non-existent module; `stop_mount`/`stop_telescope` name split. Highest-churn risk area. |
| NLP / v0.5 AI | Built | Conversation context, clarification, suggestions, narration. |
| INDI / Alpaca | Built | INDI client hard-raises if PyIndi missing (should soft-degrade). |
| DevOps / CI | **Needs hardening** | CI masks failures (`\|\| echo`, `\|\| true`); coverage threshold only warns; systemd unit references a `--shutdown` CLI / `sd_notify` that don't exist. |
| Docs / product | Mixed | Rich docs + POS method; but `ROADMAP.md` is stale and self-contradictory. |
| Tests | Broad but leaky | 86 files; a few won't collect (hardcoded paths); hardware tests lack the `hardware` marker. |

---

## 4. Key findings (grouped)

### 4.1 Safety & autonomy (highest stakes)
- **System-wide abort is incomplete.** `CancelToken` (`nightwatch/cancellation.py`)
  is consumed only by `services/camera/asi_camera.py` and
  `services/safety_monitor/monitor.py`. Mount, enclosure, guiding, focus, and
  weather do not observe it. Mid-operation safety events (e.g. rain mid-exposure)
  can close the roof before the capture aborts.
- **Concurrency is reject-not-coordinate.** The orchestrator serializes on one
  `asyncio.Lock`; `set_active_context` rejects a second context
  (`orchestrator.py` ~`:1790`–`:1809`, `TODO(concurrent-commands)`). A night
  loop plus a voice barge-in will contend for the mount.
- **Conclusion:** the abort path + per-resource locks must land *before or with*
  any autonomous executor — they are one safety-coupled release.

### 4.2 LLM tool wiring (highest churn / user-facing)
- `nightwatch/voice_pipeline.py` `_get_tools()` imports
  `nightwatch.telescope_tools.get_tool_definitions`, a module that does not
  exist — so the default text path can run the LLM with no tool schemas.
- ~77 `Tool(...)` schemas in `voice/tools/telescope_tools.py` vs ~18 handlers in
  `nightwatch/tool_executor.py`; most voice verbs resolve to "Unknown tool."
- Emergency-stop naming is split: executor registers `stop_mount`; schemas and
  quick-match use `stop_telescope`.
- `create_default_handlers()` references service locals it never receives
  (would `NameError` outside tests); contains a duplicate `stop_guiding` block
  and a `'guider_client' in dir()` closure check that is incorrect.
- Only the high-blast-radius acquisition verbs are typed in
  `nightwatch/tool_params.py`; `start_capture`, `auto_focus`, `start_guiding`,
  `dither`, `solve` have no param models.

### 4.3 Stabilization / hygiene
- **Retired model default:** `nightwatch/llm_client.py:452` and `:726` default to
  `claude-3-haiku-20240307`. Cloud is builder-convenience only and must never sit
  in the runtime/safety path; local-first should be the default.
- **Non-collecting / non-portable tests:** hardcoded paths in
  `tests/unit/test_whisper_service.py:63`, `tests/unit/test_piper_service.py:66`,
  and `tests/unit/test_safety_monitor.py:16` (a `/workspaces/...` Codespaces path).
- **Model-name drift:** `llama3.2` vs `llama-3.2-3b-instruct` vs `llama-3.2-3b`
  across `constants.py`, `config.py`, `llm_client.py`.
- **Version drift:** `nightwatch/__init__.py` says `0.1.0`; `pyproject.toml` says
  `0.1.0-dev`.
- **Stale roadmap:** `ROADMAP.md` dates v0.1.0 to "January 2024" and targets v0.2
  at "Q2 2024" (in the past); it disagrees with git history and the POS review.

### 4.4 CI/CD & ops
- `.github/workflows/ci.yml` masks unit-test failures (`pytest ... || echo`),
  treats the 80% coverage gate as a warning (while `pyproject.toml` sets
  `fail_under = 60`), and runs ruff/mypy with `|| true`.
- `deploy/systemd/nightwatch.service` uses `Type=notify` and an
  `ExecStop=... --shutdown`, but `nightwatch/main.py` implements neither
  `sd_notify` nor a `--shutdown` CLI — systemd start/stop can hang or kill
  uncleanly.
- Hardware tests carry no `@pytest.mark.hardware`, so `pytest -m hardware`
  (documented) selects nothing.

### 4.5 Smaller / opportunistic
- `services/indi/indi_client.py` constructor raises if PyIndi is missing instead
  of soft-degrading.
- `get_observation_log` is a placeholder ("No observations recorded yet"); no
  session DB is wired.
- Voice quick-match maps `"stop"`→`stop_telescope` and `capture_image` to a tool
  name that doesn't exist (`start_capture`).
- Hardcoded solver paths in `services/astrometry/plate_solver.py` should be
  config-driven.

---

## 5. Strengths worth preserving
- **Deterministic safety stack is real and substantial** and is correctly kept
  as the sole stop authority. The dual rain-sensor voting and watchdog failsafe
  are good, defensible design.
- **Simulators are first-class**, enabling end-to-end testing without hardware.
- **Clear domain decomposition** makes ownership assignment clean (see
  `TEAM.md`).
- **The POS capability review is unusually candid** about status and guardrails;
  it should remain the leverage-ranked source of truth until `ROADMAP.md` is
  rebased onto it.

---

## 6. Prioritized program (aligned to the POS leverage ranking)

| Milestone | Theme | Why now |
|-----------|-------|---------|
| **M1 — Hygiene & stabilization** | Retire stale model default, fix non-collecting tests, harden CI, unify model names/version, rewrite `ROADMAP.md`, fix tool-wiring import bug. | A clean, trustworthy "green" baseline before the big build. |
| **M2 — Safety gate** | System-wide `CancelToken` propagation + per-resource locks. | Precondition for *any* autonomous actuation. |
| **M3 — Night executor + typed verbs** | `run_target()` / `run_night(ScheduleResult)` as a new module; type acquisition verbs. | The headline autonomy unlock; ships with M2. |
| **M4 — Remote observe/abort surface** | Read-only status + hard ABORT/PARK/CLOSE. | Required to run unattended autonomy at a remote site. |
| **M5 — Advanced / future** | Process re-baseline, deterministic fireball responder, Alpaca server, advanced safety/all-sky. | After autonomy + safety + remote are solid. |

Each item above is decomposed into individually-owned GitHub issues in
[`ISSUE_BACKLOG.md`](ISSUE_BACKLOG.md), creatable with
[`bin/seed_github_issues.py`](../bin/seed_github_issues.py).

---

## 7. Guardrails (do not violate)
1. **No LLM — and no cloud model — in the hard-safety loop, ever.**
2. **Runtime stays no-cloud / local-AI / deterministic-safety.**
3. **Simulator-only** until real hardware is explicitly approved in-session.
4. **Do not ship an autonomous executor before system-wide cancel + per-resource
   locks land** (one release, not two).
5. **Do not bundle safety/firmware changes** into large multi-area PRs; they get
   per-change human review.
