"""Paths and configuration shared by the client and the server (stdlib only)."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("CLAUDE_SPEAK_HOME") or os.path.expanduser("~/.claude/claude-speak")
SOCK = os.path.join(DATA_DIR, "tts.sock")
# Settings: the user's .env, then the repository's own .env (for development).
ENV_FILES = (os.path.join(DATA_DIR, ".env"), os.path.join(ROOT, ".env"))
MUTE_FILE = os.path.join(DATA_DIR, "mute")
STATUS_FILE = os.path.join(DATA_DIR, "status.json")
PRONUNCIATIONS_FILE = os.path.join(DATA_DIR, "pronunciations.tsv")
ENV_LINK = os.path.join(DATA_DIR, "env")
SERVER_LOG = os.path.join(DATA_DIR, "server.log")
CLIENT_LOG = os.path.join(DATA_DIR, "client.log")
BUILD_LOG = os.path.join(DATA_DIR, "build.log")

DEFAULTS = {
    # Space-separated pool; each conversation takes the first voice not in use.
    # A voice may be a blend such as "af_heart,af_bella".
    "CLAUDE_SPEAK_VOICES": "zf_xiaoxiao zf_xiaobei zf_xiaoni zf_xiaoyi",
    # auto prefers paplay (WSL included, through WSLg); or windows, or paplay.
    "CLAUDE_SPEAK_PLAYER": "auto",
    "CLAUDE_SPEAK_SPEED": "1.0",
    # Seconds of silence between two messages; sentences of one message flow on.
    "CLAUDE_SPEAK_PAUSE": "2.0",
    # WAV files; empty or missing means no sound.
    "CLAUDE_SPEAK_DONE_SOUND": "",
    "CLAUDE_SPEAK_ERROR_SOUND": "",
    # The server exits after this long without requests, freeing ~1.5 GB of RAM.
    "CLAUDE_SPEAK_IDLE_MINUTES": "30",
}


def load_config():
    """Defaults, overridden by each .env in ENV_FILES in turn, then by the environment."""
    config = dict(DEFAULTS)
    for path in ENV_FILES:
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, _, value = line.removeprefix("export ").partition("=")
                    config[key.strip()] = value.strip().strip("\"'")
        except OSError:
            pass
    for key in DEFAULTS:
        if key in os.environ:
            config[key] = os.environ[key]
    return config


def number(config, key):
    try:
        return float(config[key])
    except (KeyError, ValueError):
        return float(DEFAULTS[key])


def is_muted():
    try:
        with open(MUTE_FILE, encoding="utf-8") as f:
            return f.read().strip().lower() in ("on", "1", "true", "yes")
    except OSError:
        return False
