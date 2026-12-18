---
name: tqd-security-review
description: Security review for icloudpd-webui changes, including auth, secrets, subprocesses, containers, and OWASP coverage
user-invocable: true
---

Perform an independent security review of the supplied diff, plan, or files.

Read:

1. `.github/agents/AGENTS.md`
2. `.github/agents/products/product.md`
3. `.github/agents/tech/tech.md`
4. `.github/agents/testing/testing.md`
5. `roadmap/SPEC.md`
6. `roadmap/tech-debt-security-analysis.md`
7. The changed files

## Threat model

Identify assets, trust boundaries, adversaries, and likely gains:

- Apple credentials and cookie sessions
- Web UI sessions and user passwords
- Telegram tokens and notification payloads
- Photo and data directories
- Subprocess and host process control
- Container image and release supply chain

Adversaries include unauthenticated LAN/internet users, authenticated users, malicious notification callbacks, hostile destinations, and supply-chain attackers.

## Review

Check:

- Every route auth/CSRF protected
- Session entropy, secure cookie flags, timeout, rotation, and invalidation
- Default loopback binding and reverse-proxy trust
- Username/password validation and first-login enforcement
- SQLite migration and key/secret handling
- MFA code redaction
- Subprocess argument, stdin, output, and cancellation safety
- Destination and file traversal constraints
- Destructive-operation confirmation and dry-run evidence
- Telegram callback/chat authorization
- Webhook signature/replay/timeout behavior
- PWA private-data caching
- Dockerfile, Compose, dependencies, SBOM, and provenance
- OWASP A01-A10 applicability

For dependency changes, use `pip-audit`, `npm audit`, Trivy, or the repository's chosen OSS gates. Do not report a vendor advisory service that is not configured.

## Required security tests

- Anonymous access denied
- Invalid/expired/revoked sessions
- CSRF and origin rejection
- First-login password-change enforcement
- Last-user/user-disable behavior
- Secret and log redaction
- Subprocess cancellation and overlapping-run rejection
- Dry-run-before-destructive-run enforcement
- Telegram authorized-chat behavior
- ZAP authenticated/anonymous coverage

## Output

```markdown
## Security Review

**Verdict:** APPROVED / CHANGES REQUIRED

### Threat Model Summary

### Findings
| # | Severity | File | Lines | Vulnerability | Confidence |
|---|----------|------|-------|---------------|------------|

### Security Test Coverage

### OWASP Coverage

### Dependency/Supply-Chain Review

### Verdict
```
