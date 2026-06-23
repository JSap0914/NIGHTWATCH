# NIGHTWATCH — Team, Ownership & Triage

This document "hires the team" for NIGHTWATCH: it defines the squads that own each part of the
system, who is accountable for what, how work is assigned, and how issues are triaged so that
features and bugs are actively attended to.

It is the human-readable companion to [`.github/CODEOWNERS`](../../.github/CODEOWNERS).

> **Note on personas.** NIGHTWATCH already uses a "Panel of Specialists" design framework
> (see [`pos/README.md`](../../pos/README.md)). We reuse those domain experts as the *advisory
> persona* behind each squad. The squads themselves are role-based ownership units — a single
> contributor may staff several squads today, and real GitHub `@THOClabs/<team>` handles can be
> created later without changing any of the ownership boundaries below.

---

## 1. Squads & Ownership Matrix

| Squad (GitHub team) | Owns (paths) | Charter | Advisory specialists |
|---|---|---|---|
| **Core Platform** `@THOClabs/core-platform` | `nightwatch/` core (orchestrator, config, cancellation, tool_executor, health), `services/{scheduling,catalog,ephemeris,alerts,meteor_tracking}` | Orchestration, command lifecycle, scheduling, domain data | Bob Denny (integration) |
| **Mount & Drivetrain** `@THOClabs/mount-drivetrain` | `services/mount_control`, `services/encoder`, `firmware/` | Mount control, OnStepX, encoders, pointing | Howard Dutton, C.W. Musser, Richard Hedrick |
| **Imaging & Optics** `@THOClabs/imaging-optics` | `services/{camera,astrometry,focus,guiding}` | Capture, plate-solving, autofocus, autoguiding, image quality | Damian Peach, Yuri Petrunin, Craig Stark |
| **Safety & Reliability** `@THOClabs/safety-reliability` | `services/{safety_monitor,enclosure,power,weather}`, `nightwatch/{safety_interlock,watchdog,emergency_response}.py` | Environmental interlocks, fail-safe behavior, power, enclosure | Antonio García, SRO Team |
| **Voice & AI** `@THOClabs/voice-ai` | `voice/`, `services/{nlp,voice}`, `nightwatch/{voice_pipeline,llm_client}.py` | STT/TTS, NLP, voice tools, on-device inference | Alec Radford, Michael Hansen, Michael Clive |
| **Device Integration** `@THOClabs/device-integration` | `services/{indi,alpaca,simulators}` | ASCOM/INDI device abstraction, simulators | Bob Denny |
| **Release Engineering** `@THOClabs/release-engineering` | `.github/`, `docker/`, `deploy/`, `tests/`, packaging & requirements | CI/CD gates, packaging, deployment, test infra | SRO Team |
| **Docs & Community** `@THOClabs/docs-community` | `docs/`, `README.md`, `CONTRIBUTING.md`, `ROADMAP.md`, `CHANGELOG.md`, `pos/` | Docs accuracy, onboarding, roadmap upkeep | — |

The authoritative path → squad mapping lives in `.github/CODEOWNERS`; this table is the
explanation. **Safety & Reliability review is mandatory** for any change touching its paths.

---

## 2. Roles

- **Maintainer (accountable owner):** `@THOClabs`. Final approver, owns releases, sets priority,
  resolves cross-squad conflicts.
- **Squad lead:** triages issues in the squad's area within the SLAs below, keeps the squad's
  backlog ordered, and is the default reviewer via CODEOWNERS.
- **Contributor:** anyone (incl. community) picking up an issue. See
  [`CONTRIBUTING.md`](../../CONTRIBUTING.md).
- **Triage rotation:** a weekly duty (see §4) that labels/routes new issues to a squad.

> Until additional humans/teams are added to the THOClabs org, `@THOClabs` staffs every role.
> CODEOWNERS already names a real fallback owner on every path so reviews never dead-end.

---

## 3. How work is assigned (current & future)

1. **Every issue gets an owning squad.** The triage rotation applies the area in the title
   (e.g. `[safety]`, `[voice]`) and an existing label, and names the owning squad in the body.
   (Custom area labels and milestones require elevated repo permissions; until those exist we
   encode area in the **title prefix** + **body** + **CODEOWNERS**.)
2. **GitHub assignee** is set to the individual who commits to the work. When org teams exist,
   assign the squad; until then leave unassigned with the squad named in the body, or assign the
   maintainer for must-do items.
3. **PRs auto-request the owning squad** via CODEOWNERS. The PR description links the issue
   (`Closes #N`).
4. **Future assignments** flow through the backlog: `docs/governance/ISSUE_BACKLOG.md` is the
   living source of truth that maps each filed issue to its squad and priority, and is updated as
   issues are opened/closed.

### Title prefixes (area tags)
`[ci]` · `[deps]` · `[safety]` · `[voice]` · `[mount]` · `[imaging]` · `[focus]` · `[guiding]`
· `[core]` · `[devices]` · `[tests]` · `[docs]` · `[release]`

---

## 4. Triage & SLAs

| Priority | Definition | Triage target | Resolution target |
|---|---|---|---|
| **P0 — Safety/blocker** | Risk to hardware/people, or `main` unusable | same day | hotfix ASAP |
| **P1 — High** | Core feature broken, CI not gating, install broken | 2 business days | next milestone |
| **P2 — Medium** | Important but has a workaround | 1 week | scheduled |
| **P3 — Low/polish** | Cosmetic, docs, nice-to-have | best effort | backlog |

**Triage rotation duties (weekly):** label new issues, apply title prefix, route to a squad,
set priority, close duplicates/invalid, and confirm safety-related reports go to Safety &
Reliability immediately.

---

## 5. Definition of Done

- Code matches the owning squad's area and passes the **gating** CI checks (unit tests, curated
  lint, format-check) — see issue tracking the CI gate.
- New/changed behavior has tests; bug fixes include a regression test.
- Safety-relevant changes are reviewed by Safety & Reliability.
- Docs/CHANGELOG updated when user-facing behavior changes.
- The linked issue is closed by the merging PR (`Closes #N`).

---

## 6. Current backlog

See [`docs/governance/ISSUE_BACKLOG.md`](ISSUE_BACKLOG.md) for the seeded set of issues created
from the [2026-06-23 holistic review](../reviews/2026-06-23-holistic-review.md), each mapped to
its owning squad and priority.
