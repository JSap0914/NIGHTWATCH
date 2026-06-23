---
name: Safety Risk
about: Report a hazard, safety regression, or fail-safe gap
title: '[SAFETY] '
labels: safety, needs-triage
assignees: ''
---

## Safety Risk Summary
Describe the hazard, unsafe behavior, or safety-control gap.

## Affected System
- [ ] Mount movement
- [ ] Enclosure / roof
- [ ] Weather monitoring
- [ ] Power management
- [ ] Voice command / tool execution
- [ ] Emergency shutdown
- [ ] Watchdog / health monitoring
- [ ] Deployment or operator procedure

## Severity
- [ ] Critical: could damage equipment or create immediate unsafe operation
- [ ] High: could prevent a required fail-safe action
- [ ] Medium: reduces safety margin or operator confidence
- [ ] Low: documentation, observability, or non-blocking safety concern

## Evidence
Include logs, reproduction steps, configuration, simulator output, or hardware
observations.

## Expected Safe Behavior
What should NIGHTWATCH do to fail safe?

## Actual Behavior
What did NIGHTWATCH do instead?

## Immediate Mitigation
Document any operator workaround, disabled feature, or temporary configuration.

## Required Review
- [ ] Safety & reliability owner
- [ ] Affected hardware/service owner
- [ ] Tests added or updated for failure mode
- [ ] Operator documentation updated if procedures change
