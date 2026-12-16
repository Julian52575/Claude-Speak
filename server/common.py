"""Paths and configuration shared by the client and the server (stdlib only)."""
import os

import voices

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("CLAUDE_SPEAK_HOME") or os.path.expanduser("~/.claude/claude-speak")
SOCK = os.path.join(DATA_DIR, "tts.sock")
# Settings: the user's .env, then the repository's own .env (for development).
ENV_FILES = (os.path.join(DATA_DIR, ".env"), os.path.join(ROOT, ".env"))
MODE_FILE = os.path.join(DATA_DIR, "mode")
# Retired by MODE_FILE; still read when no mode is set.
MUTE_FILE = os.path.join(DATA_DIR, "mute")
MODES = ("quiet", "brief", "present", "conversation")
STATUS_FILE = os.path.join(DATA_DIR, "status.json")
PRONUNCIATIONS_FILE = os.path.join(DATA_DIR, "pronunciations.tsv")
# Extra voice sources, in the format of server/sources.json.
SOURCES_FILE = os.path.join(DATA_DIR, "sources.json")
ENV_LINK = os.path.join(DATA_DIR, "env")
SERVER_LOG = os.path.join(DATA_DIR, "server.log")
CLIENT_LOG = os.path.join(DATA_DIR, "client.log")
BUILD_LOG = os.path.join(DATA_DIR, "build.log")

DEFAULTS = {
    # The main voice: the first conversation to speak gets it, the next ones a
    # random voice of its language, then of English, from the same source. A
    # blend such as "af_heart,af_bella" or "af_heart:0.7,af_bella:0.3" works too.
    "CLAUDE_SPEAK_VOICE": "zf_xiaoxiao",
    # Optional: an explicit, space-separated pool, used instead of the above: its
    # first voice is the main one, the others are picked at random.
    "CLAUDE_SPEAK_VOICES": "",
    # auto prefers paplay (WSL included, through WSLg); or windows, or paplay.
    "CLAUDE_SPEAK_PLAYER": "auto",
    # paplay's buffer in milliseconds: each sentence waits about a third of it to
    # drain, but a small one crackles through WSLg.
    "CLAUDE_SPEAK_LATENCY_MS": "1000",
    # CPU threads for synthesis: on every core, playback crackles.
    "CLAUDE_SPEAK_THREADS": "4",
    # Speaking speed, within SPEED_RANGE; 1.0 is normal.
    "CLAUDE_SPEAK_SPEED": "1.0",
    # Loudness of the speech and sounds, 1 to 100.
    "CLAUDE_SPEAK_VOLUME": "100",
    # The language replies are written in, which sets how text is pronounced:
    # auto (English, British for a British voice) or a code such as fr or ja.
    "CLAUDE_SPEAK_LANGUAGE": "auto",
    # Seconds of silence between two messages; sentences of one message flow on.
    "CLAUDE_SPEAK_PAUSE": "2.0",
    # Seconds of silence after each sentence of a message.
    "CLAUDE_SPEAK_SENTENCE_PAUSE": "0.45",
    # Seconds of silence added to the pause at a comma, semicolon or colon
    # (English only: other languages give no word timings).
    "CLAUDE_SPEAK_COMMA_PAUSE": "0.15",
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


# Kokoro sounds slurred below and garbled above this range.
SPEED_RANGE = (0.5, 2.0)


def catalog():
    """Every known voice: the built-in sources, then the user's SOURCES_FILE."""
    return voices.Catalog.load(SOURCES_FILE)


def main_voice(config, known):
    """The main voice as written in `known` (a Catalog), and an error message when
    the configured one is invalid and the default stands in for it."""
    configured = config["CLAUDE_SPEAK_VOICE"] or DEFAULTS["CLAUDE_SPEAK_VOICE"]
    try:
        return known.normalize(configured), None
    except ValueError as e:
        return DEFAULTS["CLAUDE_SPEAK_VOICE"], f"CLAUDE_SPEAK_VOICE={configured} is not valid: {e}"


def voice_tiers(config, known=None):
    """The voice tiers conversations pick from (voices.tiers_for); an explicit pool
    is two tiers: its first voice, then the others."""
    explicit = config["CLAUDE_SPEAK_VOICES"].split()
    if explicit:
        return [explicit[:1], explicit[1:]]
    known = known or catalog()
    return voices.tiers_for(main_voice(config, known)[0], known)


def set_env_values(path, values, disable=()):
    """Set `values` in the .env at `path`, keeping its other lines and comments, and
    comment out any setting named in `disable`."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        lines = []
    pending = dict(values)
    out = []
    for line in lines:
        key = line.strip().removeprefix("export ").partition("=")[0].strip()
        if line.lstrip().startswith("#") or "=" not in line:
            out.append(line)
        elif key in pending:
            out.append(f"{key}={pending.pop(key)}")
        elif key in values:
            continue  # a duplicate of a key already set above
        elif key in disable:
            out.append(f"# {line.strip()}  (turned off: the main voice decides the pool)")
        else:
            out.append(line)
    out += [f"{key}={value}" for key, value in pending.items()]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    os.replace(tmp, path)


def number(config, key):
    try:
        return float(config[key])
    except (KeyError, ValueError):
        return float(DEFAULTS[key])


def speed(config):
    """The speaking speed, kept within SPEED_RANGE."""
    return min(max(number(config, "CLAUDE_SPEAK_SPEED"), SPEED_RANGE[0]), SPEED_RANGE[1])


def volume(config):
    """The volume as a gain from 0.01 to 1.0."""
    return min(max(number(config, "CLAUDE_SPEAK_VOLUME"), 1.0), 100.0) / 100


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip().lower()
    except OSError:
        return ""


def mode():
    """The speaking mode; without a mode file, the retired mute file decides."""
    value = _read(MODE_FILE)
    if value in MODES:
        return value
    return "quiet" if _read(MUTE_FILE) in ("on", "1", "true", "yes") else "brief"


def is_muted():
    return mode() == "quiet"
