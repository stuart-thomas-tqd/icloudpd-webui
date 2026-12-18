---
name: tqd-test-plan
description: Produce developer and QE test plans for an icloudpd-webui change
user-invocable: true
---

Create two separate documents: a fast developer plan and a comprehensive QE plan.

Require `plans/<ticket-id>/plan.md`. If absent, direct the user to `/tqd-plan`.

## Developer plan

Include branch and PR scope:

- Feature branch name
- Parent branch
- PR base
- Unique branch change
- Merge prerequisite

Save to `plans/<ticket-id>/test-plan-dev.md`.

Include only manual checks that automation cannot prove:

- Container build/start/health
- Live UI state and copy
- Real-time subprocess/log behavior
- Notification delivery to a disposable test endpoint
- Browser PWA installation when applicable
- High-risk regression spot checks

Add an automated coverage summary but do not duplicate automated cases in the manual checklist.

## QE plan

Save to `plans/<ticket-id>/test-plan-qe.md`.

Include:

1. Scope and objectives
2. Preconditions and disposable test data
3. Functional happy/error/boundary cases
4. Security regression
5. SQLite migration and restore
6. Subprocess concurrency/restart/cancellation
7. Destructive-operation safeguards
8. Container/Compose/Docker Desktop behavior
9. Accessibility and responsive viewport checks
10. Notification provider mocks
11. Exit criteria

Use concrete inputs and expected results.

## Format

Use structured tables:

| Scenario | Pre-conditions | Steps | Input | Expected result | Status |
|---|---|---|---|---|---|

Do not include test implementation code.
