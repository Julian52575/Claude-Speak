"""Audio players: play WAV files one after another and report each finished clip.

Each player calls `on_done(player)` after every clip it finished playing, and
`on_exit(player)` once when it stops for good (stopped, or its process died).
A player with `prepares` set calls `prepare(path)` just before a clip starts and
plays the path it returns, so settings such as the volume apply to queued clips.
"""
import os
import queue
import shutil
import subprocess
import threading

POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
# WSLg's PulseAudio server, which plays through Windows audio.
WSLG_PULSE = "/mnt/wslg/PulseServer"
# One long-lived PowerShell plays WAV paths fed on stdin, avoiding per-clip startup
# lag, and reports each finished clip so the server knows when playback really ends.
PLAYER_SCRIPT = (
    "while(($l=[Console]::In.ReadLine()) -ne $null)"
    "{ (New-Object Media.SoundPlayer $l).PlaySync();"
    " [Console]::Out.WriteLine('done'); [Console]::Out.Flush() }"
)


def is_wsl():
    try:
        with open("/proc/version", encoding="utf-8") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


class WindowsPlayer:
    """WSL: plays through Windows audio with PowerShell's SoundPlayer."""

    # Clips go to PowerShell as soon as they are queued.
    prepares = False

    def __init__(self, on_done, on_exit):
        self.on_done, self.on_exit = on_done, on_exit
        self.proc = subprocess.Popen(
            [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", PLAYER_SCRIPT],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True,
        )
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        for _ in self.proc.stdout:
            self.on_done(self)
        self.on_exit(self)

    def play(self, path):
        win_path = subprocess.check_output(["wslpath", "-w", path], text=True).strip()
        self.proc.stdin.write(win_path + "\n")
        self.proc.stdin.flush()

    def stop(self):
        if self.proc.poll() is None:
            self.proc.kill()

    def is_alive(self):
        return self.proc.poll() is None


class PaplayPlayer:
    """Linux: plays through PulseAudio or PipeWire (pipewire-pulse) with paplay."""

    prepares = True

    def __init__(self, on_done, on_exit, binary, prepare=None, latency_ms=None):
        self.on_done, self.on_exit, self.binary = on_done, on_exit, binary
        # paplay's default 2 s buffer drains for ~1.6 s after each clip: dead air
        # between sentences, as every sentence is its own paplay.
        self.options = [f"--latency-msec={int(latency_ms)}"] if latency_ms else []
        self.prepare = prepare or (lambda path: path)
        self.clips = queue.Queue()
        self.proc = None
        self.alive = True
        self.lock = threading.Lock()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            path = self.clips.get()
            if path is not None and self.alive:
                path = self.prepare(path)
            with self.lock:
                if not self.alive or path is None:
                    break
                self.proc = subprocess.Popen(
                    [self.binary, *self.options, path], env=pulse_env(),
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            self.proc.wait()
            if not self.alive:
                break
            self.on_done(self)
        self.on_exit(self)

    def play(self, path):
        self.clips.put(path)

    def stop(self):
        with self.lock:
            self.alive = False
            if self.proc and self.proc.poll() is None:
                self.proc.kill()
        self.clips.put(None)

    def is_alive(self):
        return self.alive


def pulse_env():
    """The environment for paplay: on WSLg, point it at WSLg's server if unset."""
    env = dict(os.environ)
    if "PULSE_SERVER" not in env and os.path.exists(WSLG_PULSE):
        env["PULSE_SERVER"] = f"unix:{WSLG_PULSE}"
    return env


def paplay_binary(env_dir):
    """paplay from the Nix env the server runs in, else from the PATH."""
    bundled = os.path.join(env_dir, "bin", "paplay")
    return bundled if os.path.exists(bundled) else shutil.which("paplay")


def make_player(choice, env_dir, on_done, on_exit, prepare=None, latency_ms=None):
    """`choice` is auto, windows or paplay. auto prefers paplay; under WSL without
    WSLg's sound server it falls back to Windows audio."""
    choice = (choice or "auto").lower()
    binary = paplay_binary(env_dir)
    if choice == "auto":
        has_pulse = not is_wsl() or "PULSE_SERVER" in os.environ or os.path.exists(WSLG_PULSE)
        if binary and has_pulse:
            choice = "paplay"
        elif is_wsl() and os.path.exists(POWERSHELL):
            choice = "windows"
        else:
            choice = "paplay"
    if choice == "windows":
        return WindowsPlayer(on_done, on_exit)
    if binary is None:
        raise RuntimeError("paplay not found: install PulseAudio or pipewire-pulse")
    return PaplayPlayer(on_done, on_exit, binary, prepare, latency_ms)
