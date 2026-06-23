# NIGHTWATCH Team Ownership Model

NIGHTWATCH controls physical observatory equipment, so ownership must be explicit.
This document defines the complete operating team to staff, the GitHub teams to
create, and the default decision owner for current and future assignments.

## Staffing model

| Role | GitHub team | Primary responsibility | Required review areas |
| --- | --- | --- | --- |
| Repository Maintainers | `@THOClabs/nightwatch-maintainers` | Default repository stewardship, fallback review, team membership, branch protection | Catch-all ownership, admin-only repository settings |
| Observatory Program Lead | `@THOClabs/nightwatch-product` | Roadmap, prioritization, release scope, acceptance criteria | Roadmap changes, user-facing workflow changes |
| Safety and Controls Lead | `@THOClabs/nightwatch-safety` | Safety interlocks, weather vetoes, emergency response, enclosure behavior | Any motion, enclosure, safety threshold, or fail-safe change |
| Core Platform Lead | `@THOClabs/nightwatch-core` | Orchestrator, configuration, CLI, command execution, health checks | Runtime startup, service lifecycle, tool execution |
| Hardware Integration Lead | `@THOClabs/nightwatch-hardware` | Mount, encoders, power, firmware, real hardware commissioning | OnStepX/LX200/INDI/Alpaca, encoder, power, firmware files |
| Imaging Systems Lead | `@THOClabs/nightwatch-imaging` | Camera, focus, guiding, astrometry, capture quality | Camera/focus/guiding/plate-solving changes |
| Voice and AI Lead | `@THOClabs/nightwatch-voice-ai` | STT/TTS, Wyoming services, tool schemas, local LLM behavior | Voice pipeline, tool wording, wake word, model changes |
| Operations and Reliability Lead | `@THOClabs/nightwatch-ops` | Deployment, systemd, Docker, observability, backups, incident response | Deploy scripts, service units, runbooks, monitoring |
| Test and Validation Lead | `@THOClabs/nightwatch-qa` | Unit/integration/e2e strategy, simulator validation, hardware test plans | Test strategy, CI gates, coverage expectations |
| Security and Supply Chain Lead | `@THOClabs/nightwatch-security` | Dependency hygiene, secrets handling, branch protection, security scans | Dependency updates, auth/secrets/network exposure |
| Documentation Lead | `@THOClabs/nightwatch-docs` | Install docs, API docs, operator guides, contributor docs | Documentation and issue template changes |

Repository admins should create the GitHub teams above, add at least one human
owner to each, and then enable CODEOWNERS review requirements for protected
branches.

## Component ownership

| Area | Primary owner | Backup owner | Paths |
| --- | --- | --- | --- |
| Runtime core | Core Platform Lead | Safety and Controls Lead | `nightwatch/` |
| Safety-critical controls | Safety and Controls Lead | Operations and Reliability Lead | `nightwatch/safety_interlock.py`, `nightwatch/emergency_response.py`, `services/safety_monitor/`, `services/weather/`, `services/enclosure/`, `services/power/` |
| Mount and hardware protocols | Hardware Integration Lead | Safety and Controls Lead | `services/mount_control/`, `services/encoder/`, `services/indi/`, `services/alpaca/`, `firmware/` |
| Imaging pipeline | Imaging Systems Lead | Test and Validation Lead | `services/camera/`, `services/focus/`, `services/guiding/`, `services/astrometry/` |
| Scheduling and catalogs | Observatory Program Lead | Imaging Systems Lead | `services/scheduling/`, `services/catalog/`, `services/ephemeris/` |
| Voice and local AI | Voice and AI Lead | Core Platform Lead | `voice/`, `services/voice/`, `services/nlp/`, `services/ai_services.py` |
| Alerts and observability | Operations and Reliability Lead | Safety and Controls Lead | `services/alerts/`, `nightwatch/health.py`, `nightwatch/watchdog.py` |
| Deployment | Operations and Reliability Lead | Security and Supply Chain Lead | `deploy/`, `docker/`, `.github/workflows/` |
| Tests and fixtures | Test and Validation Lead | Component owner for code under test | `tests/` |
| Documentation | Documentation Lead | Component owner for documented area | `docs/`, `README.md`, `CONTRIBUTING.md` |

## Assignment rules

1. Every issue must have a component owner before implementation starts.
2. Every safety-critical issue must name both a primary owner and an independent
   reviewer from `@THOClabs/nightwatch-safety` or `@THOClabs/nightwatch-ops`.
3. Every PR should link at least one GitHub issue unless it is administrative
   cleanup.
4. The owning role accepts or rejects the issue when acceptance criteria are met.
5. Future assignments inherit ownership from the component table unless a
   maintainer explicitly reassigns them in the issue.

## Handoff checklist

Use this checklist when assigning work to a current or future maintainer:

- [ ] Issue has a clear problem statement and component owner.
- [ ] Labels include component, type, priority, and safety impact.
- [ ] Acceptance criteria are testable.
- [ ] Required simulator, integration, or hardware validation is named.
- [ ] Documentation updates are listed when operator behavior changes.
- [ ] Rollback or safe-stop behavior is described for deployed changes.
