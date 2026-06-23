# NIGHTWATCH Issue Backlog

This is the curated, prioritized backlog for NIGHTWATCH. It is the human-readable
mirror of the canonical, machine-readable source at
[`.github/issue_backlog.yml`](../.github/issue_backlog.yml).

To turn this backlog into live GitHub issues (idempotently — safe to re-run),
run the seeder from a checkout with the `gh` CLI authenticated:

```bash
# Preview without writing anything to GitHub:
python bin/seed_github_issues.py --dry-run

# Create/sync labels, milestones, and issues:
python bin/seed_github_issues.py
```

The seeder also creates the full label taxonomy
([`.github/labels.yml`](../.github/labels.yml)) and the milestones below.
Issues are matched by exact title, so editing a body here + in the YAML and
re-running keeps GitHub in sync without duplicates.

Ownership for every `area:*` label is defined in [`TEAM.md`](TEAM.md) and
enforced via [`.github/CODEOWNERS`](../.github/CODEOWNERS). The full rationale
for the priorities is in [`CODEBASE_REVIEW.md`](CODEBASE_REVIEW.md) and
[`pos/OPUS48_CAPABILITY_REVIEW.md`](../pos/OPUS48_CAPABILITY_REVIEW.md).

---

## Milestones

| ID | Milestone | Theme |
|----|-----------|-------|
| M1 | Hygiene & Stabilization | Trustworthy green baseline before the big build |
| M2 | Safety Gate: Abort & Concurrency | System-wide cancel + per-resource locks (precondition for autonomy) |
| M3 | Night Executor & Typed Verbs | The headline autonomy unlock (ships with M2) |
| M4 | Remote Observe/Abort Surface | Off-site status + hard ABORT/PARK/CLOSE |
| M5 | Advanced & Future | Process re-baseline, fireball responder, Alpaca, hardware bring-up |

> **Safety ordering (non-negotiable):** the M3 night executor must not ship
> before the M2 safety gate. They are one safety-coupled release.

---

## Backlog (29 issues)

Legend — Pri: P0 critical · P1 high · P2 medium · P3 low.

### M1 — Hygiene & Stabilization

| Pri | Title | Area | Type |
|-----|-------|------|------|
| P0 | Fix broken `_get_tools()` import — LLM runs without tool schemas | llm-orchestration | bug |
| P1 | Retire stale Anthropic Haiku default in llm_client (AID-013) | llm-orchestration | bug |
| P1 | Fix non-collecting / non-portable unit tests (hardcoded paths) | devops | test |
| P1 | Harden CI: stop masking test/lint/type failures | devops | ci-cd |
| P1 | Unify emergency-stop command naming (`stop_mount` vs `stop_telescope`) | llm-orchestration | bug |
| P1 | Fix systemd integration (`sd_notify` / `--shutdown` mismatch) | devops | bug |
| P2 | Unify the LLM model identifier across config/constants/client | llm-orchestration | tech-debt |
| P2 | Rewrite ROADMAP.md to match the live leverage ranking | docs-product | docs |
| P2 | Mark hardware tests with `@pytest.mark.hardware` | devops | test |
| P2 | Fix or remove `create_default_handlers()` dead/broken path | llm-orchestration | bug |
| P2 | Audit voice quick-match mappings against real tool names | llm-orchestration | bug |
| P2 | INDI client: soft-degrade when PyIndi is missing | indi-alpaca | bug |
| P3 | Reconcile package version (`0.1.0` vs `0.1.0-dev`) | devops | tech-debt |

### M2 — Safety Gate: Abort & Concurrency

| Pri | Title | Area | Type |
|-----|-------|------|------|
| P0 | Propagate `CancelToken` system-wide (mount/enclosure/guiding/focus/weather) | weather-safety | safety · safety-gate |
| P0 | Per-resource asyncio locks; replace global lock + context rejection (ARCH-005) | llm-orchestration | safety · safety-gate |
| P1 | Resolve concurrent-command policy TODO in orchestrator | llm-orchestration | safety · safety-gate |
| P2 | Make plate-solver binary/index paths configuration-driven | astrometry | tech-debt |
| P2 | Raise unit-test coverage toward 80% and enforce it | devops | test |

### M3 — Night Executor & Typed Verbs

| Pri | Title | Area | Type |
|-----|-------|------|------|
| P1 | Night executor: `run_target()` with cancel + safety checkpoint per step | llm-orchestration | feature (blocked by M2) |
| P1 | Night executor: `run_night(ScheduleResult)` with replanning | scheduling | feature (blocked) |
| P1 | Wire scheduler output to actuation (currently narration-only) | scheduling | feature |
| P1 | Type the acquisition verbs the night executor calls | llm-orchestration | task |
| P1 | Wire the full tool surface to ToolExecutor + param models | llm-orchestration | feature |
| P2 | Implement observation session logging behind `get_observation_log` | nlp-ai | feature |

### M4 — Remote Observe/Abort Surface

| Pri | Title | Area | Type |
|-----|-------|------|------|
| P1 | Minimal remote status + hard ABORT/PARK/CLOSE surface | devops | feature |

### M5 — Advanced & Future

| Pri | Title | Area | Type |
|-----|-------|------|------|
| P2 | Deterministic fireball responder bridge (meteor → orchestrator) | meteor | feature (blocked by M2+M3) |
| P2 | Process re-baseline: update CLAUDE.md context-budget rules | docs-product | task |
| P2 | Track hardware bring-up program (OTA / mount / pier / site / power) | mount | hardware |
| P3 | Alpaca server (HWS-006): expose observatory to standard clients | indi-alpaca | feature |

---

## Adding to the backlog
1. Add an entry to [`.github/issue_backlog.yml`](../.github/issue_backlog.yml)
   (title, `labels`, `milestone`, `body`).
2. Mirror it in the appropriate table above.
3. Run `python bin/seed_github_issues.py` to create it on GitHub.

Use the matching issue template when filing ad-hoc issues directly on GitHub:
[`bug_report`](../.github/ISSUE_TEMPLATE/bug_report.md),
[`feature_request`](../.github/ISSUE_TEMPLATE/feature_request.md),
[`task`](../.github/ISSUE_TEMPLATE/task.md), or
[`safety_report`](../.github/ISSUE_TEMPLATE/safety_report.md).
