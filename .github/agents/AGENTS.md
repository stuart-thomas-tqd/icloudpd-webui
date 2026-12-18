# Agent instructions

## Source of truth

Before implementation, read these files:

- `roadmap/SPEC.md`: approved product and architecture decisions.
- `roadmap/roadmap.md`: implementation phases and exit criteria.
- `roadmap/phase-*.md`: phase-specific technical rules.
- `roadmap/tech-debt-security-analysis.md`: release and code-quality gates.
- `README.md`: user-facing setup and runtime behavior.

When a change affects behavior, update product/spec documentation and affected tests in the same change set.

The private `roadmap/` folder is planning context and must remain ignored by Git.

## Claude skills

Use repository-specific Claude skills under `.claude/skills/`:

- `/tqd-plan` for implementation planning
- `/tqd-implement` for red/green implementation
- `/tqd-check-standards` for standards compliance
- `/tqd-review-code` for independent code review
- `/tqd-second-opinion` for adversarial plan/code review
- `/tqd-security-review` for security review
- `/tqd-test-plan` for developer/QE test plans
- `/tqd-test-review` for test quality and coverage
- `/tqd-pr` for pull-request preparation

## Operating model

- Work in small, complete increments.
- Work on a dedicated feature branch for every implementation ticket.
- Never implement or commit directly on `main`.
- Split one roadmap/large-ticket delivery into stacked PR-sized feature branches.
- Each branch must deliver one vertical, independently reviewable slice.
- Each PR must have at least one green test slice and update directly affected docs/specs.
- Stack PRs by targeting the immediately preceding feature branch, not `main`, until the foundation is ready.
- The first PR in a stack targets `main`; subsequent PRs target the branch below them.
- Rebase or merge the parent branch locally before starting a child branch.
- Avoid rebasing public/shared branches without user approval.
- Keep branches short-lived and no wider than a ticket-sized change.
- Do not bundle unrelated roadmap phases into one PR.
- Inspect existing code and tests before editing.
- Prefer red/green TDD: add or update a failing test first, implement, then run the smallest relevant test command.
- Preserve existing behavior unless the spec or user explicitly changes it.
- Make surgical changes. Do not silently fix unrelated debt.
- Surface security and data-loss risks explicitly.
- Ask only about decisions that materially affect product behavior, architecture, security, or destructive operations. Otherwise make a reasonable default and document it.
- Commit only when explicitly requested.
- Never alter or commit secrets or real Apple credentials.

## Repository structure

- `app/main.py`: FastAPI routes and application lifespan.
- `app/templates/`: Jinja2 HTML templates.
- `app/static/`: browser JavaScript and CSS.
- `app/*_runner.py`: subprocess/process managers.
- `app/config_store.py`: settings and encryption behavior.
- `tests/`: Python unit/API tests.
- `playwright.config.js`: local browser test configuration.
- `docker-compose*.yml`: container deployment and source-build examples.
- `.github/workflows/`: container publication and CI workflows.

## Product ownership

Declared behavior belongs in `roadmap/SPEC.md`:

- Authentication and session rules
- Fixed first-login credentials
- All-or-nothing authorization
- SQLite/migration rules
- Sync and destructive-operation policies
- Notification provider sequencing
- PWA and mobile behavior

Feature implementation must respect `roadmap/SPEC.md` and must not invent behavior that conflicts with it.

## Python and FastAPI rules

- Use Python 3.12-compatible syntax.
- Prefer dataclasses and typed dictionaries for explicit state.
- Validate external input at route boundaries.
- Keep route functions thin; put process/configuration logic in managers or services.
- Never build subprocess commands from shell strings.
- Pass subprocess arguments as arrays.
- Never place Apple passwords or MFA codes in process arguments or logs.
- Use `subprocess` managers to own graceful stop and cleanup behavior.
- Preserve stdout/stderr redaction and output bounds.
- Use UTC internally and persist timezone information separately for scheduled work.
- Use FastAPI dependencies for authentication and authorization once those features exist.
- Use server-side sessions and synchronizer CSRF tokens for browser routes.
- Never mark destructive operations as successful without upstream evidence.

## Data and secret rules

- SQLite is the planned source of truth for application state.
- JSON is migration/seed compatibility, not the final operational authority.
- Use foreign keys and transactions for relational writes.
- Passwords use Argon2 or an equivalent memory-hard KDF.
- Apple passwords, Telegram tokens, SMTP credentials, and provider secrets are encrypted at rest.
- MFA codes are never persisted.
- Key and migration changes require backup and rollback tests.
- Do not log secret values or serialized settings.

## Frontend rules

- Continue to use Jinja2 templates unless the spec changes architecture.
- Use semantic HTML and accessible form labels.
- Every form action is associated with a visible, keyboard-operable control.
- State-changing forms require CSRF protection.
- Destructive controls must have explicit confirmation and warning copy.
- Do not expose password, token, cookie, or 2FA state in client-visible text unless it is intentionally non-secret status.
- Keep JS small and feature-specific.
- Responsive behavior must preserve keyboard and touch usability.
- PWA support must not cache private API responses or credentials.

## Testing rules

### Python tests

Run:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
```

Add focused pytest cases for behavior that is fixed or introduced:

- Route status and redirect behavior
- Authentication/session/CSRF behavior
- SQLite migration and corrupted-input behavior
- Subprocess command construction and cancellation
- Config encryption and secret redaction
- Process-lock and overlapping-run behavior

Mock Apple, Telegram, HTTP, and subprocess external behavior in unit/API tests.

### Playwright tests

Run:

```powershell
npm install
npx playwright install chromium
npm run test:ui
```

Use the existing mocked API approach. Add Axe and visual checks only for UI behavior changed by a feature.

For visual baselines:

```powershell
npm run test:ui:update
```

Update baselines only after intentional UI changes.

### Release confidence

Before declaring a feature complete, run the smallest relevant suite, then increase scope only if:

- Shared code changed
- Authentication or security behavior changed
- Configuration migration changed
- Subprocess/process control changed
- Container packaging changed
- Release workflows changed

For a container or release change, validate the relevant Docker Compose build/start path and health behavior.

## Security quality gates

Use the private tech-debt plan as the implementation source of truth:

- Ruff for Python linting
- Mypy or Pylance for type checking
- Bandit for Python SAST
- Semgrep OSS for source-pattern SAST
- pip-audit and npm audit for dependency SCA
- OWASP Dependency-Check for periodic cross-ecosystem checks
- Trivy for filesystem, image, secret, and misconfiguration scanning
- Hadolint and Checkov or equivalent OSS checks for Docker/Compose
- Gitleaks for secrets
- OWASP ZAP for passive and authenticated DAST
- Syft for CycloneDX/SPDX SBOM generation

Release blockers:

- Critical/High exploitable findings
- Secrets in source or logs
- Anonymous access to authenticated routes
- Missing CSRF or origin protection
- Destructive actions without warning/confirmation/dry-run constraints
- Unpinned or unverifiable container dependencies

Any accepted finding must contain rationale, owner, and expiry. Broad suppressions are not acceptable.

## README maintenance

Update `README.md` only for directly affected behavior:

- Setup requirements
- Environment variables
- Ports and exposure
- Authentication/first-login behavior
- Docker operations
- Backup/restore behavior
- Test commands
- Troubleshooting

Do not expose private roadmap details in public documentation.

## Pull requests

Use `.github/PULL_REQUEST_TEMPLATE.md`.

Before completion, report:

- Behavior changed
- Tests run and results
- Security or destructive-operation effects
- Documentation updated
- Any not-run validation

## Commits

Do not commit unless explicitly requested.

When a commit is requested:

- Use a concise, descriptive commit message
- Add the Copilot co-author trailer
- Verify that private roadmap files remain ignored
- Commit only the requested and directly related files
