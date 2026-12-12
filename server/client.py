#!/usr/bin/env python3
"""Talks to the Claude-Speak server, starting it (and building its Nix env) when needed.

Usage:
  client.py say SESSION        text on stdin; prints the server's reply as JSON
  client.py sound SESSION KIND KIND is done or error
  client.py stop               silence everything
  client.py warmup             build the env and start the server in the background
  client.py status             print the server status and mute state as JSON
  client.py voice [SPEC]       list the voices, or make SPEC (a voice or blend) the main voice
  client.py speed [X]          show the speaking speed, or set it to X (common.SPEED_RANGE)
  client.py volume [N]         show the volume, or set it to N (1 to 100)
  client.py language [CODE]    list the languages, or set the reply language
  client.py try [MESSAGE] [VOICE [VOLUME [SPEED]]]
                               speak MESSAGE once with these settings, saving none

Stdlib only: runs with the system python3. Each call returns once its request is
delivered (or dropped), so the plugin can keep messages in order.
"""
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import voices  # noqa: E402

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


def flake_stamp():
    """Identifies the env the flake describes: it changes with flake.nix or flake.lock."""
    digest = hashlib.sha256()
    for name in ("flake.nix", "flake.lock"):
        with open(os.path.join(common.ROOT, name), "rb") as f:
            digest.update(f.read())
    return digest.hexdigest()


def env_stamp_file():
    return common.ENV_LINK + ".stamp"


def env_is_current():
    try:
        with open(env_stamp_file(), encoding="utf-8") as f:
            return env_ready() and f.read().strip() == flake_stamp()
    except OSError:
        return False


def env_ready():
    return os.path.exists(python())


def build_env():
    """Build the server's Python env with Nix, once; other callers skip while it runs."""
    with open(os.path.join(common.DATA_DIR, "build.lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if env_is_current():
            return
        log("building the server env with nix (can take a while the first time)")
        stamp = flake_stamp()
        with open(common.BUILD_LOG, "ab") as out:
            # path: so it also builds from a plugin copy that is not a git checkout.
            subprocess.run(
                ["nix", "build", f"path:{common.ROOT}#server-env", "-o", common.ENV_LINK],
                stdin=subprocess.DEVNULL, stdout=out, stderr=out,
            )
        if env_ready():
            with open(env_stamp_file(), "w", encoding="utf-8") as f:
                f.write(stamp)
            log("env ready")
        else:
            log(f"env build failed, see {common.BUILD_LOG}")


def start_server():
    with open(common.SERVER_LOG, "ab") as out:
        subprocess.Popen(
            [python(), os.path.join(common.ROOT, "server", "server.py")],
            stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True,
        )


def is_speak_server(script):
    """Whether `script` is a Claude-Speak server.py, of this copy or another."""
    folder = os.path.dirname(script)
    return (os.path.basename(script) == "server.py"
            and all(os.path.exists(os.path.join(folder, f)) for f in ("client.py", "text.py")))


def stale_servers():
    """Pids of servers for this data folder run from another copy of the code: an
    older plugin version still running after an update."""
    ours = os.path.realpath(os.path.join(common.ROOT, "server", "server.py"))
    pids = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                args = [a.decode(errors="replace") for a in f.read().split(b"\0")]
            with open(f"/proc/{pid}/environ", "rb") as f:
                environ = dict(e.decode(errors="replace").partition("=")[::2] for e in f.read().split(b"\0") if e)
        except OSError:
            continue
        script = os.path.realpath(args[1]) if len(args) > 1 and args[1] else ""
        home = environ.get("CLAUDE_SPEAK_HOME") or os.path.join(environ.get("HOME", ""), ".claude", "claude-speak")
        if script and script != ours and is_speak_server(script) and \
                os.path.realpath(home) == os.path.realpath(common.DATA_DIR):
            pids.append(int(pid))
    return pids


def retire_stale_servers():
    """Stop an outdated server so the next request starts this copy's."""
    pids = stale_servers()
    for pid in pids:
        log(f"stopping outdated server {pid}")
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    # Wait for them to exit: until then they hold the lock a new server needs.
    deadline = time.monotonic() + 10
    while any(os.path.exists(f"/proc/{pid}") for pid in pids) and time.monotonic() < deadline:
        time.sleep(0.1)


def try_send(request):
    """Deliver a request and return the server's reply, or None if it is not running."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.connect(common.SOCK)
            s.sendall(json.dumps(request).encode("utf-8"))
            s.shutdown(socket.SHUT_WR)
            s.settimeout(10)
            data = b"".join(iter(lambda: s.recv(65536), b""))
    except socket.timeout:
        return {}
    except OSError:
        return None
    try:
        reply = json.loads(data)
    except ValueError:
        return {}
    return reply if isinstance(reply, dict) else {}


def send(request):
    """Deliver a request, starting the server if needed, and return its reply ({}
    when dropped). Senders take turns, so while the server starts the earliest
    request still reaches it first."""
    with open(os.path.join(common.DATA_DIR, "send.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        retire_stale_servers()
        reply = try_send(request)
        if reply is not None:
            return reply
        if not env_is_current():
            # Build in the background: an outdated env keeps serving meanwhile.
            detach(["warmup"])
        if not env_ready():
            # A missing env takes minutes to build: drop this request.
            log(f"dropped {request.get('type')}: server env not built yet")
            return {}
        start_server()
        started = time.monotonic()
        deadline = started + SERVER_START_WAIT
        while time.monotonic() < deadline:
            time.sleep(0.5)
            reply = try_send(request)
            if reply is not None:
                return reply
            # A server that found the lock still held has exited: start another.
            # The lock keeps it to one, so a spare start is harmless.
            if time.monotonic() - started > 5:
                start_server()
                started = time.monotonic()
        log(f"dropped {request.get('type')}: server did not start, see {common.SERVER_LOG}")
        return {}


def detach(args):
    subprocess.Popen(
        [sys.executable, os.path.abspath(__file__), *args],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def warmup():
    retire_stale_servers()
    build_env()
    if env_ready() and try_send({"type": "ping"}) is None:
        start_server()


def status():
    try:
        with open(common.STATUS_FILE, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {"speaking": None, "voices": {}}
    state["muted"] = common.is_muted()
    state["envReady"] = env_ready()
    config = common.load_config()
    state["volume"] = round(common.volume(config) * 100)
    state["speed"] = common.speed(config)
    state["language"] = config["CLAUDE_SPEAK_LANGUAGE"]
    print(json.dumps(state))


def voice(args):
    """List the voices, or save SPEC as the main voice in the user's .env."""
    known = common.catalog()
    if not args:
        config = common.load_config()
        main, problem = common.main_voice(config, known)
        text = voices.describe(main, common.voice_tiers(config, known), known)
        print(f"Warning: {problem}; using {main}.\n{text}" if problem else text)
        return
    try:
        name = known.normalize("".join(args).strip().lower())
    except ValueError as e:
        sys.exit(f"Invalid voice: {e}. Run /speak voice to list them.")
    common.set_env_values(common.ENV_FILES[0], {"CLAUDE_SPEAK_VOICE": name},
                          disable=("CLAUDE_SPEAK_VOICES",))
    config = common.load_config()
    if config["CLAUDE_SPEAK_VOICE"] != name:
        sys.exit(f"Saved {name}, but CLAUDE_SPEAK_VOICE={config['CLAUDE_SPEAK_VOICE']} "
                 "from the environment or the repository's .env overrides it.")
    tiers = common.voice_tiers(config, known)
    print("\n".join([f"Main voice: {name}. The next conversation to speak gets it; each other",
                     "one a random free voice from the first of these groups that has one:",
                     *voices.describe_tiers(tiers)]))


def save_setting(key, value):
    """Save a setting in the user's .env; exit with a message if something overrides it."""
    common.set_env_values(common.ENV_FILES[0], {key: value})
    config = common.load_config()
    if config[key] != value:
        sys.exit(f"Saved {key}={value}, but {key}={config[key]} "
                 "from the environment or the repository's .env overrides it.")


def volume(args):
    if not args:
        config = common.load_config()
        print(f"Volume: {round(common.volume(config) * 100)}. Set it with /speak volume <1-100>.")
        return
    value = "".join(args).strip()
    if not value.isdigit() or not 1 <= int(value) <= 100:
        sys.exit(f"Volume must be a whole number from 1 to 100, not {value!r}.")
    save_setting("CLAUDE_SPEAK_VOLUME", str(int(value)))
    print(f"Volume: {int(value)}. It applies from the next sentence"
          " (from the next message with the Windows player).")


def speed(args):
    low, high = common.SPEED_RANGE
    if not args:
        value = common.speed(common.load_config())
        print(f"Speed: {value:g}. Set it with /speak speed <{low:g}-{high:g}>; 1 is normal.")
        return
    text = "".join(args).strip()
    try:
        value = float(text)
    except ValueError:
        value = float("nan")
    if not low <= value <= high:
        sys.exit(f"Speed must be a number from {low:g} to {high:g} (1 is normal), not {text!r}.")
    value = round(value, 2)
    save_setting("CLAUDE_SPEAK_SPEED", f"{value:g}")
    print(f"Speed: {value:g}. It applies from the next message.")


def usage(syntax, *examples):
    """The Usage section every command with parameters prints: syntax, then examples."""
    return "\n".join(["Usage:", *(f"    {line}" for line in (syntax, *examples))])


TRY_USAGE = usage("/speak try [message] ?[voice] ?[volume] ?[speed]",
                  '/speak try "Nice to meet you !" zf_xiaoxiao 0.5',
                  '/speak try "Let\'s get it done !" am_adam 1.0 1.5',
                  '/speak try "Hello, this is how I sound" af_heart:0.7,zf_xiaoxiao:0.3')
TRY_MESSAGE = "Hello! This is how I sound at this volume and speed."
# A word shaped like a voice spec (af_bella, v1.1-zh/zf_001, af_heart:0.7,af_bella:0.3):
# when it does not name a voice, it is a typo rather than part of the message.
VOICE_SHAPE = re.compile(r"^([\w.-]+/)?[a-z]{2}_\w+(:[\d.]+)?(,.+)?$", re.IGNORECASE)


def parse_try(args, known, config):
    """(message, voice, volume, speed) from `try` arguments. The settings are the last
    words: a voice, then up to two numbers, volume and speed; numbers count as settings
    only right after a voice. What is left out comes from `config`. Raises ValueError
    with a message for the user."""
    words = list(args)
    voice, numbers = None, []
    for count in (2, 1, 0):
        if len(words) <= count:
            continue
        try:
            tail = [float(w) for w in words[len(words) - count:]]
        except ValueError:
            continue
        candidate = words[-count - 1]
        try:
            voice = known.normalize(candidate.lower())
        except ValueError as e:
            if VOICE_SHAPE.match(candidate):
                raise ValueError(f"Invalid voice: {e}. Run /speak voice to list them.\n{TRY_USAGE}") from None
            continue
        numbers, words = tail, words[:-count - 1]
        break
    if voice is None:
        voice = common.main_voice(config, known)[0]
    volume = numbers[0] if numbers else common.volume(config)
    speed = numbers[1] if len(numbers) > 1 else common.speed(config)
    low, high = common.SPEED_RANGE
    if not 0.01 <= volume <= 1:
        raise ValueError(f"Volume must be from 0.01 to 1, not {volume:g}.\n{TRY_USAGE}")
    if not low <= speed <= high:
        raise ValueError(f"Speed must be from {low:g} to {high:g}, not {speed:g}.\n{TRY_USAGE}")
    message = " ".join(words).strip()
    if len(message) >= 2 and message[0] == message[-1] and message[0] in "\"'":
        message = message[1:-1].strip()
    return message or TRY_MESSAGE, voice, round(volume, 2), round(speed, 2)


def try_voice(args):
    config = common.load_config()
    known = common.catalog()
    try:
        message, voice, volume, speed = parse_try(args, known, config)
    except ValueError as e:
        sys.exit(str(e))
    reply = send({"type": "try", "voice": voice, "volume": volume, "speed": speed, "text": message})
    if "error" in reply:
        sys.exit(f"Could not try {voice}: {reply['error']}.")
    if "voice" not in reply:
        sys.exit("Could not play the sample: the server is not ready"
                 " (the voice environment may still be building). Try again in a moment.")
    current = (common.main_voice(config, known)[0], round(common.volume(config), 2), common.speed(config))
    keep = [f"  /speak {cmd}" for cmd, value, now in (
        (f"voice {voice}", voice, current[0]),
        (f"volume {max(1, round(volume * 100))}", volume, current[1]),
        (f"speed {speed:g}", speed, current[2]),
    ) if value != now]
    print("\n".join([f"Trying {voice} at volume {volume:g} and speed {speed:g}.",
                     *(["To keep these settings:", *keep] if keep else ["These are your current settings."]),
                     *([TRY_USAGE] if not args else [])]))


def language(args):
    if not args:
        print(voices.describe_languages(common.load_config()["CLAUDE_SPEAK_LANGUAGE"]))
        return
    value = "".join(args).strip().lower()
    letter = voices.language_letter(value)
    if value != "auto" and letter is None:
        sys.exit(f"Unknown language: {value}. Run /speak language to list them.")
    if letter:
        value = voices.LANGUAGES[letter][0].lower()
    save_setting("CLAUDE_SPEAK_LANGUAGE", value)
    name = voices.LANGUAGES[letter][1] if letter else "English (auto)"
    print(f"Reply language: {value}, read as {name}. It applies from the next message;"
          " the voice keeps its own accent.")


def main():
    setup_data_dir()
    command, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("status", [])
    if command == "say":
        text = sys.stdin.read()
        reply = {}
        if text.strip() and not common.is_muted():
            reply = send({"type": "say", "session": args[0], "text": text})
        print(json.dumps(reply))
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
    elif command == "voice":
        voice(args)
    elif command == "speed":
        speed(args)
    elif command == "volume":
        volume(args)
    elif command == "language":
        language(args)
    elif command == "try":
        try_voice(args)
    else:
        sys.exit(f"unknown command: {command}")


if __name__ == "__main__":
    main()
