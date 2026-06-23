# NIGHTWATCH Ownership Model

This document turns the repository review into an operating model for continued
use of NIGHTWATCH. It defines the teams to create, what each team owns, how work
is assigned, and how GitHub issues should be used to keep current and future
assignments visible.

The GitHub teams referenced here match `.github/CODEOWNERS`. Repository admins
should create these teams or replace the slugs with actual maintainer accounts
before requiring CODEOWNERS review.

## Team Roster to Create

| Team | Mission | Primary Paths | Review Rules |
| --- | --- | --- | --- |
| `@THOClabs/nightwatch-maintainers` | Overall stewardship, triage, roadmap, release decisions | Whole repo fallback | Owns uncategorized work and final prioritization |
| `@THOClabs/nightwatch-platform-runtime` | Application lifecycle, orchestrator, config, logging, health, core package | `nightwatch/main.py`, `nightwatch/orchestrator.py`, `nightwatch/config.py`, `nightwatch/health.py` | Required for startup/shutdown, config, or service registry changes |
| `@THOClabs/nightwatch-safety-reliability` | Safety interlocks, emergency response, watchdogs, fail-safe behavior | `nightwatch/safety_interlock.py`, `nightwatch/emergency_response.py`, `nightwatch/watchdog.py`, `services/safety_monitor/` | Required for any telescope movement, enclosure, weather, power, or emergency behavior |
| `@THOClabs/nightwatch-voice-ai` | Voice pipeline, local LLM, STT/TTS, tool definitions, NLP | `voice/`, `nightwatch/voice_pipeline.py`, `nightwatch/llm_client.py`, `nightwatch/tool_executor.py`, `services/nlp/`, `services/voice/` | Safety co-review required when tools can move hardware or change power/enclosure state |
| `@THOClabs/nightwatch-hardware-integration` | Mount, weather station, enclosure, power, encoders, INDI, Alpaca | `services/mount_control/`, `services/weather/`, `services/enclosure/`, `services/power/`, `services/encoder/`, `services/indi/`, `services/alpaca/` | Safety co-review required for live-hardware control paths |
| `@THOClabs/nightwatch-imaging-astronomy` | Camera, guiding, focus, catalog, astrometry, ephemeris, scheduling, meteor tracking | `services/camera/`, `services/guiding/`, `services/focus/`, `services/catalog/`, `services/astrometry/`, `services/ephemeris/`, `services/scheduling/`, `services/meteor_tracking/` | Hardware co-review required when device drivers or capture hardware are touched |
| `@THOClabs/nightwatch-test-infrastructure` | Unit/integration/e2e/hardware tests, fixtures, simulators | `tests/`, `docker/`, `services/simulators/` | Required for CI simulator changes and hardware test policy changes |
| `@THOClabs/nightwatch-devops-release` | CI/CD, packaging, dependency management, Docker, systemd, release process | `.github/`, `docker/`, `deploy/`, `bin/`, dependency files, release docs | Required for blocking checks, release artifacts, install scripts, deployment units |
| `@THOClabs/nightwatch-firmware-mount` | OnStepX configuration and firmware-facing mount behavior | `firmware/`, firmware-related mount docs | Hardware and safety co-review for mount behavior assumptions |
| `@THOClabs/nightwatch-docs-product` | User docs, roadmap, POS methodology, contributor experience | `README.md`, `docs/`, `pos/`, `ROADMAP.md`, `NIGHTWATCH_Build_Package.md` | Domain owner co-review when docs describe safety-critical or hardware-specific behavior |

## Current Assignments from the Review

These assignments should be converted into GitHub issues using
`docs/ISSUE_BACKLOG.md` as the source of truth.

| Priority | Assignment | Primary Owner | Supporting Owner |
| --- | --- | --- | --- |
| P0 | Fix documented simulator command and missing CLI/config paths | Platform Runtime | Docs/Product |
| P0 | Resolve production healthcheck and systemd lifecycle drift | DevOps/Release | Platform Runtime, Safety/Reliability |
| P0 | Make CI truthfully fail on unit tests, lint, typecheck, and high-risk security findings | DevOps/Release | Test Infrastructure |
| P0 | Establish GitHub teams, labels, branch protection, and CODEOWNERS enforcement | Maintainers | DevOps/Release |
| P1 | Reconcile version strings and release workflow artifacts | DevOps/Release | Platform Runtime |
| P1 | Consolidate dependency sources and document `uv.lock` usage | DevOps/Release | Platform Runtime, Voice/AI |
| P1 | Add dependency automation and broaden vulnerability scanning | DevOps/Release | Safety/Reliability |
| P1 | Merge contradictory contributor guidance | Docs/Product | Maintainers |
| P1 | Register pytest markers and document hardware-test policy | Test Infrastructure | Hardware Integration |
| P2 | Split large orchestrator and telescope tool modules behind stable interfaces | Platform Runtime | Voice/AI, Safety/Reliability |
| P2 | Deduplicate simulator locations and standardize simulator lifecycle docs | Test Infrastructure | Hardware Integration |
| P2 | Update roadmap, release checklist, and project status language | Docs/Product | Maintainers |

## Future Assignment Rules

1. **Every non-trivial PR starts with an issue.** The issue should name a
   primary team, supporting teams, acceptance criteria, and validation steps.
2. **Safety labels override ordinary priority.** Any issue labeled `safety`
   requires Safety & Reliability triage before implementation begins.
3. **Hardware-affecting changes require simulator evidence first.** If hardware
   validation is also needed, the issue must include an explicit manual test
   plan and skip policy.
4. **Docs follow code ownership.** Documentation changes that describe a
   subsystem should request review from that subsystem owner.
5. **CI and release drift gets issue-tracked immediately.** Advisory checks are
   acceptable only when the issue documents why they are advisory and what must
   happen to make them blocking.

## Issue Labels to Create

Create these GitHub labels so backlog ownership can be filtered consistently.

| Label | Use |
| --- | --- |
| `area:platform-runtime` | Orchestrator, config, lifecycle, logging, health |
| `area:safety-reliability` | Interlocks, watchdog, emergency, weather safety |
| `area:voice-ai` | STT, TTS, LLM, tool execution, natural language commands |
| `area:hardware-integration` | Mount, enclosure, weather station, power, INDI, Alpaca |
| `area:imaging-astronomy` | Camera, guiding, focus, astrometry, catalog, ephemeris |
| `area:test-infra` | Tests, fixtures, simulators, CI test topology |
| `area:devops-release` | Packaging, CI/CD, Docker, systemd, dependencies, releases |
| `area:docs-product` | Docs, roadmap, user workflows, POS methodology |
| `safety` | Safety-critical or fail-safe-related behavior |
| `security` | Vulnerability or sensitive operational exposure |
| `maintenance` | Refactoring, cleanup, drift correction |
| `needs-triage` | New issue awaiting owner, scope, priority, and acceptance criteria |
| `blocked:hardware` | Requires hardware access or site-specific validation |
| `good-first-issue` | Safe, well-scoped contributor issue |

## Triage Rhythm

- Review new issues for duplicates, labels, owners, and acceptance criteria.
- Keep P0 safety, CI truthfulness, deployment, and release-blocking issues at
  the top of the board.
- Move issues out of `needs-triage` only after a primary owner is assigned.
- Close issues only after validation evidence is linked from the PR.

## Definition of Done

An issue is done when:

- The linked PR is merged.
- Required owners reviewed the change.
- Tests, simulator runs, or manual validation are documented.
- Relevant docs and configuration examples are updated.
- Any follow-up risks are captured as new GitHub issues.
