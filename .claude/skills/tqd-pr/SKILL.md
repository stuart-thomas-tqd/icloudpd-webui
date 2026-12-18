---
name: tqd-pr
description: Prepare an icloudpd-webui pull request with template and developer checklist
user-invocable: true
---

Prepare or open a PR only after explicit confirmation.

Ask for the ticket ID if not provided.

## Context

Read:

1. `plans/<ticket-id>/test-plan-dev.md`
2. `plans/<ticket-id>/plan.md`
3. `.github/PULL_REQUEST_TEMPLATE.md`
4. `.github/pull_request_template.md`, if the first is absent
5. `git status`
6. `git log main..HEAD --oneline`
7. `git diff main...HEAD --stat`

Stop if the developer test plan is missing.

## Pre-PR checks

Require relevant checks:

```powershell
python -m pytest
npm run test:ui
ruff check .
bandit -r app
npm audit --audit-level=high
pip-audit -r requirements.txt
docker compose build
docker compose up -d
docker compose down
```

Run only commands applicable to the changed area, but never suppress failed release gates.

## PR body

Preserve the repository PR template. Append a developer checklist derived from `test-plan-dev.md`.

Include:

- Summary
- Plan reference
- Tests and results
- Security/credential/destructive-operation impact
- Documentation updates
- Release/CI caveat

## Metadata

- Title: `<TICKET-ID>: <concise description>`
- Base: `main` for the first PR in a stack
- Base: the preceding feature branch for child PRs
- Verify the PR diff contains only commits unique to this branch
- Verify stacked PR descriptions list the parent PR/branch
- Draft or ready status
- Requested reviewers

Show the full title and body and get explicit confirmation before `gh pr create`.

Never modify source code, create commits, amend commits, or use `--no-verify` in this skill.
