---
name: tqd-check-standards
description: Check repository changes against iCloudPD Web UI standards
user-invocable: true
---

Review staged changes, the diff, or specified files against `.github/agents/`.

Load:

1. `.github/agents/AGENTS.md`
2. `.github/agents/tech/tech.md`
3. `.github/agents/testing/testing.md`
4. `.github/agents/products/product.md`
5. `roadmap/SPEC.md`

## Checks

### Branch and PR structure

- Implementation is on a `feature/<ticket>-<slice>` branch.
- Stacked PR child branches target the immediately preceding feature branch.
- The first PR in a stack targets `main`.
- No branch contains unrelated roadmap phases.
- The diff is limited to one vertically testable slice.
- PR order and parent branches are documented.

### Python and FastAPI

- Python 3.12-compatible code
- Typed dataclasses/models where state is explicit
- Route handlers thin and transport-focused
- FastAPI dependencies used for auth/CSRF once implemented
- Input validation at route boundaries
- Parameter arrays for subprocesses, never shell strings
- Apple passwords and MFA codes absent from args/logs
- Graceful subprocess cancellation and bounded output

### Data and security

- SQLite source-of-truth design follows migrations and backups
- Passwords use a memory-hard KDF
- Secrets are encrypted and redacted
- CSRF, origin/Fetch Metadata, secure cookies, and auth dependencies are present
- No real Apple/provider credentials in code or tests

### UI

- Jinja2 semantic HTML and accessible labels
- Visible, keyboard-operable controls
- Destructive controls include warning and confirmation
- PWA never caches private API/state data

### Documentation

- README updated only for setup, env vars, ports, auth, Docker, tests, backup, or troubleshooting
- Private roadmap remains ignored
- Product/spec/supporting owners updated together

### Tests

- Tests verify observable behavior
- Tests live under `tests/` or Playwright UI suites
- No real wall-clock sleeps in timing-sensitive tests
- Tests are independent and deterministic
- Red/green evidence exists for behavior changes

### Output

```markdown
## Standards Check

### Violations
#### FAIL - Must Fix
- [file:line] Rule violated

#### WARN - Should Fix
- [file:line] Recommendation

### Result: PASS / FAIL
```
