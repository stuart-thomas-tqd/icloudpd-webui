# Plan: notification-background-worker - Durable background Telegram and auth notifications

## 1. Problem

Telegram periodic reports and auth-required alerts are currently triggered from an `asyncio` loop owned by `app.main`. The loop starts with the FastAPI lifespan and is not a browser session, but it is in-process, restart-sensitive, coupled to route/module globals, and only checks auth as part of periodic reporting. Auth notifications can therefore be delayed or lost when auth state changes outside the reporting tick, and retry/restart behavior is not durable.

The desired result is that the application container owns a background notification worker independently of any open browser page. The worker schedules Telegram status reports, observes auth-state transitions, sends auth alerts, retries delivery safely, and survives process/container restarts.

## 2. Scope

### In scope

- Replace `main.py`'s `_periodic_reports_loop()` with a dedicated notification/background worker.
- Run Telegram periodic reports and auth-required checks on the FastAPI application lifespan.
- Add provider-neutral event types for auth-required, auth-recovered, sync notification, and config-changed events.
- Persist scheduling and delivery state in a dedicated JSON notification-state file until SQLite settings migration is implemented.
- Keep Telegram credentials and application settings in `ConfigStore`; notification state must not become a credential or settings authority.
- Preserve JSON atomic-write and encrypted-secret behavior; do not introduce a second credential store or independent settings database.
- Preserve Telegram as the first provider and the existing settings/credentials model.
- Use user-configured timezone scheduling with UTC persisted next-run times. The default timezone is `UTC`.
- Auth probes run hourly when sync and auth processes are idle, even when periodic Telegram reports are disabled.
- Add bounded delivery retry and 24-hour delivery history.
- Defer manual replay UI and side-effecting replay endpoints until Web UI authentication and CSRF are implemented. Implement only an internal replay-ready service contract, not a route or public action.
- Add quiet-hour/repeat suppression for auth alerts.
- Ensure auth alerts are triggered on state transition rather than only by polling.
- Add operator-visible delivery status to existing dashboard/settings surfaces only where tests already cover them.
- Update private notification phases and public README behavior.
- Add container restart and worker lifecycle tests.

### Out of scope

- ntfy, Discord/Slack, signed webhooks, SMTP, or additional providers.
- Two-way Telegram bot commands.
- Multi-account scheduling.
- PWA/service-worker notification delivery.
- Browser push notifications.
- Moving sync or auth subprocess management into a separate OS process.
- Implementing the remaining SQLite migration and auth/session database in this ticket.
- Unrelated changes to sync scheduling or destructive operations.

### Affected areas

- `app/main.py`: lifespan ownership and auth/sync integration.
- `app/auth_runner.py`: notify auth-state transitions.
- `app/telegram_bot.py`: delivery implementation and redaction.
- `app/config_store.py`: settings and Telegram credential compatibility.
- New `app/notification_worker.py`: worker lifecycle, scheduling, retries, event/delivery state.
- `/config/notification_state.json`: dedicated notification scheduling, event, and delivery state.
- No new notification database or settings migration module in this ticket.
- `tests/test_main.py`, `tests/test_auth_runner.py`, `tests/test_telegram_bot.py`, and new notification-worker tests.
- `roadmap/phase-03-operations.md`, `roadmap/phase-06-notifications.md`, `roadmap/SPEC.md`, and `README.md`.

## 3. Approach and Alternatives

### Recommended approach

Use a single application-owned background worker thread/task with scheduling and delivery state in a dedicated notification-state JSON file. Credentials and application settings remain in `ConfigStore`. This is a JSON-compatible, migration-compatible slice because SQLite is not yet implemented.

The worker has two responsibilities:

1. Scheduled reports: calculate the next UTC due time from persisted local timezone and interval, emit a report event, and update the next-run time in one atomic notification-state JSON write.
2. Event delivery: consume notification events, select enabled providers, and atomically persist independent delivery attempts. Telegram delivery is retried with bounded exponential backoff.

Scheduled and delivery state must use atomic temp-file-plus-rename writes to `/config/notification_state.json` and be forward-compatible with the future SQLite migration. Telegram credentials and application settings remain in `ConfigStore`. Notification state must not become a source of truth for credentials or application settings.

Auth state transitions remain owned by `AuthManager`. They emit a provider-neutral auth event when state changes to `auth_required`, `awaiting_2fa`, or `ok` after failure. Independently of periodic reports, the worker performs an auth-only probe hourly while both sync and auth processes are idle. The notification worker accepts events without performing HTTP work in the route or subprocess thread.

No notification SQLite migration is added in this ticket. Existing JSON settings remain the authority until the repository-wide SQLite migration ticket completes. A future SQLite migration must import notification schedules and delivery state once, back up the JSON source, and mark migration complete transactionally.

### Alternative considered

**Keep the in-process `asyncio` loop only.** Rejected as the root fix: it remains lost on restart, has weak durable scheduling, is harder to test independently, and does not provide delivery history or retry state.

**Add APScheduler or Celery/RQ.** Rejected for the initial vertical slice: it adds a dependency, broker/process, or schema footprint that is disproportionate for one container and no current multi-replica requirement.

**A separate OS service/container.** Rejected: it would require shared IPC/state and credential access, duplicate auth/subprocess ownership, and complicate container startup. The first slice remains one container-owned worker.

### Restart/recovery behavior

- Missed reports are not replayed by sending a burst of old reports. The worker calculates a new future due time after startup.
- Pending events and failed deliveries survive restart only when state has been atomically written before external delivery starts.
- Only one worker instance is active per container.
- Stale `processing` delivery entries are returned to `pending` after a 15-minute lease expires.
- Delivery is attempted at most 3 times per event, with a 30-second initial retry and exponential backoff capped at 3600 seconds.
- Telegram HTTP 429 responses honor a valid `Retry-After` value when it does not exceed 3600 seconds; otherwise use the normal capped backoff.
- Delivery history entries are retained for 24 hours, with expired entries removed during state maintenance.
- A crash after Telegram returns success but before JSON state is committed can duplicate delivery because Telegram `sendMessage` has no application-supplied idempotency key. The implementation must mark delivery success atomically after success is observed and document this at-least-once limitation.

### Concurrency and overlap

- The worker does not start an auth or sync subprocess when sync is running.
- Auth checks initiated by the worker and UI share the existing `AuthManager` lock.
- A worker-triggered auth check uses the same process cancellation/lock rules as the UI.
- Periodic reports read status but do not start duplicate sync runs.
- A delivery lock prevents duplicate workers from claiming the same delivery.

### Auth/CSRF/session implications

- Notification worker HTTP calls require no browser session or CSRF token.
- No manual replay endpoint is implemented in this ticket. If later added, it must be authenticated and CSRF/origin-protected.
- No Apple password, Telegram bot token, MFA code, or Telegram authorization payload is logged or returned through status APIs.
- Two-way Telegram commands remain out of scope.

### Security/data-loss implications

- Telegram secrets stay server-side and use the existing encrypted settings mechanism.
- Telegram bot token is never included in event text or delivery history.
- Notification JSON state contains event type, severity, timestamp, redacted summary, attempt count, lease timestamp, and delivery result—not credentials or MFA codes.
- Corrupt or partially updated notification JSON must produce an explicit degraded notification state and must not change or replace `ConfigStore` settings.
- Manual replay remains deferred until authentication and CSRF are implemented.

## 4. Declared Constants and Ownership

### Product

- Status report interval remains configurable from 1 to 168 hours.
- Auth-only probes run hourly when idle.
- Scheduling timezone is user-configurable and defaults to `UTC`.
- Auth-required and 2FA states suppress repeats until state changes or a valid recovery window elapses.
- Telegram remains provider number one.
- Delivery is asynchronous and independently retryable.
- Delivery attempts are capped at 3; history expires after 24 hours.
- Processing lease expires after 15 minutes.
- Browser availability does not control scheduling.

Update `roadmap/SPEC.md`, `roadmap/phase-03-operations.md`, `roadmap/phase-06-notifications.md`, and `roadmap/roadmap.md` as applicable.

### Technical

- UTC internally; persist timezone and next-due time separately.
- Dedicated `/config/notification_state.json` state is the notification schedule/event/delivery authority in this slice.
- `ConfigStore` remains the authority for application settings and Telegram credentials.
- The background worker uses bounded retries and leases.
- Worker lifecycle belongs in `app/notification_worker.py`.
- Auth-state transition ownership belongs in `app/auth_runner.py`.
- Telegram HTTP behavior remains isolated in `app/telegram_bot.py`.
- Notification state shapes are forward-compatible with a future one-time SQLite migration.
- Uvicorn lifespan starts/stops the worker; HTTP routes remain thin.

### Tests

- Update `.github/agents/testing/testing.md` only if test ownership or commands change.
- Python unit/API tests own worker scheduling, retries, state migration, and auth transitions.
- Playwright tests cover only status/history UI if added.

### Public behavior

Update `README.md` to state that Telegram reports and auth alerts continue while the browser is closed, but require the container to remain running.

## 5. Dependency and Security Impact

No external scheduler dependency or SQLite notification schema is required for the first slice. The implementation uses `asyncio`, existing `httpx`, existing `ConfigStore` JSON writes, and a dedicated notification-state JSON file.

Document JSON notification-state shape and the future one-time SQLite migration before implementation. Run existing security gates applicable to the shared code:

- `python -m pip install -r requirements-dev.txt`
- `python -m pytest`
- `python -m pip_audit -r requirements.txt` if pip-audit is installed
- `bandit -r app`
- `trivy fs .` when available

Do not add external dependencies or notification databases unless bounded asyncio tasks prove insufficient. If a dependency is proposed later, it must be pinned and checked before implementation.

## 6. Test Cases

Named tests and target files:

1. `test_worker_runs_without_http_requests`
   - Input: container lifespan starts with Telegram reports enabled.
   - Expected: worker starts and report is due without opening a browser.
   - File: `tests/test_notification_worker.py`

2. `test_worker_restart_persists_next_due_time`
   - Input: persisted due time and interval; worker starts again.
   - Expected: no burst of missed reports; new future due time is calculated.
   - File: `tests/test_notification_worker.py`

3. `test_auth_required_event_sent_once_per_transition`
   - Input: repeated `auth_required` status updates.
   - Expected: one event/delivery until state changes.
   - File: `tests/test_notification_worker.py`, `tests/test_auth_runner.py`

4. `test_auth_recovery_event_is_scheduled`
   - Input: auth state changes from `auth_required` to `ok`.
   - Expected: recovery event clears repeat suppression and is delivered.
   - File: `tests/test_notification_worker.py`

5. `test_delivery_retry_is_bounded_and_redacted`
   - Input: Telegram mock returns timeout twice then success.
   - Expected: final success, bounded attempts, no token/secret in result/log.
   - File: `tests/test_notification_worker.py`

6. `test_delivery_success_is_persisted_once`
   - Input: a completed delivery is loaded again after restart.
   - Expected: no pending retry remains and the worker does not enqueue another attempt.
   - File: `tests/test_notification_worker.py`

7. `test_failed_delivery_stays_retryable`
   - Input: one failed Telegram delivery.
   - Expected: the bounded retry schedule creates one pending attempt at a time and preserves the original event ID.
   - File: `tests/test_notification_worker.py`

8. `test_stale_processing_delivery_is_released`
   - Input: delivery lease exceeds expiry.
   - Expected: entry returns to pending and is retried once after the 15-minute lease expires.
   - File: `tests/test_notification_worker.py`

9. `test_worker_skips_auth_check_during_sync`
   - Input: `sync_mgr.status()` reports running.
   - Expected: auth check is skipped and retried at next worker tick.
   - File: `tests/test_notification_worker.py`

10. `test_worker_missing_credentials_is_noop`
    - Input: missing bot token or chat ID.
    - Expected: no HTTP call, explicit degraded delivery state.
    - File: `tests/test_telegram_bot.py`

11. `test_lifespan_stops_worker_cleanly`
    - Input: running worker and lifespan shutdown.
    - Expected: worker task cancelled, pending asyncio operations awaited, no orphaned task.
    - File: `tests/test_main.py`

12. `test_notification_state_is_backward_compatible`
    - Input: missing notification state, legacy notification fields in settings JSON, and repeated load/save.
    - Expected: safe notification defaults are created in the dedicated state file, existing Telegram settings remain intact, and no duplicate credential source is introduced.
    - File: `tests/test_config_store.py`, `tests/test_notification_worker.py`

13. `test_timezone_and_interval_due_calculation`
    - Input: timezone and interval boundary values.
    - Expected: UTC persisted next-due time and correct local interval.
    - File: `tests/test_notification_worker.py`

14. `test_hourly_auth_probe_runs_without_periodic_reports`
    - Input: idle sync/auth state, reports disabled, and one completed hourly interval.
    - Expected: the worker runs `--auth-only` once and persists the resulting auth event.
    - File: `tests/test_notification_worker.py`

15. `test_replay_contract_has_no_public_route`
    - Input: replay-capable service call and application route table.
    - Expected: service contract exists for future authentication work; no replay HTTP route is exposed.
    - File: `tests/test_notification_worker.py`, `tests/test_main.py`

All external Telegram, subprocess, and HTTP behavior is mocked. Red-team cases include restart mid-delivery, corrupt notification JSON, invalid interval, missing credentials, Telegram 429/5xx/timeout, repeated auth events, sync/auth overlap, and retry-attempt exhaustion.

## 7. Implementation Steps

### Slice 1: Worker foundation and lifecycle

1. Add failing tests `test_worker_runs_without_http_requests`, `test_lifespan_stops_worker_cleanly`, and `test_notification_state_is_backward_compatible`.
2. Run:
   `python -m pytest tests/test_notification_worker.py tests/test_main.py -k "worker or lifespan"`
   and observe RED.
3. Add notification state types and atomic read/write methods for `/config/notification_state.json`, plus the worker lifecycle task.
4. Add unit tests for state persistence, lease expiry, corrupted state, and missing/legacy notification-state handling.
5. Run the focused slice and then `python -m pytest tests/test_notification_worker.py tests/test_main.py`.

**Branch:** `feature/notification-background-worker-worker-foundation`
**Parent:** `main`
**PR target:** `main`

### Slice 2: Durable scheduled reports

1. Add failing scheduled-report and restart tests.
2. Run:
   `python -m pytest tests/test_notification_worker.py -k "scheduled or restart or timezone"`
   and observe RED.
3. Extract periodic scheduling from `_periodic_reports_loop()` into the worker.
4. Persist next-due time and consume no report while sync is running.
5. Run the focused slice and relevant main/config tests.

**Branch:** `feature/notification-background-worker-scheduled-reports`
**Parent:** `feature/notification-background-worker-worker-foundation`
**PR target:** immediate parent branch

### Slice 3: Auth transition events

1. Add failing auth-transition/recovery tests.
2. Run:
   `python -m pytest tests/test_notification_worker.py tests/test_auth_runner.py -k "auth"`
   and observe RED.
3. Emit auth events from `AuthManager` state transitions; remove repeat auth polling from the periodic loop.
4. Add repeat suppression and sync-overlap guards.
5. Run auth, worker, and main suites.

**Branch:** `feature/notification-background-worker-auth-alerts`
**Parent:** `feature/notification-background-worker-scheduled-reports`
**PR target:** immediate parent branch

### Slice 4: Durable delivery retry and delivery status

1. Add failing Telegram retry, stale lease, restart, and redaction tests.
2. Run:
   `python -m pytest tests/test_notification_worker.py tests/test_telegram_bot.py -k "delivery or retry or redacted"`
   and observe RED.
3. Implement event/delivery state in `/config/notification_state.json`, bounded backoff, and redacted delivery status.
4. Integrate existing Telegram send/status-report formatting.
5. Run full Python suite and relevant UI checks if status surfaces change.

**Branch:** `feature/notification-background-worker-delivery`
**Parent:** `feature/notification-background-worker-auth-alerts`
**PR target:** immediate parent branch

Every slice must update only directly affected docs/spec/phase content and remain independently green.

## 8. Documentation Updates

- `README.md`: state that periodic reports and auth alerts work while the browser is closed; the container must remain running.
- `README.md`: document restart/recovery behavior, the hourly auth probe, 24-hour delivery history, and that missed intervals are recalculated rather than replayed.
- `roadmap/SPEC.md`: clarify notification worker, schedule persistence, delivery retries, and redaction rules.
- `roadmap/phase-03-operations.md`: record implementation status and test evidence.
- `roadmap/phase-06-notifications.md`: define Telegram-only event/delivery baseline for this slice.
- Private roadmap only; do not expose implementation details in public setup documentation beyond user-operable behavior.

## 9. Verification Gates

- Smallest focused command for each slice:
  - `python -m pytest tests/test_notification_worker.py tests/test_main.py tests/test_auth_runner.py tests/test_telegram_bot.py`
- Full Python suite:
  - `python -m pip install -r requirements-dev.txt`
  - `python -m pytest`
- UI suite only if a history/status control is added:
  - `npm run test:ui`
- Container restart proof:
  - Build/start Compose, enable reports, close browser, verify reports and auth alert delivery, restart container, verify pending delivery is not lost and document any unavoidable narrow crash-window duplicate.
- Security:
  - `bandit -r app`
  - `python -m pip_audit -r requirements.txt`
  - `trivy fs .`
- Repository route/docs:
  - Confirm private roadmap files remain ignored.
  - Confirm no bot token, Apple password, 2FA code, or secret appears in logs/tests/API results.

## 10. Confidence

**Confidence: MEDIUM**

Remaining design gates:

- Notification state uses `/config/notification_state.json` and remains forward-compatible with one future SQLite migration.
- Auth state transitions and hourly auth-only probes are implemented by `AuthManager`/the worker without overlapping sync.
- Missed reports are recalculated after downtime; they are not replayed.
- Default timezone is `UTC`; user timezone changes are persisted and next-run times remain UTC.
- Retry constants are fixed: 3 attempts, 30-second initial backoff, 3600-second cap, 15-minute lease, 24-hour history.
- Manual replay remains deferred until authentication and CSRF; only the internal replay-ready contract is implemented.
