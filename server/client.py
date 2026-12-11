#!/usr/bin/env python3
"""Talks to the Claude-Speak server, starting it (and building its Nix env) when needed.

Usage:
  client.py say SESSION        text on stdin
  client.py sound SESSION KIND KIND is done or error
  client.py stop               silence everything
  client.py warmup             build the env and start the server in the background
  client.py status             print the server status and mute state as JSON

Stdlib only: runs with the system python3. Each call returns once its request is
delivered (or dropped), so the plugin can keep messages in order.
"""
import fcntl
import json
import os
import shutil
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

SERVER_START_WAIT = 120


def log(msg):
    with open(common.CLIENT_LOG, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%H:%M:%S')} {msg}\n")


def setup_data_dir():
    os.makedirs(common.DATA_DIR, exist_ok=True)
    defaults = (
        (os.path.join(common.ROOT, "server", "pronunciations.tsv"), common.PRONUNCIATIONS_FILE),
        (os.path.join(common.ROOT, ".env.example"), common.ENV_FILES[0]),
    )
    for source, target in defaults:
        if not os.path.exists(target) and os.path.exists(source):
            shutil.copy(source, target)


def python():
    return os.path.join(common.ENV_LINK, "bin", "python")


def env_ready():
    return os.path.exists(python())


def build_env():
    """Build the server's Python env with Nix, once; other callers skip while it runs."""
    with open(os.path.join(common.DATA_DIR, "build.lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if env_ready():
            return
        log("building the server env with nix (first run, can take a while)")
        with open(common.BUILD_LOG, "ab") as out:
            # path: so it also builds from a plugin copy that is not a git checkout.
            subprocess.run(
                ["nix", "build", f"path:{common.ROOT}#server-env", "-o", common.ENV_LINK],
                stdin=subprocess.DEVNULL, stdout=out, stderr=out,
            )
        log("env ready" if env_ready() else f"env build failed, see {common.BUILD_LOG}")


def start_server():
    with open(common.SERVER_LOG, "ab") as out:
        subprocess.Popen(
            [python(), os.path.join(common.ROOT, "server", "server.py")],
            stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True,
        )


def try_send(request):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.connect(common.SOCK)
            s.sendall(json.dumps(request).encode("utf-8"))
        return True
    except OSError:
        return False


def send(request):
    """Deliver a request, starting the server if needed. Senders take turns, so
    while the server starts the earliest request still reaches it first."""
    with open(os.path.join(common.DATA_DIR, "send.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if try_send(request):
            return
        if not env_ready():
            # The first build takes minutes: start it, and drop this request.
            detach(["warmup"])
            log(f"dropped {request.get('type')}: server env not built yet")
            return
        start_server()
        deadline = time.monotonic() + SERVER_START_WAIT
        while time.monotonic() < deadline:
            time.sleep(0.5)
            if try_send(request):
                return
        log(f"dropped {request.get('type')}: server did not start, see {common.SERVER_LOG}")


def detach(args):
    subprocess.Popen(
        [sys.executable, os.path.abspath(__file__), *args],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def warmup():
    build_env()
    if env_ready() and not try_send({"type": "ping"}):
        start_server()


def status():
    try:
        with open(common.STATUS_FILE, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {"speaking": None, "voices": {}}
    state["muted"] = common.is_muted()
    state["envReady"] = env_ready()
    print(json.dumps(state))


def main():
    setup_data_dir()
    command, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("status", [])
    if command == "say":
        text = sys.stdin.read()
        if text.strip() and not common.is_muted():
            send({"type": "say", "session": args[0], "text": text})
    elif command == "sound":
        if not common.is_muted():
            send({"type": "sound", "session": args[0], "kind": args[1]})
    elif command == "stop":
        try_send({"type": "stop"})
    elif command == "warmup":
        if "--background" in args:
            detach(["warmup"])
        else:
            warmup()
    elif command == "status":
        status()
    else:
        sys.exit(f"unknown command: {command}")


if __name__ == "__main__":
    main()
