from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

import app.main as main


@pytest.fixture
def client() -> TestClient:
    return TestClient(main.app)


def test_dashboard_status_api_returns_json(client: TestClient) -> None:
    with (
        patch.object(main, "_collect_status", return_value={"configured": True, "output": {"source": "sync", "lines": []}})
    ):
        response = client.get("/api/status")

    assert response.status_code == 200
    assert response.json()["configured"] is True


def test_dashboard_and_settings_pages_render(client: TestClient) -> None:
    status = {
        "configured": False,
        "has_password": False,
        "has_telegram_token": False,
        "username": "",
        "data_dir": "/data/icloud",
        "telegram_chat_id": "",
        "webui_auth_url": "http://localhost:8080",
        "file_count": 0,
        "total_bytes": 0,
        "auth": {"state": "idle", "message": ""},
        "sync": {"state": "idle", "running": False, "message": ""},
        "output": {"source": "auth", "lines": []},
    }
    with patch.object(main, "_collect_status", return_value=status):
        dashboard = client.get("/", follow_redirects=False)
        settings = client.get("/settings", follow_redirects=False)

    assert dashboard.status_code == 200
    assert "Dashboard" in dashboard.text
    assert "card-grid" in dashboard.text
    assert settings.status_code == 200
    assert "Detect chat ID" in settings.text
    assert 'name="telegram_chat_id"' in settings.text
    assert 'name="data_dir"' not in settings.text
    assert "Send test notification" in settings.text
    assert "Send periodic Telegram status reports" in settings.text


def test_save_settings_redirects(client: TestClient) -> None:
    with patch.object(main.config_store, "update", return_value=main.config_store.get()) as update:
        response = client.post(
            "/settings",
            data={
                "username": "person@example.com",
                "password": "",
                "icloud_until_found": "25",
                "icloud_watch_interval": "3600",
                "auto_resume_sync": "true",
                "telegram_bot_token": "",
                "telegram_chat_id": "",
                "webui_auth_url": "http://localhost:8080",
                "telegram_reports_enabled": "true",
                "telegram_report_interval_hours": "24",
                "notification_timezone": "Europe/London",
            },
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert response.headers["location"] == "/settings?saved=1"
    update.assert_called_once()
    assert update.call_args.kwargs["telegram_reports_enabled"] is True
    assert update.call_args.kwargs["telegram_report_interval_hours"] == 24
    assert update.call_args.kwargs["icloud_until_found"] == 25
    assert update.call_args.kwargs["icloud_watch_interval"] == 3600
    assert update.call_args.kwargs["auto_resume_sync"] is True
    assert update.call_args.kwargs["notification_timezone"] == "Europe/London"


@pytest.mark.asyncio
async def test_startup_resumes_sync_only_when_enabled() -> None:
    cfg = main.config_store.get().__class__(
        icloud_username="person@example.com",
        icloud_password="secret",
        icloud_data_dir="/photos",
        icloud_until_found=25,
        icloud_watch_interval=3600,
        auto_resume_sync=True,
    )
    with (
        patch.object(main.config_store, "get", return_value=cfg),
        patch.object(main.sync_mgr, "resume_sync") as resume,
        patch.object(main.notification_worker, "start", new=AsyncMock()),
        patch.object(main.notification_worker, "stop", new=AsyncMock()),
    ):
        async with main.lifespan(main.app):
            pass

    resume.assert_called_once()


@pytest.mark.asyncio
async def test_startup_does_not_resume_sync_when_disabled() -> None:
    cfg = main.config_store.get().__class__(
        icloud_username="person@example.com",
        icloud_password="secret",
        icloud_data_dir="/photos",
        icloud_until_found=25,
        icloud_watch_interval=3600,
        auto_resume_sync=False,
    )
    with (
        patch.object(main.config_store, "get", return_value=cfg),
        patch.object(main.sync_mgr, "resume_sync") as resume,
        patch.object(main.notification_worker, "start", new=AsyncMock()),
        patch.object(main.notification_worker, "stop", new=AsyncMock()),
    ):
        async with main.lifespan(main.app):
            pass

    resume.assert_not_called()


@pytest.mark.asyncio
async def test_lifespan_stops_worker_cleanly() -> None:
    cfg = main.config_store.get().__class__(
        icloud_username="",
        icloud_password="",
        icloud_data_dir="/photos",
        auto_resume_sync=False,
    )
    start = AsyncMock()
    stop = AsyncMock()
    worker = type(
        "Worker",
        (),
        {
            "set_report_callback": lambda self, callback: None,
            "set_auth_probe_callback": lambda self, callback: None,
            "set_delivery_callback": lambda self, callback: None,
            "start": start,
            "stop": stop,
        },
    )()

    with (
        patch.object(main.config_store, "get", return_value=cfg),
        patch.object(main, "notification_worker", worker, create=True),
    ):
        async with main.lifespan(main.app):
            pass

    start.assert_awaited_once()
    stop.assert_awaited_once()


def test_detect_chat_id_success_saves_result(client: TestClient) -> None:
    current = main.config_store.get()
    with (
        patch.object(main, "discover_chat_id", new=AsyncMock(return_value={"chat_id": "-100123"})),
        patch.object(main.config_store, "get", return_value=current),
        patch.object(main.config_store, "update", return_value=current) as update,
    ):
        response = client.post(
            "/telegram/detect-chat-id",
            data={"telegram_bot_token": "123:token"},
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert "detected=1" in response.headers["location"]
    assert "chat_id=-100123" in response.headers["location"]
    update.assert_called_once()


def test_detect_chat_id_error_redirects_with_message(client: TestClient) -> None:
    current = main.config_store.get()
    with (
        patch.object(main, "discover_chat_id", new=AsyncMock(side_effect=LookupError("No recent messages"))),
        patch.object(main.config_store, "get", return_value=current),
    ):
        response = client.post(
            "/telegram/detect-chat-id",
            data={"telegram_bot_token": "123:token"},
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert "telegram_error=" in response.headers["location"]
    assert "No+recent+messages" in response.headers["location"]


def test_send_test_notification(client: TestClient) -> None:
    current = main.config_store.get()
    current = current.__class__(
        icloud_username=current.icloud_username,
        icloud_password=current.icloud_password,
        icloud_data_dir=current.icloud_data_dir,
        telegram_bot_token="123:token",
        telegram_chat_id="-100123",
        webui_auth_url=current.webui_auth_url,
        telegram_reports_enabled=current.telegram_reports_enabled,
        telegram_report_interval_hours=current.telegram_report_interval_hours,
    )
    with (
        patch.object(main.config_store, "get", return_value=current),
        patch.object(main, "send_telegram_message", new=AsyncMock()) as send,
    ):
        response = client.post(
            "/telegram/test",
            data={"telegram_bot_token": "", "telegram_chat_id": ""},
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert "telegram_test=1" in response.headers["location"]
    send.assert_awaited_once()


@pytest.mark.asyncio
async def test_periodic_report_sends_status_when_auth_is_valid() -> None:
    cfg = main.config_store.get()
    status = {
        "file_count": 248,
        "sync": {"state": "idle"},
    }
    with (
        patch.object(main.auth_mgr, "start_or_restart", return_value={"state": "ok", "message": "Authenticated"}),
        patch.object(main, "_collect_status", return_value=status),
        patch.object(main, "send_status_report", new=AsyncMock()) as report,
    ):
        await main._send_periodic_report(cfg)

    report.assert_awaited_once()
    assert report.await_args.kwargs["auth_state"] == "ok"
    assert report.await_args.kwargs["photo_count"] == 248


@pytest.mark.asyncio
async def test_periodic_report_sends_auth_alert_once_per_state() -> None:
    cfg = main.config_store.get()
    status = {"file_count": 248, "sync": {"state": "idle"}}
    main._last_auth_alert_state = None
    with (
        patch.object(
            main.auth_mgr,
            "start_or_restart",
            return_value={"state": "auth_required", "message": "Session expired"},
        ),
        patch.object(main, "_collect_status", return_value=status),
        patch.object(main, "send_auth_renewal_alert", new=AsyncMock()) as alert,
    ):
        await main._send_periodic_report(cfg)
        await main._send_periodic_report(cfg)

    alert.assert_awaited_once()
