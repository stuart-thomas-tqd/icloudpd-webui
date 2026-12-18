---
name: tqd-test-review
description: Review test quality and coverage for icloudpd-webui changes
user-invocable: true
---

Review test changes and affected source against `.github/agents/testing/testing.md`.

## Coverage

- Happy paths
- Error paths
- Empty/null/boundary values
- Concurrent or overlapping operations
- Restart and recovery
- Redacted secrets and 2FA codes
- Authentication/session/CSRF
- SQLite migration/corruption
- Subprocess lock/cancellation
- Destructive confirmation/dry-run
- Mobile viewport and accessibility

## TDD

Look for red-before-green evidence. Application code added in the same commit without targeted red evidence is a process violation.

## Test quality

- Observable behavior, not implementation trivia
- Independent tests
- No real Apple/provider credentials
- No real wall-clock sleeps
- Mock external services at the correct boundary
- Playwright waits for observable state, not arbitrary delays

## Output

```markdown
## Test Review

### Coverage Assessment
| Area | Coverage | Notes |
|---|---|---|

### TDD Compliance
PASS / FAIL

### Missing Coverage

### Issues
#### BLOCKING
- Description

#### WARNING
- Description

### Verdict
ADEQUATE / INADEQUATE
```
