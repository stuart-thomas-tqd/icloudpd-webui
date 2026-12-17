from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.telegram_bot import discover_chat_id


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
