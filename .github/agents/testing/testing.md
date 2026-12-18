# Testing specification

## TDD

Follow red/green TDD:

1. Read the product requirement and existing tests.
2. Add or update a focused failing test.
3. Confirm that the test fails for the intended reason.
4. Implement the smallest complete change.
5. Run the focused test.
6. Run relevant broader tests before completion.

Do not write tests that only restate implementation constants or mock framework behavior.

## Test ownership

- Python unit/API behavior: `tests/test_*.py`
- Browser behavior and visuals: Playwright configuration and UI suites
- Accessibility: Axe assertions
- Container behavior: Docker Compose and workflow tests or commands
- Security: SAST/SCA/secret/IaC/DAST gates

## Minimum verification

## Stacked-delivery verification

Before a PR is ready:

- Confirm the branch name follows `feature/<ticket>-<short-description>`.
- Confirm the PR base is `main` or the preceding branch.
- Run the focused test slice on the child branch.
- Verify parent-branch changes are included without unrelated later-stack work.
- Re-run only affected branches/tests after rebasing or merging a parent.

Always use the smallest command covering the change.

Escalate to:

```powershell
python -m pytest
npm run test:ui
```

when shared, security, UI, or process behavior changes.
