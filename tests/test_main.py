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


def test_save_settings_redirects(client: TestClient) -> None:
    with patch.object(main.config_store, "update", return_value=main.config_store.get()) as update:
        response = client.post(
            "/settings",
            data={
                "username": "person@example.com",
                "password": "",
                "telegram_bot_token": "",
                "telegram_chat_id": "",
                "webui_auth_url": "http://localhost:8080",
            },
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert response.headers["location"] == "/settings?saved=1"
    update.assert_called_once()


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
