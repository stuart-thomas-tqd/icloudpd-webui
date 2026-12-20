from app.config_store import AppSettings, ConfigStore, _decrypt_password


def test_update_preserves_password_and_token_when_blank(config_store: ConfigStore) -> None:
    config_store.update(
        icloud_username="person@example.com",
        icloud_password="secret",
        icloud_data_dir="/photos",
        telegram_bot_token="123:token",
        telegram_chat_id="",
        webui_auth_url="http://localhost:8080",
    )

    updated = config_store.update(
        icloud_username="person@example.com",
        icloud_password=None,
        icloud_data_dir="/photos",
        telegram_bot_token="",
        telegram_chat_id="456",
        webui_auth_url="http://localhost:8080",
    )

    assert updated.icloud_password == "secret"
    assert updated.telegram_bot_token == "123:token"
    assert updated.telegram_chat_id == "456"


def test_password_is_encrypted_on_disk(config_store: ConfigStore) -> None:
    config_store.update(
        icloud_username="person@example.com",
        icloud_password="clear-password",
        icloud_data_dir="/photos",
        telegram_bot_token="",
        telegram_chat_id="",
        webui_auth_url="http://localhost:8080",
    )

    disk_payload = config_store.path.read_text(encoding="utf-8")
    assert "clear-password" not in disk_payload
    assert "enc:v1:" in disk_payload


def test_periodic_report_settings_are_persisted(config_store: ConfigStore) -> None:
    updated = config_store.update(
        icloud_username="person@example.com",
        icloud_password="secret",
        icloud_data_dir="/photos",
        icloud_until_found=25,
        telegram_bot_token="123:token",
        telegram_chat_id="-100123",
        webui_auth_url="http://localhost:8080",
        telegram_reports_enabled=True,
        telegram_report_interval_hours=168,
    )

    assert updated.telegram_reports_enabled is True
    assert updated.telegram_report_interval_hours == 168
    assert config_store.get().telegram_report_interval_hours == 168


def test_notification_timezone_defaults_to_utc_and_is_persisted(config_store: ConfigStore) -> None:
    assert config_store.get().notification_timezone == "UTC"

    updated = config_store.update(
        icloud_username="person@example.com",
        icloud_password="secret",
        icloud_data_dir="/photos",
        telegram_bot_token="",
        telegram_chat_id="",
        webui_auth_url="http://localhost:8080",
        notification_timezone="Europe/London",
    )

    assert updated.notification_timezone == "Europe/London"
    assert config_store.get().notification_timezone == "Europe/London"


def test_until_found_setting_is_persisted(config_store: ConfigStore) -> None:
    updated = config_store.update(
        icloud_username="person@example.com",
        icloud_password="secret",
        icloud_data_dir="/photos",
        icloud_until_found=25,
        icloud_watch_interval=3600,
        telegram_bot_token="",
        telegram_chat_id="",
        webui_auth_url="http://localhost:8080",
    )

    assert updated.icloud_until_found == 25
    assert updated.icloud_watch_interval == 3600
    assert config_store.get().icloud_until_found == 25
    assert config_store.get().icloud_watch_interval == 3600


def test_auto_resume_sync_is_opt_in(config_store: ConfigStore) -> None:
    assert config_store.get().auto_resume_sync is False

    updated = config_store.update(
        icloud_username="person@example.com",
        icloud_password="secret",
        icloud_data_dir="/photos",
        icloud_until_found=25,
        icloud_watch_interval=3600,
        auto_resume_sync=True,
        telegram_bot_token="",
        telegram_chat_id="",
        webui_auth_url="http://localhost:8080",
    )

    assert updated.auto_resume_sync is True
    assert config_store.get().auto_resume_sync is True


def test_auth_status_is_persisted(config_store: ConfigStore) -> None:
    updated = config_store.set_auth_status(
        "ok",
        "Session authenticated",
    )

    assert updated.auth_state == "ok"
    assert updated.auth_message == "Session authenticated"
    assert config_store.get().auth_state == "ok"
    assert config_store.get().auth_message == "Session authenticated"
