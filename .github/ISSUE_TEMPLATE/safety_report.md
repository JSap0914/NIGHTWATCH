---
name: Safety / Interlock Item
about: Anything touching the deterministic safety path (weather, interlock, enclosure, emergency, watchdog, cancellation)
title: '[SAFETY] '
labels: 'type:safety, area:weather-safety, priority:p0-critical'
assignees: ''
---

> ⚠️ **Safety-critical.** The deterministic safety stack
> (`services/safety_monitor/`, `nightwatch/safety_interlock.py`,
> `nightwatch/emergency_response.py`, `nightwatch/watchdog.py`) is the **sole**
> authority that can halt / park / close the observatory. Per the immovable
> guardrails in `pos/OPUS48_CAPABILITY_REVIEW.md`, changes here get
> per-change human review and **must not** be bundled into large multi-area
> PRs. **No LLM or cloud model may ever enter this loop.**

## Description
What is the safety concern or change?

## Hazard / failure mode
What can go wrong, and what is the physical/operational consequence?
(e.g. "rain mid-exposure → roof closes before capture aborts → water damage")

## Current behavior
What does the code do today? (file:line)

## Required behavior
What must it do instead? How is "fail-safe" defined for this case?

## Guardrail check
- [ ] No LLM / cloud model is introduced into the hard-safety loop
- [ ] Change is reviewed per-change (not bundled)
- [ ] Verified against simulators only (no real hardware unless approved)
- [ ] Does not weaken any existing interlock, veto, or watchdog

## Acceptance criteria
- [ ] Deterministic test covering the hazard
- [ ] Reviewed and approved by `@THOClabs/safety-team`
