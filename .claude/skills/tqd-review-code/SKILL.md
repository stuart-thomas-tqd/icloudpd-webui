---
name: tqd-review-code
description: Independent comprehensive code review for icloudpd-webui
user-invocable: true
---

Review a diff or changed files as an independent senior reviewer. Ask for the ticket/diff/plan if context is missing.

Read:

1. `plans/<ticket-id>/plan.md` and second opinion, if present
2. `.github/agents/AGENTS.md`
3. `.github/agents/products/product.md`
4. `.github/agents/tech/tech.md`
5. `.github/agents/testing/testing.md`
6. `roadmap/SPEC.md`
7. The full changed files and affected tests

## Review dimensions

Assign:

- **BLOCKING**: correctness, security, data loss, contract, required test, or TDD violation
- **WARNING**: should fix
- **SUGGESTION**: optional improvement

Assess:

1. TDD evidence
2. Plan compliance and scope
3. Correctness and edge cases
4. Auth/CSRF/session boundaries
5. Subprocess/cancellation/race safety
6. SQLite migration and backup/rollback
7. Destructive-operation safeguards
8. Secret/log redaction
9. Docker/runtime behavior
10. README/spec ownership updates
11. Feature branch and stacked-PR compliance

For subprocess changes, check argument arrays, overlap locks, graceful stop, and process cleanup.

For destructive changes, require warning, opt-in, dry-run, confirmation, and upstream completion evidence.

For dependency changes, verify package advisories were reviewed and lock files were tested.

## Output

```markdown
## Code Review

**Plan:** plans/<ticket-id>/plan.md or no plan

### Summary

### TDD Evidence
- [ ] Red-before-green evidence for every behavior change

### Branch/Stack Evidence
- [ ] A dedicated feature branch was used
- [ ] Changes belong to one vertical slice
- [ ] Child PR targets the preceding branch
- [ ] The diff does not include later stack phases

### Issues
#### BLOCKING
- [file:line] [Category] Description

#### WARNING
- [file:line] [Category] Description

#### SUGGESTION
- [file:line] Description

### Verdict
APPROVED / APPROVED WITH SUGGESTIONS / CHANGES REQUIRED
```
