# NIGHTWATCH — Seeded Issue Backlog

Living index of the GitHub issues seeded from the
[2026-06-23 holistic review](../reviews/2026-06-23-holistic-review.md), mapped to the owning
squad ([`TEAM.md`](TEAM.md)) and priority. Keep this in sync as issues are opened/closed.

> Created 2026-06-23. Repo: `THOClabs/NIGHTWATCH`.
> Tracking epic: [#86](https://github.com/THOClabs/NIGHTWATCH/issues/86).

## Recommended order of execution

The first four items unblock everything else (make failures *visible*, make the package
*installable*, then make the *most-used* surface and the *safety* subsystem testable):

1. #66 — make CI gating
2. #67 — fix dependency manifests
3. #69 — repair uncollectable tests (safety monitor)
4. #68 — fix undefined-name voice-tool bugs

## Bugs / hardening

| # | Title | Squad | Priority |
|---|-------|-------|:--------:|
| [#66](https://github.com/THOClabs/NIGHTWATCH/issues/66) | `[ci]` Make CI actually gating (exit codes swallowed) | Release Engineering | P1 |
| [#67](https://github.com/THOClabs/NIGHTWATCH/issues/67) | `[deps]` Fix dependency manifests so the package installs & imports | Release Engineering | P1 |
| [#68](https://github.com/THOClabs/NIGHTWATCH/issues/68) | `[voice]` Undefined names in `telescope_tools` handlers → `NameError` | Voice & AI | P1 |
| [#69](https://github.com/THOClabs/NIGHTWATCH/issues/69) | `[tests]` Three unit-test files fail to collect; safety monitor untested | Release Eng + Safety | P1 |
| [#70](https://github.com/THOClabs/NIGHTWATCH/issues/70) | `[core]` Session log saved twice during safe shutdown | Core Platform | P2 |
| [#71](https://github.com/THOClabs/NIGHTWATCH/issues/71) | `[mount]` PEC status `ready` incorrect when playing | Mount & Drivetrain | P2 |
| [#72](https://github.com/THOClabs/NIGHTWATCH/issues/72) | `[safety]` Power-failure simulation hangs (never-completing await) | Safety & Reliability | P1 |
| [#73](https://github.com/THOClabs/NIGHTWATCH/issues/73) | `[focus]` Focuser move/settle async tests hang (can block indefinitely) | Imaging & Optics | P1 |
| [#74](https://github.com/THOClabs/NIGHTWATCH/issues/74) | `[catalog]` `CatalogObject` API drift breaks 7 catalog tests | Core Platform | P2 |
| [#75](https://github.com/THOClabs/NIGHTWATCH/issues/75) | `[tests]` Unit suite ~4 min due to real sleeps — use controllable clocks | Release Engineering | P2 |
| [#76](https://github.com/THOClabs/NIGHTWATCH/issues/76) | `[lint]` ruff sweep + enforce; stop ignoring `F821` | Release Engineering | P2 |
| [#77](https://github.com/THOClabs/NIGHTWATCH/issues/77) | `[docs]` Reconcile version/roadmap/changelog inconsistencies | Docs & Community | P3 |
| [#78](https://github.com/THOClabs/NIGHTWATCH/issues/78) | `[docs]` Repo slug inconsistency: `THOClabs` vs `THOC-Labs` | Docs & Community | P3 |
| [#79](https://github.com/THOClabs/NIGHTWATCH/issues/79) | `[release]` Prune ~70 stale remote branches | Release Engineering | P3 |

## Roadmap features

| # | Title | Squad | Milestone |
|---|-------|-------|:---------:|
| [#80](https://github.com/THOClabs/NIGHTWATCH/issues/80) | `[imaging]` Camera integration (ZWO ASI SDK) | Imaging & Optics | v0.2 |
| [#81](https://github.com/THOClabs/NIGHTWATCH/issues/81) | `[imaging]` Plate solving (astrometry.net + ASTAP fallback) | Imaging & Optics | v0.2 |
| [#85](https://github.com/THOClabs/NIGHTWATCH/issues/85) | `[voice]` Imaging voice commands | Voice & AI | v0.2 |
| [#82](https://github.com/THOClabs/NIGHTWATCH/issues/82) | `[core]` Observation sequence engine | Core Platform | v0.3 |
| [#83](https://github.com/THOClabs/NIGHTWATCH/issues/83) | `[safety]` Advanced safety & multi-sensor monitoring | Safety & Reliability | v0.4 |
| [#84](https://github.com/THOClabs/NIGHTWATCH/issues/84) | `[core]` Alert system (push/email/SMS, escalation) | Core Platform | v0.4 |

## Notes on tooling constraints

The automation account used to seed this backlog can **create** issues but cannot create custom
labels/milestones or edit/close issues. Therefore:

- Area and milestone are encoded in the **title prefix** and **issue body** (and here), not as
  custom labels. Only the repo's existing labels (`bug`, `enhancement`, `documentation`,
  `good first issue`, `help wanted`, …) were applied.
- Squad ownership is authoritative in [`.github/CODEOWNERS`](../../.github/CODEOWNERS) and
  [`TEAM.md`](TEAM.md); set GitHub assignees/teams once the org teams exist.
- A leftover probe issue (#43, titled "TEST - delete me") was created while verifying capability
  and could not be auto-closed due to permissions — close it manually.
