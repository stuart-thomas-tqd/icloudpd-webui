from dataclasses import dataclass, field
from enum import Enum
import os
import select
import signal
import subprocess
import threading
import time
from typing import Any


class AuthState(str, Enum):
    UNKNOWN = "unknown"
    CHECKING = "checking"
    OK = "ok"
    AUTH_REQUIRED = "auth_required"
    AWAITING_2FA = "awaiting_2fa"
    ERROR = "error"


TWO_FA_MARKERS = (
    "two-factor",
    "two-step",
    "2fa",
    "verification code",
    "enter code",
    "security code",
)

SUCCESS_MARKERS = (
    "code verification successful",
    "authenticated successfully",
    "authentication completed successfully",
)

PASSWORD_PROMPT_MARKERS = (
    "password input may be echoed",
    "enter icloud password",
    "icloud password",
    "password for",
    "password:",
)


@dataclass
class AuthManager:
    state: AuthState = AuthState.UNKNOWN
    last_message: str = "Authentication has not been checked yet"
    _status_store: Any = field(default=None, repr=False)
    _transition_store: Any = field(default=None, repr=False)
    _last_emitted_state: AuthState | None = field(default=None, repr=False)
    _proc: subprocess.Popen[bytes] | None = field(default=None, repr=False)
    _password: str = field(default="", repr=False)
    _password_sent: bool = field(default=False, repr=False)
    _output_lines: list[str] = field(default_factory=list, repr=False)
    _reader_thread: threading.Thread | None = field(default=None, repr=False)
    _two_fa_event: threading.Event = field(default_factory=threading.Event, repr=False)
    _done_event: threading.Event = field(default_factory=threading.Event, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def set_status_store(self, status_store: Any) -> None:
        self._status_store = status_store

    def set_transition_store(self, transition_store: Any) -> None:
        self._transition_store = transition_store

    def _emit_transition(self, state: AuthState, message: str) -> None:
        with self._lock:
            if self._last_emitted_state == state:
                return
            self._last_emitted_state = state
            transition_store = self._transition_store
        if transition_store is not None:
            transition_store(state.value, message)

    def _set_status(self, state: AuthState, message: str) -> None:
        with self._lock:
            self.state = state
            self.last_message = message
            status_store = self._status_store
        if status_store is not None:
            status_store(state.value, message)
        self._emit_transition(state, message)

    def mark_authenticated(self, message: str = "Session authenticated") -> None:
        self._set_status(AuthState.OK, message)

    def mark_auth_required(self, message: str = "Authentication is required") -> None:
        self._set_status(AuthState.AUTH_REQUIRED, message)

    def clear_output(self) -> None:
        with self._lock:
            self._output_lines = []

    def _cleanup_locked(self) -> None:
        proc = self._proc
        self._proc = None
        self._password = ""
        self._password_sent = False
        self._two_fa_event.clear()
        self._done_event.clear()

        if proc is not None and proc.poll() is None:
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

        if proc is not None:
            for stream in (proc.stdout, proc.stdin):
                if stream is not None and not stream.closed:
                    try:
                        stream.close()
                    except OSError:
                        pass

    def _send_password_if_needed(self, proc: subprocess.Popen[bytes]) -> None:
        with self._lock:
            if self._proc is not proc or self._password_sent or not self._password:
                return
            if proc.stdin is None or proc.stdin.closed or proc.poll() is not None:
                return
            password = self._password
            try:
                proc.stdin.write(f"{password}\n".encode("utf-8"))
                proc.stdin.flush()
                self._password_sent = True
                self._password = ""
                self.last_message = "Sent stored password; waiting for auth/2FA..."
            except OSError as exc:
                self.state = AuthState.ERROR
                self.last_message = f"Failed to send password: {exc}"

    def _consume_line(
        self,
        proc: subprocess.Popen[bytes],
        line: str,
        flags: dict[str, bool],
    ) -> bool:
        lower = line.lower()

        if any(marker in lower for marker in PASSWORD_PROMPT_MARKERS):
            self._send_password_if_needed(proc)
            with self._lock:
                if self._proc is not proc:
                    return False
                self._output_lines.append("[prompt] Password requested (handled)")
            return True

        with self._lock:
            if self._proc is not proc:
                return False
            self._output_lines.append(line)
            self.last_message = line

            if any(marker in lower for marker in SUCCESS_MARKERS):
                flags["saw_auth_success"] = True
                self.state = AuthState.OK
                emitted_state = AuthState.OK
                emitted_message = "Session authenticated"
            elif not flags["saw_auth_success"] and any(
                marker in lower for marker in TWO_FA_MARKERS
            ):
                self.state = AuthState.AWAITING_2FA
                self._two_fa_event.set()
                emitted_state = AuthState.AWAITING_2FA
                emitted_message = line
            else:
                emitted_state = None
                emitted_message = ""
        if emitted_state is not None:
            self._emit_transition(emitted_state, emitted_message)
        return True

    def _read_stream(self, proc: subprocess.Popen[bytes]) -> None:
        assert proc.stdout is not None
        fd = proc.stdout.fileno()
        flags = {"saw_auth_success": False}
        buf = ""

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
                        with self._lock:
                            if self._proc is proc:
                                self.state = AuthState.ERROR
                                self.last_message = f"Pipe read error: {exc}"
                        break

                    if not chunk:
                        break

                    buf += chunk.decode("utf-8", errors="replace")
                    while "\n" in buf or "\r" in buf:
                        sep_idx = min(
                            i for i in (buf.find("\n"), buf.find("\r")) if i != -1
                        )
                        line = buf[:sep_idx].strip()
                        buf = buf[sep_idx + 1 :]
                        if not line:
                            continue
                        if not self._consume_line(proc, line, flags):
                            return

                    partial_lower = buf.strip().lower()
                    if partial_lower:
                        if any(m in partial_lower for m in PASSWORD_PROMPT_MARKERS):
                            self._send_password_if_needed(proc)
                        elif not flags["saw_auth_success"] and any(
                            m in partial_lower for m in TWO_FA_MARKERS
                        ):
                            with self._lock:
                                if self._proc is proc:
                                    self.state = AuthState.AWAITING_2FA
                                    self._two_fa_event.set()
                            self._emit_transition(
                                AuthState.AWAITING_2FA,
                                buf.strip(),
                            )
                elif proc.poll() is not None:
                    break

            tail = buf.strip()
            if tail:
                self._consume_line(proc, tail, flags)
        finally:
            for stream in (proc.stdout, proc.stdin):
                if stream is not None and not stream.closed:
                    try:
                        stream.close()
                    except OSError:
                        pass

        rc = proc.wait()
        with self._lock:
            if self._proc is not proc:
                return
            self._proc = None
            self._password = ""
            self._two_fa_event.clear()
            if flags["saw_auth_success"] or rc == 0:
                self.state = AuthState.OK
                self.last_message = "Session authenticated"
                if self._status_store is not None:
                    self._status_store("ok", "Session authenticated")
            elif self.state == AuthState.AWAITING_2FA:
                self.last_message = (
                    self._output_lines[-1] if self._output_lines else "Awaiting 2FA code"
                )
                if self._status_store is not None:
                    self._status_store("awaiting_2fa", self.last_message)
            else:
                self.state = AuthState.AUTH_REQUIRED
                self.last_message = (
                    self._output_lines[-1]
                    if self._output_lines
                    else f"Exited with code {rc}"
                )
                if self._status_store is not None:
                    self._status_store("auth_required", self.last_message)
            self._done_event.set()
        final_state = self.state
        final_message = self.last_message
        self._emit_transition(final_state, final_message)

    def start_or_restart(
        self,
        *,
        username: str,
        password: str,
        cookie_dir: str = "/config",
    ) -> dict:
        clean_user = username.strip()
        clean_dir = cookie_dir.strip() or "/config"

        with self._lock:
            if not clean_user or not password:
                self._cleanup_locked()
                self.state = AuthState.ERROR
                self.last_message = (
                    "Configure both Apple ID username and password in Settings first"
                )
                return self.status()

            self._cleanup_locked()
            self._output_lines = []
            self._password = password
            self._password_sent = False
            self.state = AuthState.CHECKING
            self.last_message = "Starting icloudpd auth check..."

            cmd = [
                "icloudpd",
                "--username",
                clean_user,
                "--cookie-directory",
                clean_dir,
                "--auth-only",
            ]

            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"

            try:
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    bufsize=0,
                    env=env,
                    start_new_session=True,
                )
            except OSError as exc:
                self.state = AuthState.ERROR
                self.last_message = f"Failed to start icloudpd: {exc}"
                return self.status()

            self._proc = proc
            reader = threading.Thread(
                target=self._read_stream,
                args=(proc,),
                daemon=True,
            )
            self._reader_thread = reader
            reader.start()

        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if self._two_fa_event.is_set() or self._done_event.is_set():
                break
            time.sleep(0.1)

        return self.status()

    def submit_2fa_code(self, code: str) -> dict:
        clean_code = code.strip()
        if not clean_code:
            with self._lock:
                self.last_message = "2FA code cannot be empty"
                return self.status()

        with self._lock:
            proc = self._proc
            if proc is None or proc.poll() is not None:
                self.state = AuthState.AUTH_REQUIRED
                self.last_message = "No active 2FA prompt; click Run Auth Check first"
                return self.status()

            if proc.stdin is None or proc.stdin.closed:
                self.state = AuthState.ERROR
                self.last_message = "Process stdin unavailable"
                return self.status()

            self._two_fa_event.clear()
            self._done_event.clear()
            try:
                proc.stdin.write(f"{clean_code}\n".encode("utf-8"))
                proc.stdin.flush()
            except OSError as exc:
                self.state = AuthState.ERROR
                self.last_message = f"Failed to submit 2FA code: {exc}"
                return self.status()

            self.last_message = "Submitting 2FA code..."

        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if self._done_event.is_set() or self._two_fa_event.is_set():
                break
            time.sleep(0.15)

        return self.status()

    def status(self) -> dict:
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None
            return {
                "state": self.state.value,
                "running": running,
                "message": self.last_message,
                "recent_output": self._output_lines[-20:],
            }