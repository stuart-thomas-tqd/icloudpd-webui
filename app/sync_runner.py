import codecs
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import os
from pathlib import Path
import select
import signal
import subprocess
import threading
from typing import Any


class SyncState(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    DONE = "done"
    AUTH_REQUIRED = "auth_required"
    ERROR = "error"


PASSWORD_PROMPT_MARKERS = (
    "password input may be echoed",
    "enter icloud password",
    "icloud password",
    "password for",
    "password:",
)

TWO_FA_PROMPT_MARKERS = (
    "two-factor authentication code",
    "enter two-step",
    "verification code",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class SyncManager:
    state: SyncState = SyncState.IDLE
    last_message: str = "Not started yet"
    _proc: Any = field(default=None, repr=False)
    _password: str = field(default="", repr=False)
    _password_sent: bool = field(default=False, repr=False)
    _output_lines: list[str] = field(default_factory=list, repr=False)
    _dry_run: bool = field(default=False, repr=False)
    _last_pid: int | None = field(default=None, repr=False)
    _last_returncode: int | None = field(default=None, repr=False)
    _last_line_at: str | None = field(default=None, repr=False)
    _auth_manager: Any = field(default=None, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def _status_locked(self) -> dict:
        proc = self._proc
        running = proc is not None and proc.poll() is None
        return {
            "state": self.state.value,
            "running": running,
            "dry_run": self._dry_run,
            "pid": self._last_pid,
            "returncode": self._last_returncode,
            "last_line_at": self._last_line_at,
            "message": self.last_message,
            "recent_output": self._output_lines[-20:],
        }

    def _append_line(self, proc: Any, line: str) -> None:
        with self._lock:
            if self._proc is not proc:
                return
            self._last_line_at = _utc_now_iso()
            self._output_lines.append(line)
            self.last_message = line

    def _send_password_once(self, proc: Any) -> None:
        with self._lock:
            if self._proc is not proc or self._password_sent or not self._password:
                return
            stdin = proc.stdin
            password = self._password
            self._password_sent = True
            self._password = ""

        if stdin is None or stdin.closed:
            return
        try:
            stdin.write((password + "\n").encode("utf-8"))
            stdin.flush()
        except OSError as exc:
            self._append_line(proc, f"[runner] failed writing password to stdin: {exc}")

    def _handle_line(self, proc: Any, line: str) -> None:
        lower = line.lower()
        if any(m in lower for m in PASSWORD_PROMPT_MARKERS):
            self._send_password_once(proc)
            self._append_line(proc, "[prompt] password requested")
            return
        if any(m in lower for m in TWO_FA_PROMPT_MARKERS):
            with self._lock:
                if self._proc is proc:
                    self.state = SyncState.AUTH_REQUIRED
                    self._last_line_at = _utc_now_iso()
                    self._output_lines.append(line)
                    self.last_message = line
            auth_manager = getattr(self, "_auth_manager", None)
            if auth_manager is not None and hasattr(auth_manager, "mark_auth_required"):
                auth_manager.mark_auth_required(line)
            return
        self._append_line(proc, line)

    def _check_partial_prompt(self, proc: Any, buf: str) -> None:
        partial = buf.strip().lower()
        if not partial:
            return
        if any(m in partial for m in PASSWORD_PROMPT_MARKERS):
            self._send_password_once(proc)
        elif any(m in partial for m in TWO_FA_PROMPT_MARKERS):
            with self._lock:
                if self._proc is proc:
                    self.state = SyncState.AUTH_REQUIRED
                    self.last_message = buf.strip()
            if hasattr(self._auth_manager, "mark_auth_required"):
                self._auth_manager.mark_auth_required(buf.strip())

    def _reader_thread(self, proc: Any, dry_run: bool) -> None:
        stdout = proc.stdout
        assert stdout is not None
        fd = stdout.fileno()
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        buf = ""
        reader_error: str | None = None
        should_finalize = False

        try:
            while True:
                try:
                    ready, _, _ = select.select([fd], [], [], 0.5)
                except InterruptedError:
                    continue

                if ready:
                    try:
                        chunk = os.read(fd, 65536)
                    except (BlockingIOError, InterruptedError):
                        continue
                    except OSError as exc:
                        reader_error = f"Pipe read error: {exc}"
                        break

                    if not chunk:
                        break

                    buf += decoder.decode(chunk, final=False)
                    while "\n" in buf or "\r" in buf:
                        positions = [p for p in (buf.find("\n"), buf.find("\r")) if p != -1]
                        sep = min(positions)
                        line = buf[:sep].strip()
                        buf = buf[sep + 1 :]
                        if line:
                            self._handle_line(proc, line)
                    self._check_partial_prompt(proc, buf)
                elif proc.poll() is not None:
                    while True:
                        try:
                            chunk = os.read(fd, 65536)
                        except (BlockingIOError, InterruptedError):
                            break
                        except OSError:
                            break
                        if not chunk:
                            break
                        buf += decoder.decode(chunk, final=False)
                    break

            buf += decoder.decode(b"", final=True)
            for line in buf.splitlines():
                stripped = line.strip()
                if stripped:
                    self._handle_line(proc, stripped)
        except Exception as exc:
            reader_error = f"Reader thread error: {exc}"
        finally:
            for stream in (proc.stdout, proc.stdin):
                if stream is not None and not stream.closed:
                    try:
                        stream.close()
                    except OSError:
                        pass

            try:
                rc = proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._kill_proc_group(proc)
                rc = proc.returncode if proc.returncode is not None else -9

            with self._lock:
                should_finalize = self._proc is proc

        if not should_finalize:
            return

        with self._lock:
            self._proc = None
            self._password = ""
            self._last_returncode = rc
            if reader_error is not None:
                self.state = SyncState.ERROR
                self.last_message = reader_error
            elif self.state != SyncState.AUTH_REQUIRED:
                if rc == 0:
                    self.state = SyncState.DONE
                    self.last_message = (
                        "Dry run completed" if dry_run else "Photo sync completed"
                    )
                else:
                    self.state = SyncState.ERROR
                    self.last_message = (
                        self._output_lines[-1]
                        if self._output_lines
                        else f"Exited with code {rc}"
                    )

    @staticmethod
    def _kill_proc_group(proc: Any) -> None:
        if proc.poll() is not None:
            return
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGTERM)
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                proc.wait(timeout=2)
            except OSError:
                pass
        except OSError:
            pass

    def resume_sync(
        self,
        *,
        username: str,
        password: str,
        data_dir: str,
        cookie_dir: str = "/config",
        dry_run: bool = False,
        until_found: int = 0,
        watch_interval: int = 3600,
        auth_manager: Any = None,
    ) -> dict:
        clean_user = (username or "").strip()
        clean_data_dir = (data_dir or "/data/icloud").strip()
        clean_cookie_dir = (cookie_dir or "/config").strip()

        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return self._status_locked()
            if not clean_user or not password:
                self.state = SyncState.ERROR
                self.last_message = (
                    "Configure Apple ID username and password in Settings first"
                )
                return self._status_locked()

            self._output_lines = []
            self._password = password
            self._password_sent = False
            self._dry_run = dry_run
            self._last_returncode = None
            self._last_line_at = None
            self.state = SyncState.RUNNING
            self.last_message = f"Starting {'dry run' if dry_run else 'sync'}..."
            self._auth_manager = auth_manager

        if auth_manager is not None and hasattr(auth_manager, "clear_output"):
            auth_manager.clear_output()

        try:
            Path(clean_data_dir).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            with self._lock:
                self.state = SyncState.ERROR
                self.last_message = f"Failed to create data directory: {exc}"
                return self._status_locked()

        cmd = [
            "icloudpd",
            "--username",
            clean_user,
            "--cookie-directory",
            clean_cookie_dir,
            "--directory",
            clean_data_dir,
        ]
        if dry_run:
            cmd.append("--dry-run")
        if until_found > 0:
            cmd.extend(["--until-found", str(until_found)])
        if watch_interval > 0:
            cmd.extend(["--watch-with-interval", str(watch_interval)])

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"

        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=False,
                bufsize=0,
                env=env,
                start_new_session=True,
            )
        except OSError as exc:
            with self._lock:
                self.state = SyncState.ERROR
                self.last_message = f"Popen failed: {exc}"
                return self._status_locked()

        if hasattr(auth_manager, "mark_authenticated"):
            auth_manager.mark_authenticated("Sync started successfully")

        with self._lock:
            self._proc = proc
            self._last_pid = proc.pid
            threading.Thread(
                target=self._reader_thread,
                args=(proc, dry_run),
                daemon=True,
            ).start()
            return self._status_locked()

    def stop(self) -> dict:
        with self._lock:
            proc = self._proc
            self._proc = None
            self._password = ""

        if proc is not None:
            self._kill_proc_group(proc)
            for stream in (proc.stdout, proc.stdin):
                if stream is not None and not stream.closed:
                    try:
                        stream.close()
                    except OSError:
                        pass

        with self._lock:
            if proc is not None and proc.returncode is not None:
                self._last_returncode = proc.returncode
            self.state = SyncState.IDLE
            self.last_message = "Sync stopped"
            return self._status_locked()

    def status(self) -> dict:
        if not self._lock.acquire(timeout=0.5):
            return {
                "state": self.state.value,
                "running": True,
                "dry_run": self._dry_run,
                "pid": self._last_pid,
                "returncode": self._last_returncode,
                "last_line_at": self._last_line_at,
                "message": "Status lock busy",
                "recent_output": [],
            }
        try:
            return self._status_locked()
        finally:
            self._lock.release()