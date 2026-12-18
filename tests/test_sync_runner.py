from unittest.mock import patch

from app.sync_runner import SyncManager


def test_resume_sync_passes_until_found_to_icloudpd(tmp_path) -> None:
    proc = type("Proc", (), {"pid": 123, "poll": lambda self: None})()

    with (
        patch("app.sync_runner.subprocess.Popen", return_value=proc) as popen,
        patch("app.sync_runner.threading.Thread"),
    ):
        SyncManager().resume_sync(
            username="person@example.com",
            password="secret",
            data_dir=str(tmp_path),
            until_found=25,
        )

    cmd = popen.call_args.args[0]
    assert cmd[cmd.index("--until-found") + 1] == "25"


def test_resume_sync_omits_until_found_when_disabled(tmp_path) -> None:
    proc = type("Proc", (), {"pid": 123, "poll": lambda self: None})()

    with (
        patch("app.sync_runner.subprocess.Popen", return_value=proc) as popen,
        patch("app.sync_runner.threading.Thread"),
    ):
        SyncManager().resume_sync(
            username="person@example.com",
            password="secret",
            data_dir=str(tmp_path),
            until_found=0,
        )

    assert "--until-found" not in popen.call_args.args[0]


def test_resume_sync_passes_watch_interval(tmp_path) -> None:
    proc = type("Proc", (), {"pid": 123, "poll": lambda self: None})()

    with (
        patch("app.sync_runner.subprocess.Popen", return_value=proc) as popen,
        patch("app.sync_runner.threading.Thread"),
    ):
        SyncManager().resume_sync(
            username="person@example.com",
            password="secret",
            data_dir=str(tmp_path),
            until_found=25,
            watch_interval=3600,
        )

    cmd = popen.call_args.args[0]
    assert cmd[cmd.index("--until-found") + 1] == "25"
    assert cmd[cmd.index("--watch-with-interval") + 1] == "3600"


def test_sync_start_marks_authentication_authenticated(tmp_path) -> None:
    proc = type("Proc", (), {"pid": 123, "poll": lambda self: None})()
    auth_manager = type(
        "AuthManager",
        (),
        {"mark_authenticated": lambda self, message: setattr(self, "message", message)},
    )()

    with (
        patch("app.sync_runner.subprocess.Popen", return_value=proc),
        patch("app.sync_runner.threading.Thread"),
    ):
        SyncManager().resume_sync(
            username="person@example.com",
            password="secret",
            data_dir=str(tmp_path),
            auth_manager=auth_manager,
        )

    assert auth_manager.message == "Sync started successfully"
