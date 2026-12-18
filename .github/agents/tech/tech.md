# Technical specification

## Runtime

- Python 3.12
- FastAPI
- Jinja2
- SQLite
- Uvicorn
- Docker/Docker Compose
- Existing `icloudpd` subprocess
- Playwright and Axe for browser testing

## Architecture boundaries

- Routes remain in `app/main.py` until a module boundary becomes justified.
- Process behavior belongs in `*_runner.py`.
- Settings and migration belong in `config_store.py`.
- Notification provider implementations should be isolated behind a provider interface.
- Run history and authentication state belong in SQLite.
- UI code may stay server-rendered for the initial implementation.

## Implementation rules

- Typed dataclasses and explicit models are preferred.
- SQLite migrations must be transactional and idempotent.
- Subprocess command construction is tested before process startup.
- Process locks prevent overlapping account/library/destination runs.
- Logs and run output are bounded and redacted.
- Docker configuration is loopback-only by default.
