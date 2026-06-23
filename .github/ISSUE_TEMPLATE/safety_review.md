---
name: Safety Review
about: Review changes or risks that may affect equipment safety or fail-safe behavior
title: '[SAFETY] '
labels: 'type: safety-review,status: needs-triage,safety: critical'
assignees: ''
---

## Safety Concern
Describe the safety behavior, risk, or proposed change.

## Ownership and Triage
- **Owner role**: Safety and Controls Lead
- **Backup owner role**: [Operations and Reliability / Hardware Integration / Core Platform]
- **Component**: [safety / hardware / core / ops / voice-ai / imaging]
- **Priority**: [P0 / P1 / P2 / P3]

## Affected Equipment or Workflow
- [ ] Mount movement
- [ ] Enclosure or roof movement
- [ ] Weather veto or sensor input
- [ ] Power or UPS behavior
- [ ] Voice command execution
- [ ] Camera, focus, or guiding automation
- [ ] Other:

## Fail-Safe Behavior
Describe what NIGHTWATCH should do when conditions are unsafe or unknown.

## Required Validation
- [ ] Unit test for safety condition
- [ ] Simulator validation
- [ ] Hardware bench validation
- [ ] Field validation
- [ ] Operator documentation update

## Acceptance Criteria
- [ ] Safety impact is understood and documented.
- [ ] Existing interlocks are not bypassed.
- [ ] Unsafe or unknown states fail safe.
- [ ] Rollback or safe-stop behavior is documented.

## Notes and Evidence
Add logs, diagrams, command output, or test results.
