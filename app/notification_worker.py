import asyncio
import json
import os
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Awaitable, Callable, Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DEFAULT_NOTIFICATION_STATE_PATH = Path(
    os.getenv("NOTIFICATION_STATE_PATH", "/config/notification_state.json")
)


class NotificationDeliveryError(Exception):
    def __init__(
        self,
        message: str,
        *,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class NotificationStateDegradedError(RuntimeError):
    pass


@dataclass
class NotificationState:
    schema_version: int = 1
    timezone: str = "UTC"
    next_report_due_at: str | None = None
    next_auth_probe_at: str | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    deliveries: list[dict[str, Any]] = field(default_factory=list)
    degraded: bool = False


class NotificationStateStore:
    def __init__(self, path: Path = DEFAULT_NOTIFICATION_STATE_PATH) -> None:
        self.path = path
        self._lock = threading.RLock()

    def ensure_initialized(self) -> NotificationState:
        state = self.load()
        if not state.degraded and not self.path.exists():
            self.save(state)
        return state

    def load(self) -> NotificationState:
        if not self.path.exists():
            return NotificationState()

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("Notification state root must be a JSON object.")
            return NotificationState(
                schema_version=int(raw.get("schema_version", 1)),
                timezone=str(raw.get("timezone", "UTC")).strip() or "UTC",
                next_report_due_at=raw.get("next_report_due_at"),
                next_auth_probe_at=raw.get("next_auth_probe_at"),
                events=raw.get("events", []) if isinstance(raw.get("events", []), list) else [],
                deliveries=(
                    raw.get("deliveries", [])
                    if isinstance(raw.get("deliveries", []), list)
                    else []
                ),
                degraded=bool(raw.get("degraded", False)),
            )
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            if self.path.exists():
                existing_backups = list(
                    self.path.parent.glob(f"{self.path.stem}.corrupt-*.json")
                )
                if not existing_backups:
                    backup = self.path.with_name(
                        f"{self.path.stem}.corrupt-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}.json"
                    )
                    try:
                        backup.write_bytes(self.path.read_bytes())
                    except OSError:
                        pass
            return NotificationState(degraded=True)

    def save(self, state: NotificationState) -> None:
        with self._lock:
            if state.degraded:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.path.with_suffix(".tmp")
            tmp_path.write_text(json.dumps(asdict(state), indent=2), encoding="utf-8")
            os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, self.path)

    def set_timezone(self, timezone_name: str) -> NotificationState:
        with self._lock:
            state = self.load()
            if state.degraded:
                raise NotificationStateDegradedError(
                    "Notification state is degraded."
                )
            try:
                ZoneInfo(timezone_name)
            except ZoneInfoNotFoundError:
                timezone_name = "UTC"
            state.timezone = timezone_name
            self.save(state)
            return state

    def prune_expired_history(self, *, now: datetime) -> int:
        with self._lock:
            state = self.load()
            if state.degraded:
                return 0
            cutoff = now.astimezone(timezone.utc) - timedelta(hours=24)
            event_count = len(state.events)
            delivery_count = len(state.deliveries)
            state.events = [
                item
                for item in state.events
                if self._timestamp_after(item.get("timestamp"), cutoff)
            ]
            state.deliveries = [
                item
                for item in state.deliveries
                if self._timestamp_after(item.get("timestamp"), cutoff)
            ]
            pruned = (event_count - len(state.events)) + (
                delivery_count - len(state.deliveries)
            )
            if pruned:
                self.save(state)
            return pruned

    def record_event(
        self,
        *,
        event_type: str,
        severity: str,
        summary: str,
    ) -> dict[str, Any]:
        with self._lock:
            state = self.load()
            if state.degraded:
                raise NotificationStateDegradedError(
                    "Notification state is degraded."
                )
            event = {
                "event_id": uuid.uuid4().hex,
                "event_type": event_type,
                "severity": severity,
                "summary": summary,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            state.events.append(event)
            cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
            state.events = [
                item
                for item in state.events
                if self._timestamp_after(item.get("timestamp"), cutoff)
            ]
            state.deliveries = [
                item
                for item in state.deliveries
                if self._timestamp_after(item.get("timestamp"), cutoff)
            ]
            self.save(state)
            return event

    def queue_delivery(
        self,
        *,
        event_id: str,
        provider: str,
        payload: str,
    ) -> dict[str, Any]:
        del payload
        with self._lock:
            state = self.load()
            if state.degraded:
                raise NotificationStateDegradedError(
                    "Notification state is degraded."
                )
            delivery = {
                "delivery_id": uuid.uuid4().hex,
                "event_id": event_id,
                "provider": provider,
                "status": "pending",
                "attempts": 0,
                "lease_until": None,
                "next_attempt_at": datetime.now(timezone.utc).isoformat(),
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "result": None,
            }
            state.deliveries.append(delivery)
            self.save(state)
            return delivery

    def release_stale_deliveries(self, *, now: datetime) -> int:
        with self._lock:
            state = self.load()
            released = 0
            utc_now = now.astimezone(timezone.utc)
            for delivery in state.deliveries:
                if delivery.get("status") != "processing":
                    continue
                lease_until = delivery.get("lease_until")
                if not isinstance(lease_until, str):
                    continue
                try:
                    lease = datetime.fromisoformat(lease_until)
                    if lease.tzinfo is None:
                        lease = lease.replace(tzinfo=timezone.utc)
                    if lease.astimezone(timezone.utc) <= utc_now:
                        delivery["status"] = "pending"
                        delivery["lease_until"] = None
                        released += 1
                except (TypeError, ValueError):
                    continue
            if released:
                self.save(state)
            return released

    @staticmethod
    def _timestamp_after(value: Any, cutoff: datetime) -> bool:
        if not isinstance(value, str):
            return True
        try:
            timestamp = datetime.fromisoformat(value)
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            return timestamp.astimezone(timezone.utc) >= cutoff
        except (TypeError, ValueError):
            return True


class NotificationWorker:
    def __init__(self, state_store: NotificationStateStore) -> None:
        self.state_store = state_store
        self._task: asyncio.Task[None] | None = None
        self._report_callback: Callable[[], Awaitable[timedelta | None]] | None = None
        self._auth_probe_callback: Callable[[], Awaitable[bool]] | None = None
        self._delivery_callback: Callable[[dict[str, Any]], Awaitable[bool]] | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def _run(self) -> None:
        try:
            while True:
                await asyncio.sleep(60)
                state = self.state_store.ensure_initialized()
                now = datetime.now(timezone.utc)
                self.state_store.prune_expired_history(now=now)
                await self.run_auth_probe_if_due(now=now)
                if self._delivery_callback is not None:
                    await self.deliver_pending(
                        self._delivery_callback,
                        apply_backoff=True,
                    )
                due_at = self._parse_due(state.next_report_due_at)
                if due_at is not None and due_at > now:
                    continue
                if self._report_callback is not None:
                    interval = await self._report_callback()
                    if interval is not None:
                        await self.schedule_next_report(
                            now=now,
                            interval=interval,
                        )
                        continue
                await self.schedule_next_report(now=now, interval_hours=1)
        except asyncio.CancelledError:
            raise

    @staticmethod
    def _parse_due(value: str | None) -> datetime | None:
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except (TypeError, ValueError):
            return None

    def set_report_callback(
        self,
        callback: Callable[[], Awaitable[timedelta | None]],
    ) -> None:
        self._report_callback = callback

    def set_auth_probe_callback(
        self,
        callback: Callable[[], Awaitable[bool]],
    ) -> None:
        self._auth_probe_callback = callback

    async def run_auth_probe_if_due(self, *, now: datetime) -> bool:
        state = self.state_store.ensure_initialized()
        due_at = self._parse_due(state.next_auth_probe_at)
        utc_now = now.astimezone(timezone.utc)
        if due_at is not None and due_at > utc_now:
            return False
        if self._auth_probe_callback is None:
            next_due = utc_now + timedelta(hours=1)
            state.next_auth_probe_at = next_due.isoformat()
            self.state_store.save(state)
            return False
        probe_ran = await self._auth_probe_callback()
        next_due = utc_now + timedelta(
            hours=1 if probe_ran else 0,
            minutes=0 if probe_ran else 5,
        )
        state = self.state_store.load()
        state.next_auth_probe_at = next_due.isoformat()
        self.state_store.save(state)
        return probe_ran

    def set_delivery_callback(
        self,
        callback: Callable[[dict[str, Any]], Awaitable[bool]],
    ) -> None:
        self._delivery_callback = callback

    async def deliver_pending(
        self,
        sender: Callable[[dict[str, Any]], Awaitable[bool]],
        *,
        apply_backoff: bool = True,
    ) -> None:
        now = datetime.now(timezone.utc)
        self.state_store.release_stale_deliveries(now=now)
        state = self.state_store.load()
        changed = False
        for delivery in state.deliveries:
            if delivery.get("status") not in {"pending", "retry"}:
                continue
            next_attempt_at = self._parse_due(delivery.get("next_attempt_at"))
            if apply_backoff and next_attempt_at is not None and next_attempt_at > now:
                continue
            delivery["status"] = "processing"
            delivery["lease_until"] = (
                now + timedelta(minutes=15)
            ).isoformat()
            delivery["attempts"] = int(delivery.get("attempts", 0))
            changed = True
            attempt_count = 3 - delivery["attempts"] if not apply_backoff else 1
            for _ in range(attempt_count):
                delivery["attempts"] += 1
                retry_after_seconds: int | None = None
                try:
                    delivered = await sender(delivery)
                except NotificationDeliveryError as exc:
                    delivered = False
                    retry_after_seconds = exc.retry_after_seconds
                except (RuntimeError, TimeoutError, OSError):
                    delivered = False
                if delivered:
                    delivery["status"] = "success"
                    delivery["result"] = "Delivered"
                    break
                delivery["status"] = "retry"
                delivery["result"] = "Delivery failed; retry pending"
                if delivery["attempts"] >= 3:
                    delivery["status"] = "dead_letter"
                    delivery["result"] = "Delivery failed after bounded retries"
                    break
                if apply_backoff:
                    if (
                        retry_after_seconds is not None
                        and 0 < retry_after_seconds <= 3600
                    ):
                        delay_seconds = retry_after_seconds
                    else:
                        delay_seconds = min(
                            3600,
                            30 * (2 ** (delivery["attempts"] - 1)),
                        )
                    delivery["next_attempt_at"] = (
                        now + timedelta(seconds=delay_seconds)
                    ).isoformat()
            delivery["lease_until"] = None
        if changed:
            self.state_store.save(state)

    async def start(self) -> None:
        if self.running:
            return
        self.state_store.ensure_initialized()
        self._task = asyncio.create_task(self._run())

    async def schedule_next_report(
        self,
        *,
        now: datetime,
        interval_hours: int = 1,
        interval: timedelta | None = None,
    ) -> datetime:
        utc_now = now.astimezone(timezone.utc)
        interval_delta = (
            interval
            if isinstance(interval, timedelta)
            else timedelta(hours=max(1, min(168, interval_hours)))
        )
        state = self.state_store.load()
        timezone_name = state.timezone if not state.degraded else "UTC"
        try:
            local_now = utc_now.astimezone(ZoneInfo(timezone_name))
        except (ZoneInfoNotFoundError, ValueError):
            local_now = utc_now.astimezone(timezone.utc)
            timezone_name = "UTC"
        due = (local_now + interval_delta).astimezone(timezone.utc)
        state.timezone = timezone_name
        state.next_report_due_at = due.isoformat()
        self.state_store.save(state)
        return due

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None
