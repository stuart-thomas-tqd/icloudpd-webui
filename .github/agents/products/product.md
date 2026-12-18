# Product specification

## Fixed constants

- Default username: `admin`
- First-login password: `SelfDestructsOnFirstUse`
- Session idle timeout: 8 hours
- Default Web UI port: `8080`
- Default bind: loopback
- Authorization model: all-or-nothing
- Database: SQLite
- Default sync mode: copy/download

## Cross-feature locks

- Every first-login password must be changed before normal access.
- Every additional authenticated user has all application permissions.
- No user role or permission matrix is added unless the approved specification changes.
- Existing JSON settings migrate into SQLite once.
- Apple credentials, MFA codes, and provider secrets are never exposed in URLs or logs.
- Destructive operations require explicit opt-in, warnings, confirmation, and dry-run constraints.
- Multi-account support uses separate subprocesses and schedules.
- Notification provider sequence: Telegram, ntfy, Discord/Slack, signed webhooks, SMTP, then additional providers.
- Mobile delivery is a responsive UI plus PWA.

## Public behavior

Use the README for setup and operational behavior. Keep private implementation details in `roadmap/`.
