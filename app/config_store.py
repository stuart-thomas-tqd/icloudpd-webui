from dataclasses import asdict, dataclass, replace
import json
import os
from pathlib import Path
import threading
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.fernet import Fernet, InvalidToken

CONFIG_PATH = Path(os.getenv("WEBUI_CONFIG_PATH", "/config/settings.json"))
KEY_PATH = Path(os.getenv("WEBUI_KEY_PATH", "/config/.secret.key"))
ENC_PREFIX = "enc:v1:"


def _get_or_create_fernet(key_path: Path = KEY_PATH) -> Fernet:
    env_key = os.getenv("CONFIG_ENCRYPTION_KEY", "").strip()
    if env_key:
        return Fernet(env_key.encode("utf-8"))

    key_path.parent.mkdir(parents=True, exist_ok=True)
    if key_path.exists():
        key = key_path.read_bytes().strip()
    else:
        key = Fernet.generate_key()
        tmp_key = key_path.with_suffix(".tmp")
        tmp_key.write_bytes(key)
        os.chmod(tmp_key, 0o600)
        os.replace(tmp_key, key_path)
    return Fernet(key)


def _encrypt_password(plaintext: str, fernet: Fernet) -> str:
    if not plaintext:
        return ""
    token = fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")
    return f"{ENC_PREFIX}{token}"


def _decrypt_password(stored: str, fernet: Fernet) -> str:
    if not stored:
        return ""
    if not stored.startswith(ENC_PREFIX):
        # Backward compatibility if a plain-text password was previously saved.
        return stored
    token = stored[len(ENC_PREFIX) :]
    try:
        return fernet.decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return ""


@dataclass
class AppSettings:
    icloud_username: str = ""
    icloud_password: str = ""
    icloud_data_dir: str = "/data/icloud"
    icloud_until_found: int = 0
    icloud_watch_interval: int = 3600
    auto_resume_sync: bool = False
    auth_state: str = "unknown"
    auth_message: str = "Authentication has not been checked yet"
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    webui_auth_url: str = "http://localhost:8080"
    telegram_reports_enabled: bool = False
    telegram_report_interval_hours: int = 24
    notification_timezone: str = "UTC"


class ConfigStore:
    def __init__(self, path: Path = CONFIG_PATH, key_path: Path = KEY_PATH) -> None:
        self.path = path
        self.key_path = key_path
        self._lock = threading.Lock()
        self._fernet = _get_or_create_fernet(self.key_path)
        self._settings = self._load_initial()

    def _load_initial(self) -> AppSettings:
        try:
            report_interval_hours = int(os.getenv("TELEGRAM_REPORT_INTERVAL_HOURS", "24").strip() or "24")
        except ValueError:
            report_interval_hours = 24
        try:
            until_found = int(os.getenv("ICLOUD_UNTIL_FOUND", "0").strip() or "0")
        except ValueError:
            until_found = 0
        try:
            watch_interval = int(os.getenv("ICLOUD_WATCH_INTERVAL", "3600").strip() or "3600")
        except ValueError:
            watch_interval = 3600
        notification_timezone = self._valid_timezone(
            os.getenv("NOTIFICATION_TIMEZONE", "UTC")
        )
        defaults = AppSettings(
            icloud_username=os.getenv("ICLOUD_USERNAME", "").strip(),
            icloud_password=os.getenv("ICLOUD_PASSWORD", ""),
            icloud_data_dir=os.getenv("ICLOUD_DATA_DIR", "/data/icloud").strip() or "/data/icloud",
            icloud_until_found=max(0, until_found),
            icloud_watch_interval=max(0, watch_interval),
            auto_resume_sync=os.getenv("ICLOUD_AUTO_RESUME_SYNC", "false").strip().lower() in {"1", "true", "yes", "on"},
            auth_state="unknown",
            auth_message="Authentication has not been checked yet",
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
            webui_auth_url=os.getenv("WEBUI_AUTH_URL", "http://localhost:8080").strip() or "http://localhost:8080",
            telegram_reports_enabled=os.getenv("TELEGRAM_REPORTS_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"},
            telegram_report_interval_hours=max(1, min(168, report_interval_hours)),
            notification_timezone=notification_timezone,
        )
        if not self.path.exists():
            return defaults

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return defaults

        raw_password = str(raw.get("icloud_password", ""))
        decrypted_password = (
            _decrypt_password(raw_password, self._fernet)
            if "icloud_password" in raw
            else defaults.icloud_password
        )

        return AppSettings(
            icloud_username=str(raw.get("icloud_username", defaults.icloud_username)).strip(),
            icloud_password=decrypted_password,
            icloud_data_dir=str(raw.get("icloud_data_dir", defaults.icloud_data_dir)).strip() or "/data/icloud",
            icloud_until_found=max(
                0,
                int(raw.get("icloud_until_found", defaults.icloud_until_found))
                if str(raw.get("icloud_until_found", "")).isdigit()
                else defaults.icloud_until_found,
            ),
            icloud_watch_interval=max(
                0,
                int(raw.get("icloud_watch_interval", defaults.icloud_watch_interval))
                if str(raw.get("icloud_watch_interval", "")).isdigit()
                else defaults.icloud_watch_interval,
            ),
            auto_resume_sync=bool(raw.get("auto_resume_sync", defaults.auto_resume_sync)),
            auth_state=str(raw.get("auth_state", defaults.auth_state)).strip() or "unknown",
            auth_message=str(raw.get("auth_message", defaults.auth_message)).strip() or "Authentication has not been checked yet",
            telegram_bot_token=str(raw.get("telegram_bot_token", defaults.telegram_bot_token)).strip(),
            telegram_chat_id=str(raw.get("telegram_chat_id", defaults.telegram_chat_id)).strip(),
            webui_auth_url=str(raw.get("webui_auth_url", defaults.webui_auth_url)).strip() or "http://localhost:8080",
            telegram_reports_enabled=bool(raw.get("telegram_reports_enabled", defaults.telegram_reports_enabled)),
            telegram_report_interval_hours=max(
                1,
                min(
                    168,
                    int(raw.get("telegram_report_interval_hours", defaults.telegram_report_interval_hours))
                    if str(raw.get("telegram_report_interval_hours", "")).isdigit()
                    else defaults.telegram_report_interval_hours,
                ),
            ),
            notification_timezone=self._valid_timezone(
                str(raw.get("notification_timezone", defaults.notification_timezone))
            ),
        )

    @staticmethod
    def _valid_timezone(value: str) -> str:
        timezone_name = value.strip() or "UTC"
        try:
            ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            if timezone_name == "UTC" or "/" in timezone_name:
                return timezone_name
            return "UTC"
        return timezone_name

    def get(self) -> AppSettings:
        with self._lock:
            return AppSettings(**asdict(self._settings))

    def update(
        self,
        *,
        icloud_username: str,
        icloud_password: str | None = None,
        icloud_data_dir: str,
        icloud_until_found: int = 0,
        icloud_watch_interval: int = 3600,
        auto_resume_sync: bool = False,
        auth_state: str | None = None,
        auth_message: str | None = None,
        telegram_bot_token: str | None = None,
        telegram_chat_id: str,
        webui_auth_url: str,
        telegram_reports_enabled: bool = False,
        telegram_report_interval_hours: int = 24,
        notification_timezone: str = "UTC",
    ) -> AppSettings:
        with self._lock:
            current = self._settings
            password = (
                current.icloud_password
                if icloud_password is None or icloud_password == ""
                else icloud_password
            )
            token = (
                current.telegram_bot_token
                if telegram_bot_token is None or telegram_bot_token.strip() == ""
                else telegram_bot_token.strip()
            )
            updated = AppSettings(
                icloud_username=icloud_username.strip(),
                icloud_password=password,
                icloud_data_dir=icloud_data_dir.strip() or "/data/icloud",
                icloud_until_found=max(0, icloud_until_found),
                icloud_watch_interval=max(0, icloud_watch_interval),
                auto_resume_sync=auto_resume_sync,
                auth_state=auth_state if auth_state is not None else current.auth_state,
                auth_message=auth_message if auth_message is not None else current.auth_message,
                telegram_bot_token=token,
                telegram_chat_id=telegram_chat_id.strip(),
                webui_auth_url=webui_auth_url.strip() or "http://localhost:8080",
                telegram_reports_enabled=telegram_reports_enabled,
                telegram_report_interval_hours=max(1, min(168, telegram_report_interval_hours)),
                notification_timezone=self._valid_timezone(notification_timezone),
            )

            disk_payload = asdict(updated)
            disk_payload["icloud_password"] = _encrypt_password(updated.icloud_password, self._fernet)

            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.path.with_suffix(".tmp")
            tmp_path.write_text(json.dumps(disk_payload, indent=2), encoding="utf-8")
            os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, self.path)
            self._settings = updated
            return AppSettings(**asdict(self._settings))

    def set_auth_status(self, state: str, message: str) -> AppSettings:
        with self._lock:
            updated = replace(self._settings, auth_state=state, auth_message=message)
            disk_payload = asdict(updated)
            disk_payload["icloud_password"] = _encrypt_password(updated.icloud_password, self._fernet)

            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.path.with_suffix(".tmp")
            tmp_path.write_text(json.dumps(disk_payload, indent=2), encoding="utf-8")
            os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, self.path)
            self._settings = updated
            return AppSettings(**asdict(self._settings))


def mask_secret(secret: str) -> str:
    if not secret:
        return "Not set"
    if len(secret) <= 8:
        return "•" * len(secret)
    return f"{secret[:4]}…{secret[-4:]}"