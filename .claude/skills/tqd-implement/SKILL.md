---
name: tqd-implement
description: Implement a planned tqd ticket using strict red/green TDD and repository standards
user-invocable: true
---

Implement only an existing approved plan.

## Setup

Ask for the ticket ID if not provided.

Before editing:

1. Confirm `git status`.
2. Start from `main` or the explicitly named parent branch.
3. Create `feature/<ticket-id>-<short-description>`.
4. Use the plan's parent/child PR target metadata.
5. Rebase or merge the parent branch locally before coding if it changed.
6. Stop if the working tree is not clean or the branch does not match the plan.

Read in this order:

1. `plans/<ticket-id>/plan.md`
2. `plans/<ticket-id>/plan_second-opinion.md`, if present
3. `.github/agents/AGENTS.md`
4. `.github/agents/testing/testing.md`
5. `.github/agents/tech/tech.md`
6. `.github/agents/products/product.md`
7. The files listed in the implementation plan

Stop if the plan is missing. Direct the user to `/tqd-plan`.

## Execute strictly

For each plan step:

### RED

1. Add or update only the named targeted test.
2. Run only that test.
3. Confirm failure for the missing behavior, not setup/syntax/environment failure.
4. If it passes unexpectedly, stop and tighten the test or revise the plan.

### GREEN

1. Add the minimum production code for that failing test.
2. Run the targeted test green.
3. Run the relevant broader suite:
   - `python -m pytest`
   - `npm run test:ui`
   - Docker Compose build/start test when runtime files changed

### REFACTOR

Refactor only behavior-preserving code and keep tests green.

## Rules

- Plan is law; surface deviations before proceeding.
- No production edit before targeted RED evidence.
- No shell-based subprocess command construction.
- No Apple password or MFA code in subprocess arguments or logs.
- No unbounded process output or silent error swallowing.
- No hardcoded secrets or real Apple/provider credentials.
- No scope creep.
- Keep private roadmap files ignored.

## Dependency changes

Before changing a manifest or lock file:

- Use `pip-audit` or `npm audit` as applicable
- Prefer pinned compatible versions
- If an upgrade affects the container, include Trivy and SBOM verification

## Verification

For the final implementation:

1. `python -m pytest`
2. `npm run test:ui` when UI behavior changed
3. Relevant lint/type/security commands once implemented
4. Docker Compose build/start/health when Docker/runtime files changed
5. Update `README.md` and ownership specs when behavior or setup changed

## Review

After implementation, spawn or run an independent `/tqd-review-code` pass. If it reports blocking issues, fix them in separate red/green cycles and re-review.
