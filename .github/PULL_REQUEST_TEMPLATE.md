## Summary
Brief description of what this PR does.

## Related Issues
Fixes #(issue number)

## Ownership
- **Owner role**: [Core Platform / Safety and Controls / Hardware Integration / Imaging Systems / Voice and AI / Operations and Reliability / Test and Validation / Documentation]
- **Component**: [core / safety / hardware / imaging / voice-ai / ops / qa / docs / security]
- **Safety Impact**: [safety-critical / safety-adjacent / none]
- **Required CODEOWNERS review requested**: [yes / no / n/a]

## Type of Change
- [ ] Bug fix (non-breaking change that fixes an issue)
- [ ] New feature (non-breaking change that adds functionality)
- [ ] Breaking change (fix or feature that would cause existing functionality to not work as expected)
- [ ] Documentation update
- [ ] Refactoring (no functional changes)
- [ ] Test addition/update

## Changes Made
- Change 1
- Change 2
- Change 3

## Safety Checklist
If this PR involves telescope/enclosure control or safety systems:
- [ ] Linked issue is labeled `safety: critical` or `safety: adjacent`
- [ ] Safety and Controls Lead review requested
- [ ] Changes do not bypass safety interlocks
- [ ] Weather safety checks remain functional
- [ ] Emergency stop functionality preserved
- [ ] Graceful shutdown sequence intact
- [ ] Tool confirmation prompts maintained for destructive actions
- [ ] Unsafe or unknown states fail safe

## Testing
- [ ] Unit tests pass (`pytest tests/unit/`)
- [ ] Integration tests pass (`pytest tests/integration/`)
- [ ] Manually tested with simulators
- [ ] Tested with actual hardware (if applicable)
- [ ] Validation evidence added to linked issue

## Voice Commands
If this PR adds/modifies voice commands:
- [ ] Command documented in VOICE_COMMANDS.md
- [ ] Natural language variations tested
- [ ] Response messages are clear and concise
- [ ] Confirmation required for safety-critical commands

## Documentation
- [ ] Code comments added/updated
- [ ] README updated (if needed)
- [ ] API documentation updated (if needed)
- [ ] Configuration examples updated (if needed)

## Screenshots / Logs
If applicable, add screenshots or relevant log output.

## Additional Notes
Any additional information reviewers should know.
