"""Change only a saved title's trailing metrics via local Codex App Server."""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
from pathlib import Path
from typing import Callable

from . import __version__


_METRICS = re.compile(r" · (?:≈[0-9]+(?:\.[0-9]+)?|--) tok/s · TTFT (?:≈?[0-9]+(?:\.[0-9]+)?m?s|--)\Z")


def _codex() -> Path:
    runtime = Path(os.environ.get("CODEX_APP_RUNTIME_CLI_PATH", ""))
    if runtime.is_absolute() and runtime.is_file():
        return runtime
    # Don't let the hook's project working directory supply a codex.exe.
    for folder in os.get_exec_path():
        directory = Path(folder)
        if not directory.is_absolute() or directory.resolve() == Path.cwd().resolve():
            continue
        cli = directory / ("codex.exe" if os.name == "nt" else "codex")
        if cli.is_file() and os.access(cli, os.X_OK):
            return cli
    raise FileNotFoundError("Codex CLI unavailable")


def _rpc(process, method: str, params: dict, request_id: int | None = None) -> dict:
    request = {"method": method, "params": params}
    if request_id is not None:
        request["id"] = request_id
    process.stdin.write(json.dumps(request).encode() + b"\n")
    process.stdin.flush()
    if request_id is None:
        return {}
    for line in process.stdout:
        response = json.loads(line)
        if "method" in response or response.get("id") != request_id:
            continue
        if "error" in response or "result" not in response:
            raise OSError("Codex title request failed")
        return response["result"]
    raise OSError("Codex App Server closed")


def update_title(key: str, path: Path, suffix: str, still_current: Callable[[], bool]) -> bool:
    """Never use a preview, a recent thread, or a title from a different rollout."""
    with subprocess.Popen(
        [str(_codex()), "app-server", "--stdio"], cwd=Path.home(),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        timer = threading.Timer(6, process.kill)
        timer.start()
        try:
            _rpc(process, "initialize", {"clientInfo": {"name": "agents-usage-statusbar", "version": __version__}}, 1)
            _rpc(process, "initialized", {})
            thread = _rpc(process, "thread/read", {"threadId": key, "includeTurns": False}, 2)["thread"]
            if (thread.get("id") != key or thread.get("parentThreadId") or thread.get("ephemeral")
                    or not thread.get("path") or not path.samefile(thread["path"])):
                return False
            name = thread.get("name")
            if not isinstance(name, str):
                return False
            base = _METRICS.sub("", name)
            if not base.strip() or base + suffix == name or not still_current():
                return False
            _rpc(process, "thread/name/set", {"threadId": key, "name": base + suffix}, 3)
            return True
        finally:
            try:
                process.stdin.close()
                process.wait(timeout=1)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
            finally:
                timer.cancel()
