# NIGHTWATCH Operations Runbook

This runbook defines the minimum operating practices for continued use of
NIGHTWATCH. Pair it with `docs/PREFLIGHT_CHECKLIST.md` for observing-session
startup and `docs/TROUBLESHOOTING.md` for component-specific diagnostics.

## Daily or session-start checks

Before an observing session:

1. Complete `docs/PREFLIGHT_CHECKLIST.md`.
2. Confirm there are no open P0 issues.
3. Confirm there are no open P1 safety, deployment, or hardware issues that
   affect the planned session.
4. Run the no-hardware smoke path when hardware is not attached.
5. Verify logs are writable and time synchronization is correct.
6. Confirm weather, enclosure, mount, power, and voice services are healthy.

## Weekly maintenance

- Review all issues with `status: needs-triage`.
- Assign each issue to an owner role from `TEAM_OWNERSHIP.md`.
- Review Dependabot or dependency update PRs.
- Check CI failures on `main`.
- Review disk usage for logs, captures, and model files.
- Verify the latest backup can be listed and checksummed.

## Monthly maintenance

- Run a restore drill in a non-production location.
- Review open P0/P1 issues with component owners.
- Review safety-critical changes merged since the last release.
- Check systemd units, Docker Compose files, and install docs against current
  runtime entrypoints.
- Refresh operator contact and escalation details.

## Incident response

Create an incident issue for any event that affects safety, equipment movement,
data integrity, or observing continuity.

### Immediate response

1. Stop unsafe activity.
2. Park the mount and close the enclosure if conditions are unsafe or unknown.
3. Preserve logs before restarting services.
4. Record timeline, symptoms, commands, weather, and hardware state.
5. Open an incident issue using the operations incident template.

### Incident closure

Do not close an incident issue until:

- Root cause or best current explanation is documented.
- Follow-up bug, safety-review, or maintenance issues are filed.
- Any P0 follow-up has an owner.
- Operator docs or runbooks are updated if the response procedure changed.

## Release readiness

A release candidate should not be used for live hardware unless:

- Unit tests pass.
- Core lint/format checks pass or known baseline exceptions are documented.
- Simulator smoke tests pass.
- Safety-critical PRs have Safety and Controls Lead review.
- Install, config, and systemd docs match current runtime behavior.
- Rollback instructions are documented.

## Backup and restore expectations

Back up:

- `/etc/nightwatch/` configuration.
- Application version and commit SHA.
- Observation captures and metadata.
- Operator logs and incident notes.
- Local model configuration and device calibration files.

Restore validation should prove:

- Config loads without validation errors.
- Services can start in simulator mode.
- Logs and captures are readable.
- Safety defaults remain fail-safe.

## Escalation guide

| Symptom | First owner | Backup owner | Required issue |
| --- | --- | --- | --- |
| Unsafe weather state or missed veto | Safety and Controls Lead | Operations and Reliability Lead | Incident and safety-review |
| Mount motion anomaly | Hardware Integration Lead | Safety and Controls Lead | Incident and bug |
| Enclosure or power fault | Operations and Reliability Lead | Hardware Integration Lead | Incident and bug |
| Voice command causes unsafe intent | Voice and AI Lead | Safety and Controls Lead | Incident and safety-review |
| CI blocks release | Test and Validation Lead | Core Platform Lead | Maintenance |
| Dependency vulnerability | Security and Supply Chain Lead | Operations and Reliability Lead | Maintenance or security |
| Docs mislead operators | Documentation Lead | Relevant component owner | Documentation or bug |
