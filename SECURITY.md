# Security and Safety Reporting

NIGHTWATCH controls observatory equipment and includes local AI, hardware
interfaces, weather safety logic, and deployment automation. Treat security
vulnerabilities and safety hazards as high-priority reports, even when they are
found only in simulator mode.

## Supported Versions

The project is currently in `0.1.0-dev` alpha development. Security and safety
fixes should target `main` unless a maintainer has created a release branch.

## What to Report Privately

Use a private maintainer channel, rather than a public issue, for reports that
include:

- Credential, token, key, or private network exposure.
- Remote code execution, privilege escalation, or container breakout risk.
- Unauthorized observatory control, command injection, or unsafe remote access.
- Vulnerabilities in deployment scripts that could expose host devices.
- Reproducible safety bypasses that could park, slew, power, or close equipment
  incorrectly in a live observatory.

If private vulnerability reporting is enabled for the repository, use GitHub's
private vulnerability reporting flow. Otherwise, contact a repository maintainer
and share only the minimum detail needed to establish a private channel.

## What to Report Publicly

Open a public issue for:

- Documentation mistakes that do not expose secrets.
- Simulator-only bugs without a plausible live-hardware hazard.
- Dependency update requests without an active exploit path.
- Feature requests, usability problems, and routine maintenance tasks.

Use the **Safety Risk** issue template for hazards that can be discussed
publicly without exposing sensitive operational details.

## Safety-Critical Response Expectations

For safety issues, maintainers should:

1. Assign the `@THOClabs/nightwatch-safety-reliability` owner immediately.
2. Add the affected subsystem owner from `CODEOWNERS`.
3. Document an operator mitigation before implementing the code fix.
4. Add or update tests for the failure mode whenever practical.
5. Update operator docs if procedures, alarms, or safe-state behavior change.

## Secret and Environment Handling

- Do not commit `.env` files, credentials, certificates, SSH keys, API tokens,
  observatory coordinates for private sites, or hardware access credentials.
- Prefer `nightwatch.yaml` for safety thresholds because safety-related
  environment overrides are intentionally deny-by-default in the application.
- Rotate any secret that may have been exposed in an issue, PR, log, artifact,
  or support transcript.

## Scope Notes

NIGHTWATCH depends on third-party astronomy, AI, and deployment packages. Report
upstream vulnerabilities to the relevant upstream project when the issue is not
specific to NIGHTWATCH's use of that package. Open a NIGHTWATCH maintenance task
when a dependency update is needed to consume an upstream fix.
