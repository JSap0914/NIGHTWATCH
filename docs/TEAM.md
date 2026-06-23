# NIGHTWATCH Team & Ownership

This document defines the engineering "team" that owns NIGHTWATCH, maps every
area of the codebase to an accountable owner, and records how work is assigned
today and how it will be assigned in the future. It is the human-readable
companion to [`.github/CODEOWNERS`](../.github/CODEOWNERS) (which drives
automated review routing) and to the issue backlog in
[`ISSUE_BACKLOG.md`](ISSUE_BACKLOG.md).

NIGHTWATCH is designed through the **Panel of Specialists (POS)** framework (see
[`pos/README.md`](../pos/README.md)). The 12 specialist personas double as the
domain leads for the codebase: each lead owns a functional area, reviews changes
to it via CODEOWNERS, and is the default assignee for issues in that area.

> **How to read this:** "Owner" is accountable for the area's health and is the
> CODEOWNERS reviewer. "GitHub team" is the org team slug that must exist under
> [`@THOClabs`](https://github.com/THOClabs) and be populated with the humans
> doing the work. "Area labels" are the GitHub labels used to route issues.

---

## Roster — domain leads

| Lead (POS persona) | Domain | GitHub team | Owns (paths) | Issue area label |
|--------------------|--------|-------------|--------------|------------------|
| **Howard Dutton** | Mount control, encoders, OnStepX firmware | `@THOClabs/mount-firmware-team` | `services/mount_control/`, `services/encoder/`, `firmware/` | `area:mount`, `area:firmware` |
| **Damian Peach** | Imaging & astrophotography workflow; science target planning | `@THOClabs/imaging-team`, `@THOClabs/science-scheduling-team` | `services/camera/`, `services/astrometry/`, `services/scheduling/`, `services/catalog/`, `services/ephemeris/`, `services/meteor_tracking/` | `area:camera`, `area:astrometry`, `area:scheduling`, `area:catalog-ephemeris`, `area:meteor` |
| **Yuri Petrunin** | Russian optics, thermal management (advisor) | `@THOClabs/imaging-team` | `services/focus/` (thermal comp.), optics docs | `area:focus` |
| **Craig Stark** | Autoguiding (PHD2) & autofocus | `@THOClabs/guiding-focus-team` | `services/guiding/`, `services/focus/` | `area:guiding`, `area:focus` |
| **Antonio García** | Weather sensing, safety interlocks, enclosure, power | `@THOClabs/safety-team` | `services/weather/`, `services/safety_monitor/`, `services/enclosure/`, `services/power/`, `services/alerts/`, `nightwatch/safety_interlock.py`, `nightwatch/emergency_response.py`, `nightwatch/watchdog.py` | `area:weather-safety`, `area:enclosure`, `area:power-alerts` |
| **Michael Clive** | Edge AI, LLM orchestration, voice pipeline, NLP | `@THOClabs/ai-orchestration-team` | `nightwatch/orchestrator.py`, `nightwatch/tool_executor.py`, `nightwatch/tool_params.py`, `nightwatch/voice_pipeline.py`, `nightwatch/llm_client.py`, `nightwatch/cancellation.py`, `voice/tools/`, `services/nlp/`, `services/ai_services.py` | `area:llm-orchestration`, `area:nlp-ai` |
| **Alec Radford** | Speech-to-text (Whisper) | `@THOClabs/voice-team` | `voice/stt/`, `voice/wyoming/` (STT) | `area:voice` |
| **Michael Hansen** | Text-to-speech (Piper) | `@THOClabs/voice-team` | `voice/tts/`, `voice/wyoming/` (TTS) | `area:voice` |
| **C.W. (Walton) Musser** | Harmonic-drive mechanics (advisor) | `@THOClabs/mount-firmware-team` | `firmware/` & mount mechanics docs | `area:mount` |
| **Richard Hedrick** | Precision mounts, frame/FEA (advisor) | `@THOClabs/mount-firmware-team` | mount/pier docs | `area:mount` |
| **Bob Denny** | Integration & open standards (ASCOM/Alpaca/INDI) | `@THOClabs/integration-devops-team` | `services/indi/`, `services/alpaca/` | `area:indi-alpaca` |
| **Sierra Remote Observatories (SRO) Team** | Remote ops, power/network resilience, DevOps | `@THOClabs/integration-devops-team` | `deploy/`, `docker/`, `.github/`, `services/simulators/`, `bin/`, build tooling | `area:devops` |
| **Panel Chair** | Product, architecture, docs | `@THOClabs/docs-product-team` | `docs/`, `pos/`, top-level docs | `area:docs-product` |

> The `@THOClabs/maintainers` team is the catch-all owner for anything not
> matched by a more specific rule, and is the final escalation point.

---

## Ownership map (by area)

| Area | Primary paths | Lead | GitHub team |
|------|---------------|------|-------------|
| Mount control & encoders | `services/mount_control/`, `services/encoder/` | Howard Dutton | `mount-firmware-team` |
| Firmware (OnStepX/Teensy) | `firmware/` | Howard Dutton | `mount-firmware-team` |
| Camera / imaging | `services/camera/` | Damian Peach | `imaging-team` |
| Plate solving / astrometry | `services/astrometry/` | Damian Peach | `imaging-team` |
| Autoguiding | `services/guiding/` | Craig Stark | `guiding-focus-team` |
| Focus | `services/focus/` | Craig Stark | `guiding-focus-team` |
| Weather & safety | `services/weather/`, `services/safety_monitor/` | Antonio García | `safety-team` |
| Enclosure / roof | `services/enclosure/` | Antonio García | `safety-team` |
| Power & alerts | `services/power/`, `services/alerts/` | Antonio García | `safety-team` |
| Emergency / interlock / watchdog | `nightwatch/{safety_interlock,emergency_response,watchdog}.py` | Antonio García | `safety-team` |
| Scheduling | `services/scheduling/` | Damian Peach | `science-scheduling-team` |
| Catalog & ephemeris | `services/catalog/`, `services/ephemeris/` | Damian Peach | `science-scheduling-team` |
| Meteor tracking | `services/meteor_tracking/` | Damian Peach | `science-scheduling-team` |
| Voice STT/TTS | `voice/stt/`, `voice/tts/`, `voice/wyoming/` | Radford / Hansen | `voice-team` |
| LLM orchestration | `nightwatch/orchestrator.py`, `tool_executor.py`, `tool_params.py`, `voice_pipeline.py`, `llm_client.py`, `cancellation.py`, `voice/tools/` | Michael Clive | `ai-orchestration-team` |
| NLP / v0.5 AI | `services/nlp/`, `services/ai_services.py` | Michael Clive | `ai-orchestration-team` |
| INDI / Alpaca | `services/indi/`, `services/alpaca/` | Bob Denny | `integration-devops-team` |
| DevOps / CI / containers | `deploy/`, `docker/`, `.github/`, `services/simulators/`, `bin/` | SRO Team | `integration-devops-team` |
| Docs / product / POS | `docs/`, `pos/`, top-level docs | Panel Chair | `docs-product-team` |

---

## How work is assigned

### Current assignments
The active, leverage-ranked workstream is captured in the issue backlog
([`ISSUE_BACKLOG.md`](ISSUE_BACKLOG.md)) and seeded as GitHub issues via
[`bin/seed_github_issues.py`](../bin/seed_github_issues.py). Each issue carries:

- a **`type:*`** label (bug / feature / task / safety / tech-debt / test / ci-cd / docs / hardware),
- an **`area:*`** label that routes it to the owning team above, and
- a **`priority:*`** label and a milestone.

The two immediate, owner-assigned workstreams are:

1. **Hygiene & stabilization** (milestone `M1`) — owned by `ai-orchestration-team`
   and `integration-devops-team`: retire stale model defaults, fix
   non-collecting tests, harden CI, and rewrite the stale roadmap.
2. **Safety gate** (milestone `M2`) — owned by `safety-team` and
   `ai-orchestration-team`: system-wide cancellation + per-resource locks. This
   gates all autonomous-actuation work and must land before the night executor.

### Future assignments
The forward roadmap (night executor, typed acquisition verbs, remote
observe/abort surface, deterministic fireball responder, Alpaca server) is
tracked under milestones `M3`–`M5` and assigned to the same owners by area. The
leverage ranking in [`pos/OPUS48_CAPABILITY_REVIEW.md`](../pos/OPUS48_CAPABILITY_REVIEW.md)
is the authoritative ordering; `ROADMAP.md` is being brought back in sync (see
the docs issue in the backlog).

### Assignment rules
- **Every issue gets an `area:*` label**, which determines the owning team.
- **Safety-critical changes** (`type:safety`, anything under the safety paths
  above) require explicit human review from `safety-team` and must not be
  bundled into large multi-area PRs — per the immovable guardrails.
- **Cross-area work** (e.g. the night executor) is co-owned; the issue names a
  driving team and lists collaborating teams in its body.
- New contributors should start with issues labeled `good first issue` and
  coordinate with the area lead listed above.

---

## Escalation & decision-making
- **Day-to-day technical decisions** are made by the area lead.
- **Cross-area or architectural decisions** go to the Panel Chair and are
  recorded as ADRs under [`docs/decisions/`](decisions/).
- **Safety/guardrail questions** are decided by `safety-team` and are not
  overridable by autonomy/feature pressure — see the "immovable guardrails" in
  [`pos/OPUS48_CAPABILITY_REVIEW.md`](../pos/OPUS48_CAPABILITY_REVIEW.md).
