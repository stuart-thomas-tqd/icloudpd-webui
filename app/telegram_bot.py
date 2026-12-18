import httpx
from app.config_store import AppSettings


async def discover_chat_id(bot_token: str) -> dict:
    clean_token = bot_token.strip()
    if not clean_token:
        raise ValueError("Telegram bot token is not set.")

    url = f"https://api.telegram.org/bot{clean_token}/getUpdates"
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(url, params={"timeout": 0, "limit": 20})
        resp.raise_for_status()
        payload = resp.json()

    if not payload.get("ok"):
        raise RuntimeError(payload.get("description", "Telegram getUpdates failed."))

    updates = payload.get("result") or []
    for item in reversed(updates):
        msg = (
            item.get("message")
            or item.get("edited_message")
            or item.get("channel_post")
            or item.get("edited_channel_post")
        )
        if isinstance(msg, dict) and isinstance(msg.get("chat"), dict):
            chat = msg["chat"]
            chat_id = chat.get("id")
            if chat_id is not None:
                label = (
                    chat.get("title")
                    or chat.get("username")
                    or " ".join(
                        part for part in (chat.get("first_name"), chat.get("last_name")) if part
                    )
                    or "Telegram Chat"
                )
                return {
                    "chat_id": str(chat_id),
                    "chat_type": str(chat.get("type", "unknown")),
                    "label": str(label),
                }

    raise LookupError(
        "No recent messages found. Open your bot in Telegram, send /start, and click Detect Chat ID again."
    )


async def send_telegram_message(settings: AppSettings, text: str) -> None:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        return

    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            url,
            json={
                "chat_id": settings.telegram_chat_id,
                "text": text,
                "parse_mode": "Markdown",
                "disable_web_page_preview": True,
            },
        )
        resp.raise_for_status()


async def send_auth_renewal_alert(settings: AppSettings, reason: str) -> None:
    text = (
        "⚠️ *iCloudPD Authentication Required*\n"
        f"Account: `{settings.icloud_username or 'unset'}`\n"
        f"Reason: `{reason}`\n"
        f"Complete 2FA/auth here: {settings.webui_auth_url}"
    )
    await send_telegram_message(settings, text)


async def send_status_report(
    settings: AppSettings,
    *,
    auth_state: str,
    photo_count: int,
    sync_state: str,
) -> None:
    text = (
        "📸 *iCloudPD Status Report*\n"
        f"Photos stored: `{photo_count:,}`\n"
        f"Authentication: `{auth_state}`\n"
        f"Sync: `{sync_state}`"
    )
    await send_telegram_message(settings, text)