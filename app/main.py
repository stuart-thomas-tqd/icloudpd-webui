import html
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .auth_runner import AuthManager, AuthState
from .config_store import CONFIG_PATH, ConfigStore
from .sync_runner import SyncManager

DEFAULT_COOKIE_DIR = os.getenv("ICLOUDPD_COOKIE_DIR", "/config")
DEFAULT_DATA_DIR = os.getenv("ICLOUD_DATA_DIR", "/data/icloud")

app = FastAPI(title="icloudpd Web UI", version="0.1.0")

config_store = ConfigStore(CONFIG_PATH)
auth_mgr = AuthManager()
sync_mgr = SyncManager()


def _active_output(auth_status: dict[str, Any], sync_status: dict[str, Any]) -> dict[str, Any]:
    sync_active = (
        sync_status.get("running")
        or sync_status.get("state") != "idle"
        or sync_status.get("last_line_at") is not None
    )
    if sync_active:
        return {
            "source": "sync",
            "lines": sync_status.get("recent_output", []),
        }
    return {
        "source": "auth",
        "lines": auth_status.get("recent_output", []),
    }


def _collect_status() -> dict[str, Any]:
    cfg = config_store.get()
    auth_status = auth_mgr.status()
    sync_status = sync_mgr.status()
    output = _active_output(auth_status, sync_status)

    data_dir = Path(cfg.icloud_data_dir or DEFAULT_DATA_DIR)
    cookie_dir = Path(DEFAULT_COOKIE_DIR)

    file_count = 0
    total_bytes = 0
    if data_dir.exists():
        for root, _, files in os.walk(data_dir):
            for name in files:
                p = Path(root) / name
                try:
                    total_bytes += p.stat().st_size
                    file_count += 1
                except OSError:
                    pass

    return {
        "configured": bool(cfg.icloud_username and cfg.icloud_password),
        "has_password": bool(cfg.icloud_password),
        "has_telegram_token": bool(cfg.telegram_bot_token),
        "username": cfg.icloud_username,
        "data_dir": str(data_dir),
        "cookie_dir": str(cookie_dir),
        "cookie_dir_exists": cookie_dir.exists(),
        "telegram_chat_id": cfg.telegram_chat_id,
        "webui_auth_url": cfg.webui_auth_url,
        "file_count": file_count,
        "total_bytes": total_bytes,
        "auth": auth_status,
        "sync": sync_status,
        "output": output,
    }


def _layout(title: str, active_nav: str, body_html: str, extra_script: str = "") -> str:
    esc = html.escape
    home_cls = "active" if active_nav == "home" else ""
    settings_cls = "active" if active_nav == "settings" else ""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{esc(title)} - icloudpd Web UI</title>
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 960px; margin: 2rem auto; padding: 0 1rem; }}
    nav {{ display: flex; gap: 1rem; margin-bottom: 1.5rem; border-bottom: 1px solid #ddd; padding-bottom: 0.75rem; }}
    nav a {{ text-decoration: none; color: #444; font-weight: 500; }}
    nav a.active {{ color: #000; text-decoration: underline; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 1rem; }}
    .card {{ border: 1px solid #ccc; border-radius: 6px; padding: 1rem; }}
    pre {{ background: #111; color: #eee; padding: 1rem; border-radius: 6px; overflow: auto; max-height: 360px; }}
    form.inline {{ display: inline-flex; gap: 0.5rem; flex-wrap: wrap; align-items: center; }}
    label {{ display: block; margin-top: 0.75rem; font-size: 0.9rem; }}
    input[type="text"], input[type="password"] {{ width: 100%; box-sizing: border-box; padding: 0.45rem; }}
    .meta {{ color: #666; font-size: 0.85rem; }}
    .notice {{ background: #eef6ee; border: 1px solid #8bc38b; padding: 0.6rem 0.9rem; border-radius: 6px; margin-bottom: 1rem; }}
  </style>
</head>
<body>
  <nav>
    <a href="/" class="{home_cls}">Dashboard</a>
    <a href="/settings" class="{settings_cls}">Settings</a>
  </nav>
  {body_html}
  {extra_script}
</body>
</html>
"""


def _render_dashboard(status: dict[str, Any]) -> str:
    esc = html.escape
    auth = status["auth"]
    sync = status["sync"]
    output = status["output"]
    lines = "\n".join(esc(line) for line in output.get("lines", []))
    states = ", ".join(s.value for s in AuthState)

    body = f"""
  <h1>icloudpd Web UI</h1>
  <p class="meta">Auth states: {esc(states)}</p>

  <div class="grid">
    <div class="card">
      <h2>Auth ({esc(str(auth.get("state", "")))})</h2>
      <p>{esc(str(auth.get("message", "")))}</p>
      <form class="inline" method="post" action="/auth/check">
        <button type="submit">Run Auth Check</button>
      </form>
      <form class="inline" method="post" action="/auth/2fa" style="margin-top:0.5rem;">
        <input type="text" name="code" placeholder="2FA code" style="width:120px;">
        <button type="submit">Submit 2FA</button>
      </form>
    </div>

    <div class="card">
      <h2>Sync ({esc(str(sync.get("state", "")))})</h2>
      <p>{esc(str(sync.get("message", "")))}</p>
      <form class="inline" method="post" action="/sync/resume">
        <label style="display:inline-flex;gap:0.25rem;margin:0;">
          <input type="checkbox" name="dry_run" value="true"> Dry run
        </label>
        <button type="submit">Resume Sync</button>
      </form>
      <form class="inline" method="post" action="/sync/stop" style="margin-top:0.5rem;">
        <button type="submit">Stop Sync</button>
      </form>
    </div>

    <div class="card">
      <h2>Storage</h2>
      <p>Configured: {esc(str(status["configured"]))}</p>
      <p>Data dir: {esc(str(status["data_dir"]))}</p>
      <p>Files: {esc(str(status["file_count"]))} ({esc(str(status["total_bytes"]))} bytes)</p>
    </div>
  </div>

  <h2>Output (<span id="output-source">{esc(str(output.get("source", "")))}</span>)</h2>
  <pre id="output">{lines}</pre>
"""
    script = """
  <script>
    async function refreshStatus() {
      try {
        const res = await fetch('/api/status', { cache: 'no-store' });
        if (!res.ok) return;
        const data = await res.json();
        const out = data.output || {};
        document.getElementById('output-source').textContent = out.source || '';
        document.getElementById('output').textContent = (out.lines || []).join('\\n');
      } catch (_) {}
    }
    setInterval(refreshStatus, 2000);
  </script>
"""
    return _layout("Dashboard", "home", body, script)


def _render_settings(status: dict[str, Any], saved: bool = False) -> str:
    esc = html.escape
    notice = '<div class="notice">Settings saved.</div>' if saved else ""
    pw_state = "Set" if status["has_password"] else "Not set"
    tg_state = "Set" if status["has_telegram_token"] else "Not set"
    body = f"""
  <h1>Settings</h1>
  {notice}
  <form method="post" action="/settings">
    <label>Apple ID <input type="text" name="username" value="{esc(str(status["username"] or ""))}"></label>
    <label>Password <span class="meta">({pw_state})</span>
      <input type="password" name="password" autocomplete="new-password" placeholder="Leave blank to keep existing">
    </label>
    <label>Data dir <input type="text" name="data_dir" value="{esc(str(status["data_dir"]))}"></label>
    <label>Telegram Bot Token <span class="meta">({tg_state})</span>
      <input type="password" name="telegram_bot_token" autocomplete="off" placeholder="Leave blank to keep existing">
    </label>
    <label>Telegram Chat ID <input type="text" name="telegram_chat_id" value="{esc(str(status["telegram_chat_id"] or ""))}"></label>
    <label>WebUI Auth URL <input type="text" name="webui_auth_url" value="{esc(str(status["webui_auth_url"] or "http://localhost:8080"))}"></label>
    <button type="submit" style="margin-top:1rem;">Save Settings</button>
  </form>
"""
    return _layout("Settings", "settings", body)


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    return HTMLResponse(_render_dashboard(_collect_status()))


@app.get("/settings", response_class=HTMLResponse)
def settings_page(saved: bool = False) -> HTMLResponse:
    return HTMLResponse(_render_settings(_collect_status(), saved=saved))


@app.get("/api/status")
def api_status() -> JSONResponse:
    return JSONResponse(_collect_status())


@app.get("/api/sync/status")
def api_sync_status() -> JSONResponse:
    return JSONResponse(sync_mgr.status())


@app.post("/settings")
def save_settings(
    username: str = Form(""),
    password: str = Form(""),
    data_dir: str = Form(DEFAULT_DATA_DIR),
    telegram_bot_token: str = Form(""),
    telegram_chat_id: str = Form(""),
    webui_auth_url: str = Form("http://localhost:8080"),
) -> RedirectResponse:
    current = config_store.get()
    config_store.update(
        icloud_username=username.strip(),
        icloud_password=password if password else None,
        icloud_data_dir=data_dir.strip() or DEFAULT_DATA_DIR,
        telegram_bot_token=telegram_bot_token if telegram_bot_token.strip() else None,
        telegram_chat_id=telegram_chat_id.strip() or current.telegram_chat_id,
        webui_auth_url=webui_auth_url.strip() or current.webui_auth_url or "http://localhost:8080",
    )
    return RedirectResponse(url="/settings?saved=1", status_code=303)


@app.post("/auth/check")
def auth_check() -> RedirectResponse:
    cfg = config_store.get()
    if sync_mgr.status().get("running"):
        sync_mgr.stop()
    auth_mgr.start_or_restart(
        username=cfg.icloud_username,
        password=cfg.icloud_password,
        cookie_dir=DEFAULT_COOKIE_DIR,
    )
    return RedirectResponse(url="/", status_code=303)


@app.post("/auth/2fa")
def auth_2fa(code: str = Form("")) -> RedirectResponse:
    auth_mgr.submit_2fa_code(code)
    return RedirectResponse(url="/", status_code=303)


@app.post("/sync/resume")
def sync_resume(dry_run: bool = Form(False)) -> RedirectResponse:
    cfg = config_store.get()
    sync_mgr.resume_sync(
        username=cfg.icloud_username,
        password=cfg.icloud_password,
        data_dir=cfg.icloud_data_dir or DEFAULT_DATA_DIR,
        cookie_dir=DEFAULT_COOKIE_DIR,
        dry_run=dry_run,
        auth_manager=auth_mgr,
    )
    return RedirectResponse(url="/", status_code=303)


@app.post("/sync/stop")
def sync_stop() -> RedirectResponse:
    sync_mgr.stop()
    return RedirectResponse(url="/", status_code=303)