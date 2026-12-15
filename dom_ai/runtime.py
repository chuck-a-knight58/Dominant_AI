"""Start the local model server described by a profile's "runtime" block.

The rest of the app never depends on this module: it only needs the server's
URL (the profile's base_url). Profiles without a runtime block (hosted models)
have nothing to start.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

from .llm import get_profile, load_model, ModelError

RUNTIMES = {"llama_server": "llama-server"}


def server_command(profile_name: str | None = None) -> list[str]:
    name, profile = get_profile(profile_name)
    rt = profile.get("runtime")
    if not rt:
        raise ModelError(f"profile {name!r} has no local runtime (it's a hosted model)")
    exe_name = RUNTIMES.get(rt.get("kind"))
    if not exe_name:
        raise ModelError(f"profile {name!r}: unknown runtime kind {rt.get('kind')!r}")
    exe = shutil.which(exe_name)
    if not exe:
        raise ModelError(f"{exe_name} not found; install it with: brew install llama.cpp")
    model_path = Path(os.path.expanduser(rt["model_path"]))
    if not model_path.is_file():
        raise ModelError(f"model file not found: {model_path}")
    return [exe, "-m", str(model_path), "--host", rt.get("host", "127.0.0.1"),
            "--port", str(rt.get("port", 8080)), *rt.get("args", [])]


def serve(profile_name: str | None = None) -> int:
    """Run the server in the foreground until Ctrl-C."""
    cmd = server_command(profile_name)
    print("Starting:", " ".join(cmd), flush=True)
    try:
        return subprocess.call(cmd)
    except KeyboardInterrupt:
        return 0


def wait_until_ready(profile_name: str | None = None, timeout_s: float = 600) -> tuple[bool, str]:
    model = load_model(profile_name)
    deadline = time.monotonic() + timeout_s
    ok, detail = model.health()
    while not ok and time.monotonic() < deadline:
        time.sleep(2)
        ok, detail = model.health()
    return ok, detail
