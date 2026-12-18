from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.config_store import AppSettings
from app.telegram_bot import (
    discover_chat_id,
    send_auth_renewal_alert,
    send_status_report,
    send_telegram_message,
)


@pytest.mark.asyncio
async def test_discover_chat_id_returns_most_recent_chat() -> None:
    response = MagicMock()
    response.json.return_value = {
        "ok": True,
        "result": [
            {"message": {"chat": {"id": 111, "username": "old_chat", "type": "private"}}},
            {"channel_post": {"chat": {"id": 222, "title": "Photos", "type": "channel"}}},
        ],
    }

    client = AsyncMock()
    client.get.return_value = response
    client.__aenter__.return_value = client
    client.__aexit__.return_value = None

    with patch("app.telegram_bot.httpx.AsyncClient", return_value=client):
        result = await discover_chat_id("123:token")

    assert result == {
        "chat_id": "222",
        "chat_type": "channel",
        "label": "Photos",
    }


@pytest.mark.asyncio
async def test_discover_chat_id_requires_token() -> None:
    with pytest.raises(ValueError, match="bot token"):
        await discover_chat_id("")


@pytest.mark.asyncio
async def test_send_telegram_message_posts_to_configured_chat() -> None:
    settings = AppSettings(
        telegram_bot_token="123:token",
        telegram_chat_id="-100123",
    )
    response = MagicMock()
    response.raise_for_status = MagicMock()
    client = AsyncMock()
    client.post.return_value = response
    client.__aenter__.return_value = client
    client.__aexit__.return_value = None

    with patch("app.telegram_bot.httpx.AsyncClient", return_value=client):
        await send_telegram_message(settings, "Test message")

    client.post.assert_awaited_once()
    call = client.post.await_args
    assert call.args[0].endswith("/bot123:token/sendMessage")
    assert call.kwargs["json"]["chat_id"] == "-100123"
    assert call.kwargs["json"]["text"] == "Test message"


@pytest.mark.asyncio
async def test_send_telegram_message_skips_missing_configuration() -> None:
    with patch("app.telegram_bot.httpx.AsyncClient") as client:
        await send_telegram_message(AppSettings(), "Test message")
    client.assert_not_called()


@pytest.mark.asyncio
async def test_status_report_formats_counts_and_states() -> None:
    settings = AppSettings(telegram_bot_token="123:token", telegram_chat_id="-100123")
    with patch("app.telegram_bot.send_telegram_message", new=AsyncMock()) as send:
        await send_status_report(
            settings,
            auth_state="ok",
            photo_count=248,
            sync_state="idle",
        )

    text = send.await_args.args[1]
    assert "Photos stored: `248`" in text
    assert "Authentication: `ok`" in text
    assert "Sync: `idle`" in text


@pytest.mark.asyncio
async def test_auth_renewal_alert_contains_account_and_reason() -> None:
    settings = AppSettings(
        icloud_username="person@example.com",
        telegram_bot_token="123:token",
        telegram_chat_id="-100123",
        webui_auth_url="https://icloud.example",
    )
    with patch("app.telegram_bot.send_telegram_message", new=AsyncMock()) as send:
        await send_auth_renewal_alert(settings, "Session expired")

    text = send.await_args.args[1]
    assert "Authentication Required" in text
    assert "person@example.com" in text
    assert "Session expired" in text
