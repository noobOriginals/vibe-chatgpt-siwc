from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None

PLUGIN_ROOT = Path(__file__).resolve().parent
PLUGIN_DATA = Path(
    os.environ.get("PLUGIN_DATA", str(PLUGIN_ROOT / ".data"))
).expanduser()
PORT = int(os.environ.get("SIWC_PORT", "8765"))
CREDENTIALS = Path(
    os.environ.get(
        "SIWC_CREDENTIALS", "~/.config/vibe-siwc-gateway/credentials.json"
    )
).expanduser()
STATE_PATH = PLUGIN_DATA / "gateway-state.json"
LOCK_PATH = PLUGIN_DATA / "gateway.lock"
LOG_PATH = PLUGIN_DATA / "gateway.log"


def health_url() -> str:
    return f"http://127.0.0.1:{PORT}/health"


def healthy() -> bool:
    try:
        with urllib.request.urlopen(health_url(), timeout=0.5) as response:
            return response.status == 200 and json.loads(response.read()) == {"ok": True}
    except (OSError, ValueError, json.JSONDecodeError):
        return False


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def owned_process(pid: int) -> bool:
    if not pid_alive(pid):
        return False
    proc_cmdline = Path(f"/proc/{pid}/cmdline")
    try:
        command = proc_cmdline.read_bytes()
    except OSError:
        return True
    return b"siwc_gateway" in command


def default_state() -> dict[str, Any]:
    return {"pid": None, "owned": False, "sessions": []}


def load_state() -> dict[str, Any]:
    try:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default_state()
    if not isinstance(state, dict):
        raise RuntimeError("The gateway state file is invalid")
    state.setdefault("pid", None)
    state.setdefault("owned", False)
    state.setdefault("sessions", [])
    return state


def save_state(state: dict[str, Any]) -> None:
    PLUGIN_DATA.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=".gateway-state-", dir=PLUGIN_DATA
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(state, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, STATE_PATH)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextmanager
def locked_state() -> Iterator[dict[str, Any]]:
    PLUGIN_DATA.mkdir(parents=True, exist_ok=True)
    with LOCK_PATH.open("a+") as lock:
        if fcntl is not None:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            state = load_state()
            yield state
            save_state(state)
        finally:
            if fcntl is not None:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def launch_gateway() -> subprocess.Popen[bytes]:
    environment = os.environ.copy()
    python_path = str(PLUGIN_ROOT / "python")
    if environment.get("PYTHONPATH"):
        python_path += os.pathsep + environment["PYTHONPATH"]
    environment["PYTHONPATH"] = python_path
    environment["SIWC_PORT"] = str(PORT)
    environment["SIWC_CREDENTIALS"] = str(CREDENTIALS)
    PLUGIN_DATA.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a") as log:
        return subprocess.Popen(
            [
                sys.executable,
                "-m",
                "siwc_gateway",
                "--port",
                str(PORT),
                "--credentials",
                str(CREDENTIALS),
            ],
            cwd=PLUGIN_ROOT,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )


def stop_owned_process(state: dict[str, Any]) -> None:
    pid = state.get("pid")
    if state.get("owned") and isinstance(pid, int) and owned_process(pid):
        try:
            os.kill(pid, 15)
        except ProcessLookupError:
            pass
    state["pid"] = None
    state["owned"] = False


def start(session_id: str | None = None) -> None:
    with locked_state() as state:
        if session_id:
            sessions = state["sessions"]
            if session_id not in sessions:
                sessions.append(session_id)
        if healthy():
            if not state.get("owned"):
                state["pid"] = None
            return
        if state.get("owned"):
            stop_owned_process(state)
        process = launch_gateway()
        state["pid"] = process.pid
        state["owned"] = True
        save_state(state)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if healthy():
                return
            if process.poll() is not None:
                raise RuntimeError("The gateway process exited during startup")
            time.sleep(0.1)
        stop_owned_process(state)
        raise RuntimeError("The gateway did not become healthy within 15 seconds")


def stop(session_id: str | None = None) -> None:
    with locked_state() as state:
        if session_id is None:
            state["sessions"] = []
        elif session_id in state["sessions"]:
            state["sessions"].remove(session_id)
        if state["sessions"]:
            return
        stop_owned_process(state)


def status() -> dict[str, Any]:
    with locked_state() as state:
        return {
            "healthy": healthy(),
            "owned": bool(state.get("owned")),
            "pid": state.get("pid"),
            "sessions": list(state.get("sessions", [])),
        }


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in {"start", "stop", "status"}:
        raise SystemExit("usage: gateway_process.py start|stop|status")
    raw = sys.stdin.read()
    payload = json.loads(raw) if raw.strip() else {}
    session_id = payload.get("session_id") if isinstance(payload, dict) else None
    command = sys.argv[1]
    if command == "start":
        start(session_id if isinstance(session_id, str) else None)
    elif command == "stop":
        stop(session_id if isinstance(session_id, str) else None)
    else:
        print(json.dumps(status()))


if __name__ == "__main__":
    main()
