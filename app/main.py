import os
import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta
from json import JSONDecodeError
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import httpx

from .auth_runner import AuthManager, AuthState
from .config_store import CONFIG_PATH, ConfigStore
from .notification_worker import (
    DEFAULT_NOTIFICATION_STATE_PATH,
    NotificationDeliveryError,
    NotificationStateDegradedError,
    NotificationStateStore,
    NotificationWorker,
)
from .sync_runner import SyncManager
from .telegram_bot import (
    discover_chat_id,
    send_auth_renewal_alert,
    send_status_report,
    send_telegram_message,
)

DEFAULT_COOKIE_DIR = os.getenv("ICLOUDPD_COOKIE_DIR", "/config")
DEFAULT_DATA_DIR = os.getenv("ICLOUD_DATA_DIR", "/data/icloud")

config_store = ConfigStore(CONFIG_PATH)
_startup_cfg = config_store.get()
try:
    _startup_auth_state = AuthState(_startup_cfg.auth_state)
except ValueError:
    _startup_auth_state = AuthState.UNKNOWN
auth_mgr = AuthManager(
    state=_startup_auth_state,
    last_message=_startup_cfg.auth_message,
)
auth_mgr.set_status_store(config_store.set_auth_status)
sync_mgr = SyncManager()
_last_auth_alert_state: str | None = None
notification_state_store = NotificationStateStore(DEFAULT_NOTIFICATION_STATE_PATH)
notification_worker = NotificationWorker(notification_state_store)


def _record_auth_transition(state: str, message: str) -> None:
    try:
        if state == "auth_required":
            event = notification_state_store.record_event(
                event_type="auth_required",
                severity="warning",
                summary="Authentication is required",
            )
            notification_state_store.queue_delivery(
                event_id=event["event_id"],
                provider="telegram",
                payload="Authentication is required",
            )
        elif state == "awaiting_2fa":
            event = notification_state_store.record_event(
                event_type="auth_required",
                severity="warning",
                summary="Two-factor authentication is waiting",
            )
            notification_state_store.queue_delivery(
                event_id=event["event_id"],
                provider="telegram",
                payload="Two-factor authentication is waiting",
            )
        elif state == "ok":
            event = notification_state_store.record_event(
                event_type="auth_recovered",
                severity="info",
                summary="Authentication recovered",
            )
            notification_state_store.queue_delivery(
                event_id=event["event_id"],
                provider="telegram",
                payload="Authentication recovered",
            )
    except NotificationStateDegradedError:
        return


auth_mgr.set_transition_store(_record_auth_transition)

app = FastAPI(title="icloudpd Web UI", version="0.1.0")

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


async def _send_periodic_report(cfg: Any) -> None:
    global _last_auth_alert_state
    auth_status = await asyncio.to_thread(
        auth_mgr.start_or_restart,
        cfg.icloud_username,
        cfg.icloud_password,
        DEFAULT_COOKIE_DIR,
    )
    status = _collect_status()
    auth_state = auth_status["state"]

    if auth_state == "ok":
        _last_auth_alert_state = None
        try:
            await send_status_report(
                cfg,
                auth_state=auth_state,
                photo_count=status["file_count"],
                sync_state=status["sync"]["state"],
            )
        except (RuntimeError, JSONDecodeError, httpx.HTTPError):
            pass
    elif auth_state in {"auth_required", "awaiting_2fa", "error"}:
        if _last_auth_alert_state != auth_state:
            try:
                await send_auth_renewal_alert(cfg, auth_status["message"])
                _last_auth_alert_state = auth_state
            except (RuntimeError, JSONDecodeError, httpx.HTTPError):
                pass


async def _notification_report_tick() -> timedelta | None:
    cfg = config_store.get()
    try:
        notification_state_store.set_timezone(cfg.notification_timezone)
    except NotificationStateDegradedError:
        return timedelta(minutes=5)
    if cfg.telegram_reports_enabled:
        if sync_mgr.status().get("running"):
            return timedelta(minutes=5)
        if auth_mgr.status().get("running"):
            return timedelta(minutes=5)
        await _send_periodic_report(cfg)
        return timedelta(hours=max(1, cfg.telegram_report_interval_hours))
    return timedelta(hours=1)


async def _notification_auth_probe_tick() -> bool:
    cfg = config_store.get()
    if sync_mgr.status().get("running"):
        return False
    if auth_mgr.status().get("running"):
        return False
    if not cfg.icloud_username or not cfg.icloud_password:
        return False
    await asyncio.to_thread(
        auth_mgr.start_or_restart,
        cfg.icloud_username,
        cfg.icloud_password,
        DEFAULT_COOKIE_DIR,
    )
    return True


async def _notification_delivery_tick(delivery: dict[str, Any]) -> bool:
    cfg = config_store.get()
    if not cfg.telegram_bot_token or not cfg.telegram_chat_id:
        return False
    state = notification_state_store.load()
    event_id = delivery.get("event_id")
    event = next(
        (
            item
            for item in state.events
            if item.get("event_id") == event_id
        ),
        None,
    )
    if event is None:
        return False
    text = f"iCloudPD: {event.get('summary', 'Notification')}"
    try:
        await send_telegram_message(cfg, text)
        return True
    except httpx.HTTPStatusError as exc:
        retry_after: int | None = None
        if exc.response.status_code == 429:
            value = exc.response.headers.get("Retry-After", "").strip()
            if value.isdigit():
                retry_after = max(0, min(3600, int(value)))
        raise NotificationDeliveryError(
            "Telegram delivery was rate limited or rejected.",
            retry_after_seconds=retry_after,
        ) from exc
    except (RuntimeError, JSONDecodeError, httpx.HTTPError):
        return False


@asynccontextmanager
async def lifespan(_: FastAPI):
    startup_cfg = config_store.get()
    if (
        startup_cfg.auto_resume_sync
        and startup_cfg.icloud_username
        and startup_cfg.icloud_password
    ):
        sync_mgr.resume_sync(
            username=startup_cfg.icloud_username,
            password=startup_cfg.icloud_password,
            data_dir=DEFAULT_DATA_DIR,
            cookie_dir=DEFAULT_COOKIE_DIR,
            until_found=startup_cfg.icloud_until_found,
            watch_interval=startup_cfg.icloud_watch_interval,
            auth_manager=auth_mgr,
        )
    notification_worker.set_report_callback(_notification_report_tick)
    notification_worker.set_auth_probe_callback(_notification_auth_probe_tick)
    notification_worker.set_delivery_callback(_notification_delivery_tick)
    await notification_worker.start()
    try:
        yield
    finally:
        await notification_worker.stop()


app.router.lifespan_context = lifespan


def _active_output(auth_status: dict[str, Any], sync_status: dict[str, Any]) -> dict[str, Any]:
    sync_active = (
        sync_status.get("running")
        or sync_status.get("state") != "idle"
        or sync_status.get("last_line_at") is not None
    )
    if sync_active:
        return {
            "source": "sync",
            "lines": sync_status.get("recent_output", []),
        }
    return {
        "source": "auth",
        "lines": auth_status.get("recent_output", []),
    }


def _collect_status() -> dict[str, Any]:
    cfg = config_store.get()
    auth_status = auth_mgr.status()
    sync_status = sync_mgr.status()
    output = _active_output(auth_status, sync_status)

    data_dir = Path(DEFAULT_DATA_DIR)
    cookie_dir = Path(DEFAULT_COOKIE_DIR)

    file_count = 0
    total_bytes = 0
    if data_dir.exists():
        for root, _, files in os.walk(data_dir):
            for name in files:
                p = Path(root) / name
                try:
                    total_bytes += p.stat().st_size
                    file_count += 1
                except OSError:
                    pass

    return {
        "configured": bool(cfg.icloud_username and cfg.icloud_password),
        "has_password": bool(cfg.icloud_password),
        "has_telegram_token": bool(cfg.telegram_bot_token),
        "username": cfg.icloud_username,
        "data_dir": str(data_dir),
        "icloud_until_found": cfg.icloud_until_found,
        "icloud_watch_interval": cfg.icloud_watch_interval,
        "auto_resume_sync": cfg.auto_resume_sync,
        "cookie_dir": str(cookie_dir),
        "cookie_dir_exists": cookie_dir.exists(),
        "telegram_chat_id": cfg.telegram_chat_id,
        "webui_auth_url": cfg.webui_auth_url,
        "telegram_reports_enabled": cfg.telegram_reports_enabled,
        "telegram_report_interval_hours": cfg.telegram_report_interval_hours,
        "notification_timezone": cfg.notification_timezone,
        "file_count": file_count,
        "total_bytes": total_bytes,
        "auth": auth_status,
        "sync": sync_status,
        "output": output,
    }


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    status = _collect_status()
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "title": "Dashboard",
            "active_nav": "home",
            "status": status,
            "auth_states": ", ".join(state.value for state in AuthState),
        },
    )


@app.get("/settings", response_class=HTMLResponse)
def settings_page(
    request: Request,
    saved: bool = False,
    detected: bool = False,
    chat_id: str = "",
    telegram_error: str = "",
    telegram_test: bool = False,
) -> HTMLResponse:
    status = _collect_status()
    return templates.TemplateResponse(
        request,
        "settings.html",
        {
            "title": "Settings",
            "active_nav": "settings",
            "status": status,
            "saved": saved,
            "detected": detected,
            "chat_id": chat_id,
            "telegram_error": telegram_error,
            "telegram_test": telegram_test,
        },
    )


@app.get("/api/status")
def api_status() -> JSONResponse:
    return JSONResponse(_collect_status())


@app.get("/api/sync/status")
def api_sync_status() -> JSONResponse:
    return JSONResponse(sync_mgr.status())


@app.post("/settings")
def save_settings(
    username: str = Form(""),
    password: str = Form(""),
    icloud_until_found: int = Form(0),
    icloud_watch_interval: int = Form(3600),
    auto_resume_sync: bool = Form(False),
    telegram_bot_token: str = Form(""),
    telegram_chat_id: str = Form(""),
    webui_auth_url: str = Form("http://localhost:8080"),
    telegram_reports_enabled: bool = Form(False),
    telegram_report_interval_hours: int = Form(24),
    notification_timezone: str = Form("UTC"),
) -> RedirectResponse:
    current = config_store.get()
    config_store.update(
        icloud_username=username.strip(),
        icloud_password=password if password else None,
        icloud_data_dir=DEFAULT_DATA_DIR,
        icloud_until_found=max(0, icloud_until_found),
        icloud_watch_interval=max(0, icloud_watch_interval),
        auto_resume_sync=auto_resume_sync,
        telegram_bot_token=telegram_bot_token if telegram_bot_token.strip() else None,
        telegram_chat_id=telegram_chat_id.strip() or current.telegram_chat_id,
        webui_auth_url=webui_auth_url.strip() or current.webui_auth_url or "http://localhost:8080",
        telegram_reports_enabled=telegram_reports_enabled,
        telegram_report_interval_hours=telegram_report_interval_hours,
        notification_timezone=notification_timezone,
    )
    return RedirectResponse(url="/settings?saved=1", status_code=303)


@app.post("/telegram/detect-chat-id")
async def detect_telegram_chat_id(
    telegram_bot_token: str = Form(""),
) -> RedirectResponse:
    current = config_store.get()
    bot_token = telegram_bot_token.strip() or current.telegram_bot_token

    try:
        result = await discover_chat_id(bot_token)
    except (LookupError, RuntimeError, ValueError, JSONDecodeError, httpx.HTTPError) as exc:
        params = urlencode({"telegram_error": str(exc)})
        return RedirectResponse(
            url=f"/settings?{params}",
            status_code=303,
        )

    detected_chat_id = result["chat_id"]
    config_store.update(
        icloud_username=current.icloud_username,
        icloud_password=current.icloud_password,
        icloud_data_dir=DEFAULT_DATA_DIR,
        icloud_until_found=current.icloud_until_found,
        icloud_watch_interval=current.icloud_watch_interval,
        auto_resume_sync=current.auto_resume_sync,
        telegram_bot_token=telegram_bot_token.strip() or None,
        telegram_chat_id=detected_chat_id,
        webui_auth_url=current.webui_auth_url,
        telegram_reports_enabled=current.telegram_reports_enabled,
        telegram_report_interval_hours=current.telegram_report_interval_hours,
        notification_timezone=current.notification_timezone,
    )
    params = urlencode({"detected": "1", "chat_id": detected_chat_id})
    return RedirectResponse(
        url=f"/settings?{params}",
        status_code=303,
    )


@app.post("/telegram/test")
async def test_telegram_notification(
    telegram_bot_token: str = Form(""),
    telegram_chat_id: str = Form(""),
) -> RedirectResponse:
    current = config_store.get()
    settings = replace(
        current,
        telegram_bot_token=telegram_bot_token.strip() or current.telegram_bot_token,
        telegram_chat_id=telegram_chat_id.strip() or current.telegram_chat_id,
    )
    if not settings.telegram_bot_token:
        params = urlencode({"telegram_error": "Telegram bot token is not set."})
        return RedirectResponse(url=f"/settings?{params}", status_code=303)
    if not settings.telegram_chat_id:
        params = urlencode({"telegram_error": "Telegram chat ID is not set."})
        return RedirectResponse(url=f"/settings?{params}", status_code=303)

    try:
        await send_telegram_message(
            settings,
            "✅ *iCloudPD Test Notification*\nTelegram notifications are working.",
        )
        params = urlencode({"telegram_test": "1"})
    except (RuntimeError, ValueError, JSONDecodeError, httpx.HTTPError) as exc:
        params = urlencode({"telegram_error": str(exc)})

    return RedirectResponse(url=f"/settings?{params}", status_code=303)


@app.post("/auth/check")
def auth_check() -> RedirectResponse:
    cfg = config_store.get()
    if sync_mgr.status().get("running"):
        sync_mgr.stop()
    auth_mgr.start_or_restart(
        username=cfg.icloud_username,
        password=cfg.icloud_password,
        cookie_dir=DEFAULT_COOKIE_DIR,
    )
    return RedirectResponse(url="/", status_code=303)


@app.post("/auth/2fa")
def auth_2fa(code: str = Form("")) -> RedirectResponse:
    auth_mgr.submit_2fa_code(code)
    return RedirectResponse(url="/", status_code=303)


@app.post("/sync/resume")
def sync_resume(dry_run: bool = Form(False)) -> RedirectResponse:
    cfg = config_store.get()
    sync_mgr.resume_sync(
        username=cfg.icloud_username,
        password=cfg.icloud_password,
        data_dir=DEFAULT_DATA_DIR,
        cookie_dir=DEFAULT_COOKIE_DIR,
        dry_run=dry_run,
        until_found=cfg.icloud_until_found,
        watch_interval=cfg.icloud_watch_interval,
        auth_manager=auth_mgr,
    )
    return RedirectResponse(url="/", status_code=303)


@app.post("/sync/stop")
def sync_stop() -> RedirectResponse:
    sync_mgr.stop()
    return RedirectResponse(url="/", status_code=303)