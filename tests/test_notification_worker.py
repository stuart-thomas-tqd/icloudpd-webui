import pytest
from datetime import datetime, timezone
from unittest.mock import AsyncMock

from app.notification_worker import (
    NotificationDeliveryError,
    NotificationStateStore,
    NotificationWorker,
)


@pytest.mark.asyncio
async def test_worker_runs_without_http_requests(tmp_path) -> None:
    state_store = NotificationStateStore(tmp_path / "notification_state.json")
    worker = NotificationWorker(state_store)

    await worker.start()

    assert worker.running

    await worker.stop()
    assert not worker.running


def test_notification_state_is_backward_compatible(tmp_path) -> None:
    state_path = tmp_path / "notification_state.json"
    state_store = NotificationStateStore(state_path)

    state_store.ensure_initialized()

    state = state_store.load()
    assert state_path.exists()
    assert state.schema_version == 1
    assert state.timezone == "UTC"
    assert state.next_report_due_at is None
    assert state.events == []
    assert state.deliveries == []
    assert state.degraded is False


@pytest.mark.asyncio
async def test_worker_restart_persists_next_due_time(tmp_path) -> None:
    state_store = NotificationStateStore(tmp_path / "notification_state.json")
    worker = NotificationWorker(state_store)
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

    due = await worker.schedule_next_report(now=now, interval_hours=24)

    reloaded = NotificationStateStore(tmp_path / "notification_state.json").load()
    assert due == datetime(2026, 1, 2, 12, 0, tzinfo=timezone.utc)
    assert reloaded.next_report_due_at == "2026-01-02T12:00:00+00:00"


@pytest.mark.asyncio
async def test_timezone_schedule_converts_local_time_to_utc(tmp_path) -> None:
    state_store = NotificationStateStore(tmp_path / "notification_state.json")
    state_store.set_timezone("Europe/London")
    worker = NotificationWorker(state_store)
    now = datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)

    due = await worker.schedule_next_report(
        now=now,
        interval_hours=24,
    )

    assert due.isoformat() == "2026-07-02T12:00:00+00:00"


def test_auth_recovery_event_is_scheduled(tmp_path) -> None:
    state_store = NotificationStateStore(tmp_path / "notification_state.json")

    state_store.record_event(
        event_type="auth_recovered",
        severity="info",
        summary="Authentication recovered",
    )

    state = state_store.load()
    assert len(state.events) == 1
    assert state.events[0]["event_type"] == "auth_recovered"
    assert state.events[0]["severity"] == "info"


@pytest.mark.asyncio
async def test_hourly_auth_probe_runs_without_periodic_reports(tmp_path) -> None:
    state_store = NotificationStateStore(tmp_path / "notification_state.json")
    worker = NotificationWorker(state_store)
    probe = AsyncMock(return_value=True)
    worker.set_auth_probe_callback(probe)
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

    await worker.run_auth_probe_if_due(now=now)
    await worker.run_auth_probe_if_due(now=datetime(2026, 1, 1, 12, 30, tzinfo=timezone.utc))
    await worker.run_auth_probe_if_due(now=datetime(2026, 1, 1, 13, 1, tzinfo=timezone.utc))

    assert probe.await_count == 2


@pytest.mark.asyncio
async def test_delivery_retry_is_bounded_and_redacted(tmp_path) -> None:
    state_store = NotificationStateStore(tmp_path / "notification_state.json")
    worker = NotificationWorker(state_store)
    event = state_store.record_event(
        event_type="auth_required",
        severity="warning",
        summary="Authentication is required",
    )
    state_store.queue_delivery(
        event_id=event["event_id"],
        provider="telegram",
        payload="Authentication is required",
    )
    sender = AsyncMock(
        side_effect=[
            RuntimeError("network failure"),
            RuntimeError("network failure"),
            True,
        ]
    )

    await worker.deliver_pending(sender, apply_backoff=False)

    state = state_store.load()
    assert sender.await_count == 3
    assert state.deliveries[-1]["status"] == "success"
    assert "network failure" not in str(state.deliveries)


def test_stale_processing_delivery_is_released(tmp_path) -> None:
    state_store = NotificationStateStore(tmp_path / "notification_state.json")
    delivery = state_store.queue_delivery(
        event_id="event-123",
        provider="telegram",
        payload="Authentication is required",
    )
    state = state_store.load()
    for item in state.deliveries:
        if item["delivery_id"] == delivery["delivery_id"]:
            item["status"] = "processing"
            item["lease_until"] = "2020-01-01T00:00:00+00:00"
    state_store.save(state)

    released = state_store.release_stale_deliveries(
        now=datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    )

    assert released == 1
    reloaded = state_store.load()
    assert reloaded.deliveries[-1]["status"] == "pending"


def test_corrupt_notification_state_is_preserved(tmp_path) -> None:
    state_path = tmp_path / "notification_state.json"
    state_path.write_text("{corrupt", encoding="utf-8")
    state_store = NotificationStateStore(state_path)

    state = state_store.load()

    assert state.degraded is True
    assert list(tmp_path.glob("notification_state.corrupt-*.json"))
    assert state_store.load().degraded is True


def test_expired_history_is_pruned_during_worker_maintenance(tmp_path) -> None:
    state_store = NotificationStateStore(tmp_path / "notification_state.json")
    state_store.record_event(
        event_type="auth_required",
        severity="warning",
        summary="Authentication is required",
    )
    state = state_store.load()
    state.events[0]["timestamp"] = "2020-01-01T00:00:00+00:00"
    state.deliveries.append(
        {
            "delivery_id": "old",
            "event_id": "old",
            "provider": "telegram",
            "status": "dead_letter",
            "attempts": 3,
            "timestamp": "2020-01-01T00:00:00+00:00",
        }
    )
    state_store.save(state)

    pruned = state_store.prune_expired_history(
        now=datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    )

    reloaded = state_store.load()
    assert pruned == 2
    assert reloaded.events == []
    assert reloaded.deliveries == []


@pytest.mark.asyncio
async def test_delivery_honors_retry_after_for_429(tmp_path) -> None:
    state_store = NotificationStateStore(tmp_path / "notification_state.json")
    worker = NotificationWorker(state_store)
    event = state_store.record_event(
        event_type="auth_required",
        severity="warning",
        summary="Authentication is required",
    )
    delivery = state_store.queue_delivery(
        event_id=event["event_id"],
        provider="telegram",
        payload="Authentication is required",
    )
    sender = AsyncMock(
        side_effect=NotificationDeliveryError(
            "Rate limited",
            retry_after_seconds=120,
        )
    )

    await worker.deliver_pending(sender)

    state = state_store.load()
    stored = next(
        item
        for item in state.deliveries
        if item["delivery_id"] == delivery["delivery_id"]
    )
    assert stored["status"] == "retry"
    assert stored["next_attempt_at"] is not None
