"""Claude-Speak TTS server: Kokoro voices, played through Windows audio under WSL
or through paplay (PulseAudio, PipeWire) on Linux; see players.py.

Keeps the model loaded so speech starts quickly. Clients send one JSON object per
connection on a Unix socket, then read one JSON object back:
  {"type": "say", "session": id, "text": text}    speak text; answers
                                                  {"refused": reason} when no voice is free
  {"type": "sound", "session": id, "kind": kind}  play the configured done/error sound
  {"type": "stop"}                                silence everything
  {"type": "try", "voice": spec, "text": text, "volume": gain, "speed": x}
                                                  speak text now with these settings,
                                                  saving none; what it cut off resumes
                                                  after it and CLAUDE_SPEAK_PAUSE
While anything is queued or playing, requests from that conversation are queued
and requests from any other conversation are ignored. Each conversation gets its
own voice: the main voice first, then a random free one (common.voice_tiers).
Each voice source (voices.Catalog) has its own model, loaded when first used.
"""
import collections
import fcntl
import json
import os
import queue
import signal
import socket
import sys
import tempfile
import threading
import time
import warnings

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import players  # noqa: E402
import text as speech_text  # noqa: E402
import voices  # noqa: E402

os.makedirs(common.DATA_DIR, exist_ok=True)
# Held for the server's lifetime, taken before the slow model load: a second
# copy started meanwhile exits here instead of competing for the socket.
_lock_file = open(os.path.join(common.DATA_DIR, "server.lock"), "w")
try:
    fcntl.flock(_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    sys.exit(0)
# Turn SIGTERM into SystemExit so the socket cleanup in main() runs.
signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

warnings.filterwarnings("ignore")

# Synthesis on every core starves the audio path, which then crackles (WSLg); a
# lower priority does not help. Set before the imports, which read it.
THREADS = max(1, min(int(common.number(common.load_config(), "CLAUDE_SPEAK_THREADS")), os.cpu_count() or 1))
os.environ["OMP_NUM_THREADS"] = os.environ["MKL_NUM_THREADS"] = str(THREADS)

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
import torch  # noqa: E402
from huggingface_hub import hf_hub_download  # noqa: E402
from kokoro import KModel, KPipeline  # noqa: E402

torch.set_num_threads(THREADS)

SAMPLE_RATE = 24000
WAV_MAX_AGE = 10 * 60
LOG_KEEP_LINES = 500
# Sentences are synthesized one at a time so the first is heard sooner.
SENTENCE_SPLIT = r"(?<=[.!?])\s+"
# Kokoro pads each sentence with ~0.4 s of silence before and ~0.7 s after, which
# adds up to a long gap between sentences; the start keeps this much of it, the end
# CLAUDE_SPEAK_SENTENCE_PAUSE.
KEEP_LEAD = 0.05
# Kokoro has no pause setting: the pause it makes at these marks is lengthened.
COMMA_MARKS = (",", ";", ":")
# Token timestamps are approximate: silence goes in at the quietest point this
# close to the mark, so it does not cut into a word.
COMMA_SEARCH = 0.1

# source id -> KModel; (source id, language letter) -> KPipeline
models = {}
pipelines = {}
# (source id, voice spec) -> the voice tensor, blends weighted
packs = {}
wav_dir = tempfile.mkdtemp(prefix="claude-speak-")
lock = threading.Lock()
played = threading.Condition(lock)
generation = 0
player = None
# The player settings the player was made for.
player_choice = None
jobs = queue.Queue()
pending = 0
# Conversation whose speech is queued or playing.
speaker = None
# Clips sent to the player that have not finished, oldest first: a sample takes
# them back when it cuts in and gives them back after it.
in_flight = collections.deque()
held = []
# The sample (/speak try) playing or being made, and whether it has cut in.
current_try = None
sample_cut_in = False
# One sentence is synthesized at a time, so a sample can be made during a message.
synth_lock = threading.Lock()
# path -> gain for clips played at their own volume instead of the configured one.
clip_gains = {}
# Clips sent to the player that have not finished playing yet.
clips_playing = 0
# When the player last finished a clip.
last_clip_end = 0.0
# session -> {"voice": name, "last": time}
sessions = {}
# The tiers the assignments in `sessions` were made from.
sessions_tiers = None
config = common.load_config()
catalog = common.catalog()


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def plugin_version():
    try:
        with open(os.path.join(common.ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            return json.load(f).get("version", "unknown")
    except (OSError, ValueError):
        return "unknown"


VERSION = plugin_version()


def write_status():
    status = {
        "pid": os.getpid(),
        "version": VERSION,
        "root": common.ROOT,
        "speaking": speaker if is_busy() else None,
        "voices": {s: v["voice"] for s, v in sessions.items()},
    }
    tmp = common.STATUS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(status, f)
    os.replace(tmp, common.STATUS_FILE)


def restart_player():
    """Called with `lock` held."""
    global player, player_choice, clips_playing
    if player and player.is_alive():
        player.stop()
    in_flight.clear()
    player_choice = player_settings()
    player = players.make_player(config["CLAUDE_SPEAK_PLAYER"], common.ENV_LINK, clip_done,
                                 player_exited, scaled, common.number(config, "CLAUDE_SPEAK_LATENCY_MS"))
    clips_playing = 0
    log(f"player: {type(player).__name__}")


def player_settings():
    return config["CLAUDE_SPEAK_PLAYER"], config["CLAUDE_SPEAK_LATENCY_MS"]


def clip_done(source):
    global clips_playing, last_clip_end
    with played:
        if source is player:
            clips_playing = max(0, clips_playing - 1)
            if in_flight:
                in_flight.popleft()
            last_clip_end = time.time()
            played.notify_all()
            if not is_busy():
                write_status()


def player_exited(source):
    global clips_playing
    with played:
        # A dead player plays nothing more.
        if source is player:
            clips_playing = 0
            in_flight.clear()
            played.notify_all()


def voice_for(session):
    """The conversation's voice: kept while it talks, else a free one (voices.pick);
    None when every voice is in use."""
    now = time.time()
    idle = common.number(config, "CLAUDE_SPEAK_IDLE_MINUTES") * 60
    if session in sessions:
        sessions[session]["last"] = now
        return sessions[session]["voice"]
    taken = {v["voice"] for s, v in sessions.items() if now - v["last"] < idle}
    voice = voices.pick(common.voice_tiers(config), taken)
    if voice is None:
        return None
    # The voice may still belong to a conversation idle past the limit.
    for s in [s for s, v in sessions.items() if v["voice"] == voice]:
        del sessions[s]
    sessions[session] = {"voice": voice, "last": now}
    log(f"voice {voice} for {str(session)[:8]}")
    return voice


def get_model(source):
    if source.id not in models:
        device = "cuda" if torch.cuda.is_available() else "cpu"
        weights = hf_hub_download(repo_id=source.repo, filename=source.model)
        models[source.id] = KModel(repo_id=source.repo, model=weights).to(device).eval()
        log(f"loaded model {source.repo}")
    return models[source.id]


def get_pipeline(source, lang):
    """The pipeline for a source's model in a language; one model serves every
    language of its source, as each would otherwise load its own copy."""
    key = (source.id, lang)
    if key not in pipelines:
        en_callable = None
        if lang == "z":
            # Kokoro v1.1's Chinese phonemizer drops English words unless given this.
            english = KPipeline(lang_code="a", repo_id=source.repo, model=False)
            en_callable = lambda text: next(english(text)).phonemes  # noqa: E731
        pipelines[key] = KPipeline(lang_code=lang, repo_id=source.repo, model=get_model(source),
                                   en_callable=en_callable)
    return pipelines[key]


def voice_pack(spec):
    """The source of a voice spec and its voice tensor: a blend is the weighted mean."""
    parts = catalog.parse(spec)
    source = catalog.sources[parts[0].source]
    key = (source.id, spec)
    if key not in packs:
        loaded = [torch.load(hf_hub_download(repo_id=source.repo, filename=f"voices/{p.name}.pt"),
                             weights_only=True) for p in parts]
        packs[key] = sum(w * pack for w, pack in zip(voices.normalized(parts), loaded))
    return source, packs[key]


def lang_for(voice):
    return voices.lang_for(voice, config["CLAUDE_SPEAK_LANGUAGE"])


def is_busy():
    """Whether a conversation's speech is queued or playing; a sample does not count."""
    return pending > 0 or bool(held) or (clips_playing > 0 and not sample_cut_in)


def wait_turn(gen, pause):
    """Hold the next message until the previous one and any sample ended, plus
    `pause` seconds. Called with `played` held."""
    while gen == generation and (current_try is not None or clips_playing > 0
                                 or time.time() < last_clip_end + pause):
        remaining = last_clip_end + pause - time.time()
        played.wait(None if current_try is not None or clips_playing > 0 else max(remaining, 0.01))


def scaled(path):
    """`path` at the volume set now: a scaled copy, or `path` itself at full volume."""
    try:
        gain = clip_gains.pop(path, None)
        if gain is None:
            gain = common.volume(common.load_config())
        if gain >= 1:
            return path
        audio, rate = sf.read(path)
        out = os.path.join(wav_dir, f"{time.time_ns()}-vol.wav")
        sf.write(out, audio * gain, rate)
        return out
    except Exception as e:
        log(f"volume not applied: {e!r}")
        return path


def send_clip(path):
    """Called with `played` held."""
    global clips_playing
    # A player that prepares clips applies the volume when each one starts.
    player.play(path if player.prepares else scaled(path))
    in_flight.append(path)
    clips_playing += 1


def play(path, gen, pause):
    with played:
        if pause is not None:
            wait_turn(gen, pause)
        while gen == generation and current_try is not None:
            played.wait()
        if gen != generation:
            return False
        send_clip(path)
    return True


def trim_silence(audio, tail):
    """`audio` with KEEP_LEAD seconds of silence before the voice and `tail` after it."""
    loud = np.nonzero(np.abs(audio) > 0.01 * np.abs(audio).max())[0]
    if len(loud) == 0:
        return audio
    start = max(loud[0] - int(KEEP_LEAD * SAMPLE_RATE), 0)
    end = loud[-1] + int(tail * SAMPLE_RATE)
    return np.pad(audio[start:end], (0, max(end - len(audio), 0)))


def quietest_point(audio, around):
    """The middle of the quietest 10 ms within COMMA_SEARCH seconds of `around`."""
    width = SAMPLE_RATE // 100
    reach = int(COMMA_SEARCH * SAMPLE_RATE)
    lo, hi = max(around - reach, 0), min(around + reach, len(audio))
    if hi - lo <= width:
        return around
    energy = np.convolve(np.abs(audio[lo:hi]), np.ones(width), mode="valid")
    return lo + int(np.argmin(energy)) + width // 2


def lengthen_commas(audio, tokens, extra):
    """Add `extra` seconds of silence in the middle of the pause at each comma mark.
    Only the English pipeline gives token timestamps; other languages are unchanged."""
    if extra <= 0 or not tokens:
        return audio
    marks = [int((t.start_ts + t.end_ts) / 2 * SAMPLE_RATE) for t in tokens
             if t.text in COMMA_MARKS and t.start_ts is not None and t.end_ts is not None]
    cuts = [quietest_point(audio, mark) for mark in marks if 0 < mark < len(audio)]
    if not cuts:
        return audio
    silence = np.zeros(int(extra * SAMPLE_RATE), dtype=audio.dtype)
    return np.insert(audio, np.repeat(cuts, len(silence)), np.tile(silence, len(cuts)))


def synthesize(text, voice, gen, speed):
    """Yield a WAV path and its length for each sentence of `text`."""
    with synth_lock:
        source, pack = voice_pack(voice)
        pipeline = get_pipeline(source, lang_for(voice))
    comma_pause = common.number(config, "CLAUDE_SPEAK_COMMA_PAUSE")
    sentence_pause = common.number(config, "CLAUDE_SPEAK_SENTENCE_PAUSE")
    chunks = pipeline(text, voice=pack, split_pattern=SENTENCE_SPLIT,
                      speed=lambda phonemes: speed * source.speed_factor(phonemes))
    while gen == generation:
        with synth_lock:
            result = next(chunks, None)
        if result is None:
            return
        audio = lengthen_commas(np.asarray(result.audio), result.tokens, comma_pause)
        audio = trim_silence(audio, sentence_pause)
        path = os.path.join(wav_dir, f"{time.time_ns()}.wav")
        sf.write(path, audio, SAMPLE_RATE)
        yield path, len(audio) / SAMPLE_RATE


def speak(text, voice, gen):
    # A job queued before a stop must not spend time synthesizing.
    if gen != generation:
        return
    pause = common.number(config, "CLAUDE_SPEAK_PAUSE")
    for i, (path, seconds) in enumerate(synthesize(text, voice, gen, common.speed(config))):
        # Only the first sentence waits for the pause; the rest of the message flows on.
        if not play(path, gen, pause if i == 0 else None):
            return
        log(f"queued sentence {i} ({seconds:.1f}s) voice={voice}")


def cut_in():
    """Take the clips back from the player for a sample; called with `played` held."""
    global sample_cut_in
    if sample_cut_in:
        # They belong to an earlier sample: dropped, while the speech it took stays held.
        for path in in_flight:
            clip_gains.pop(path, None)
    else:
        held.extend(in_flight)
    sample_cut_in = True
    restart_player()


def resume():
    """Give the held clips back to the player; called with `played` held."""
    global current_try, sample_cut_in
    if held and player and player.is_alive():
        for path in held:
            send_clip(path)
        log(f"resumed {len(held)} clips")
    held.clear()
    sample_cut_in = False
    current_try = None
    played.notify_all()


def play_try(job, gen, token):
    """Play a sample now, then, after CLAUDE_SPEAK_PAUSE, what it cut off."""
    try:
        clips = synthesize(job["text"], job["voice"], gen, job["speed"])
        for i, (path, seconds) in enumerate(clips):
            clip_gains[path] = job["volume"]
            with played:
                if gen != generation or current_try is not token:
                    return
                if i == 0:
                    cut_in()
                send_clip(path)
            log(f"queued sample sentence {i} ({seconds:.1f}s) voice={job['voice']}")
        pause = common.number(config, "CLAUDE_SPEAK_PAUSE")
        with played:
            while gen == generation and current_try is token and (
                    clips_playing > 0 or time.time() < last_clip_end + pause):
                played.wait(None if clips_playing > 0 else max(last_clip_end + pause - time.time(), 0.01))
    except Exception as e:
        log(f"sample failed: {e!r}")
    finally:
        with played:
            if gen == generation and current_try is token:
                resume()
            write_status()


def play_sound(kind, gen):
    path = config.get(f"CLAUDE_SPEAK_{kind.upper()}_SOUND", "")
    path = os.path.expanduser(path)
    if gen != generation or not path or not os.path.isfile(path):
        return
    if play(path, gen, 0.0):
        log(f"queued {kind} sound")


def remove_old_wavs():
    cutoff = time.time() - WAV_MAX_AGE
    for name in os.listdir(wav_dir):
        path = os.path.join(wav_dir, name)
        if os.path.getmtime(path) < cutoff:
            os.unlink(path)


def worker():
    global pending
    while True:
        job, gen = jobs.get()
        try:
            if job["type"] == "say":
                speak(job["text"], job["voice"], gen)
            else:
                play_sound(job["kind"], gen)
        except Exception as e:
            log(f"job failed: {e!r}")
        finally:
            with lock:
                pending -= 1
                write_status()


def trim_logs():
    """Keep the logs from growing without bound."""
    for path in (common.SERVER_LOG, common.CLIENT_LOG, common.BUILD_LOG):
        try:
            with open(path, "r+", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
                if len(lines) > LOG_KEEP_LINES:
                    # Rewrite in place: this process appends to server.log via its stdout.
                    f.seek(0)
                    f.writelines(lines[-LOG_KEEP_LINES:])
                    f.truncate()
        except OSError:
            pass


def stop_all():
    """Silence everything now; called with `lock` held."""
    global generation, current_try, sample_cut_in
    generation += 1
    if player and player.is_alive():
        player.stop()
    in_flight.clear()
    held.clear()
    current_try = None
    sample_cut_in = False
    played.notify_all()
    log("stopped")


def handle(request):
    """Decide on one request and return the reply; called with `lock` held."""
    global pending, speaker, config, catalog, sessions_tiers, current_try
    kind = request.get("type")
    if kind == "stop":
        stop_all()
        return {}
    if kind == "ping":
        return {"pong": True}
    if kind not in ("say", "sound", "try"):
        return {}
    session = request.get("session")
    if kind != "try" and is_busy() and session != speaker:
        log(f"ignored {str(session)[:8]}: busy with {str(speaker)[:8]}")
        return {}
    config = common.load_config()
    catalog = common.catalog()
    tiers = common.voice_tiers(config, catalog)
    if tiers != sessions_tiers:
        # A new main voice applies at once: the next conversation to speak gets it.
        sessions.clear()
        sessions_tiers = tiers
    job = dict(request)
    if kind in ("say", "try"):
        pronunciations = speech_text.load_pronunciations(common.PRONUNCIATIONS_FILE)
        job["text"] = speech_text.to_speech(request.get("text", ""), pronunciations)
        if not job["text"]:
            return {"error": "nothing to say"} if kind == "try" else {}
    if kind == "say":
        job["voice"] = voice_for(session)
        if job["voice"] is None:
            count = sum(len(tier) for tier in tiers)
            log(f"refused {str(session)[:8]}: all {count} voices in use")
            return {"refused": f"all {count} voices are in use by other conversations"}
        log(f"accepted {str(session)[:8]}: {job['text'][:50]!r}")
    if kind == "try":
        try:
            job["voice"] = catalog.normalize(str(request.get("voice", "")).lower())
            job["volume"] = min(max(float(request.get("volume", 1.0)), 0.01), 1.0)
            job["speed"] = min(max(float(request.get("speed", 1.0)), common.SPEED_RANGE[0]),
                               common.SPEED_RANGE[1])
        except (TypeError, ValueError) as e:
            return {"error": f"invalid sample settings: {e}"}
        log(f"trying {job['voice']} volume={job['volume']:g} speed={job['speed']:g}")
    # A changed player setting applies once nothing is playing.
    if not player or not player.is_alive() or (
            player_choice != player_settings() and not is_busy()):
        try:
            restart_player()
        except RuntimeError as e:
            log(f"dropped {kind}: {e}")
            return {}
    remove_old_wavs()
    if kind == "try":
        # A newer sample replaces one still playing.
        current_try = token = object()
        threading.Thread(target=play_try, args=(job, generation, token), daemon=True).start()
        return {"voice": job["voice"]}
    speaker = session
    pending += 1
    jobs.put((job, generation))
    write_status()
    return {"voice": job.get("voice")}


def main():
    trim_logs()
    try:
        main_voice = common.voice_tiers(config, catalog)[0][0]
        get_pipeline(voice_pack(main_voice)[0], lang_for(main_voice))
    except Exception as e:
        log(f"could not preload the main voice: {e!r}")
    if os.path.exists(common.SOCK):
        os.unlink(common.SOCK)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(common.SOCK)
    srv.listen()
    srv.settimeout(60)
    threading.Thread(target=worker, daemon=True).start()
    last_used = time.monotonic()
    # So /speak shows the server's details before its first message.
    write_status()
    log("ready")
    try:
        while True:
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                idle = common.number(common.load_config(), "CLAUDE_SPEAK_IDLE_MINUTES") * 60
                if not is_busy() and time.monotonic() - last_used > idle:
                    break
                continue
            with conn:
                data = b"".join(iter(lambda: conn.recv(65536), b""))
                last_used = time.monotonic()
                try:
                    request = json.loads(data)
                except ValueError:
                    continue
                with lock:
                    reply = handle(request) or {}
                try:
                    conn.sendall(json.dumps(reply).encode("utf-8"))
                except OSError:
                    pass  # the client did not wait for the reply
    finally:
        if os.path.exists(common.SOCK):
            os.unlink(common.SOCK)
        if os.path.exists(common.STATUS_FILE):
            os.unlink(common.STATUS_FILE)
        if player:
            player.stop()


if __name__ == "__main__":
    main()
