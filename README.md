# Claude-Speak

Claude Code reads its replies aloud with [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M),
a small open text-to-speech model that runs entirely on your machine.

Claude decides what is worth hearing: only text it wraps in a pair of 🎤 is
spoken. You hear what it is about to do before each command, and a short
summary when it is done, while the details stay on screen.

```
I'll check the test suite first.        <- shown, not spoken
🎤 Okay, running the tests now. 🎤       <- shown and spoken
```

## Features

- **Speaks as Claude works.** The plugin reads each step of a reply as soon as
  the model has written it, before that step's tools run.
- **Natural voices, locally.** Kokoro runs on the CPU. Text never leaves your
  machine; the model and voices are downloaded once from Hugging Face.
- **One voice per conversation.** Pick a main voice with `/speak voice`: the
  first conversation to speak gets it, and each next one a random free voice,
  so you can tell sessions apart by ear. It is taken from the first of these
  groups with a free voice: same gender and language as the main voice, other
  gender and same language, same gender in English, other gender in English.
  When every voice is in use, a new conversation stays silent and Claude is
  warned in it.
- **No talking over each other.** Messages from one conversation are queued and
  played in order with a short pause between them; while one conversation
  speaks, others are not spoken.
- **Fast start.** Sentences are generated one at a time, so speech starts after
  the first one; the server is warmed up when a session starts.
- **Speech-friendly text.** Markdown and emoji are removed, abbreviations and
  symbols become words (`e.g.` → "for example", `~30 s` → "about 30 seconds"),
  and a pronunciation list fixes words like `CLAUDE.md` or `WSL`.
- **Status line and `/speak`.** The status line shows 🎤 while the plugin is
  active, then your conversation's voice as gender, language and name, with 🔊
  while it speaks: `🎤 ♀️ ZH 🔊 xiaoxiao`. `/speak mute`, `/speak unmute`,
  `/speak stop`, `/speak speed 1.2`, `/speak volume 60`, `/speak language fr`.
- **Optional sounds** when a reply is done and when a tool call fails.

## Requirements

- **Linux, or WSL 2 on Windows.** Audio is played with `paplay` through
  PulseAudio or PipeWire (`pipewire-pulse`); `paplay` itself comes with the
  plugin's Nix environment. Under WSL it plays through WSLg's sound server, or,
  on WSL without WSLg, through Windows directly (PowerShell's `SoundPlayer`).
  macOS is not supported yet.
- **[Nix](https://nixos.org/download) with flakes enabled**, used to build the
  pinned Python environment for Kokoro (PyTorch included, about 2 GB on first
  build, mostly from the binary cache).
- `python3` (3.9 or newer) on the `PATH`, for the small client the plugin calls.
- About 1.5 GB of free RAM while the voice server runs. It exits after 30 idle
  minutes.

## Install

In Claude Code:

```
/plugin marketplace add Julian52575/Claude-Speak
/plugin install kokoro-speak@claude-speak
```

Restart Claude Code. On the first session the plugin builds its environment in
the background (`~/.claude/claude-speak/build.log`); speech starts once it is
ready.

The plugin tells Claude how to use the voice by itself: it adds the rules in
[`prompts/voice.md`](prompts/voice.md) to Claude's system prompt. To change what
gets spoken, write your preferences in your own `CLAUDE.md` (for example "speak
the entire reply" or "only speak questions"); they take precedence.

## Usage

| Command | Effect |
| --- | --- |
| `/speak` | Show whether speech is on, this conversation's voice, and what is playing |
| `/speak mute` | Stop speaking and stay silent, in every conversation |
| `/speak unmute` | Speak again |
| `/speak stop` | Stop what is playing now and the rest of the current reply |
| `/speak voice` | List the voices, by language and gender |
| `/speak voice <name>` | Make `<name>` the main voice, e.g. `/speak voice af_bella` |
| `/speak speed` | Show the speaking speed |
| `/speak speed <0.5-2>` | Set the speaking speed, 1 is normal, e.g. `/speak speed 1.2` |
| `/speak volume` | Show the volume |
| `/speak volume <1-100>` | Set the volume of speech and sounds, e.g. `/speak volume 60` |
| `/speak language` | List the reply languages |
| `/speak language <code>` | Pronounce replies as that language, e.g. `/speak language fr` |

Claude also accepts `<speak>...</speak>` as the marker.

## Configuration

Settings live in `~/.claude/claude-speak/.env`, created from
[`.env.example`](.env.example) on first run, and are read on every message: no
restart needed.

| Setting | Default | Meaning |
| --- | --- | --- |
| `CLAUDE_SPEAK_VOICE` | `zf_xiaoxiao` | Main voice (set with `/speak voice`): the first conversation gets it, the next ones a random voice of its language (same gender first), then of English. Blends with commas (`af_heart,af_bella`) |
| `CLAUDE_SPEAK_VOICES` | empty | Optional explicit pool, space-separated, used instead: its first voice is the main one, the others are picked at random |
| `CLAUDE_SPEAK_PLAYER` | `auto` | `paplay`, `windows` (WSL only), or `auto`: paplay when a sound server is reachable, else Windows audio on WSL |
| `CLAUDE_SPEAK_LATENCY_MS` | `1000` | paplay's buffer: smaller shortens the gaps between sentences, too small crackles |
| `CLAUDE_SPEAK_THREADS` | `4` | CPU threads for synthesis; using every core makes playback crackle. Applies when the server restarts |
| `CLAUDE_SPEAK_SPEED` | `1.0` | Speaking speed, 0.5 to 2 (set with `/speak speed`) |
| `CLAUDE_SPEAK_VOLUME` | `100` | Volume of speech and sounds, 1 to 100 (set with `/speak volume`) |
| `CLAUDE_SPEAK_LANGUAGE` | `auto` | Language the replies are written in (set with `/speak language`): `auto` (English, British for a British voice), `en-us`, `en-gb`, `es`, `fr`, `hi`, `it`, `ja`, `pt-br` or `zh` |
| `CLAUDE_SPEAK_PAUSE` | `2.0` | Seconds between messages |
| `CLAUDE_SPEAK_SENTENCE_PAUSE` | `0.45` | Seconds of silence after each sentence of a message |
| `CLAUDE_SPEAK_COMMA_PAUSE` | `0.15` | Seconds added to the pause at a comma, semicolon or colon (English only) |
| `CLAUDE_SPEAK_DONE_SOUND` | empty | WAV played when a reply is done; empty or missing file: none |
| `CLAUDE_SPEAK_ERROR_SOUND` | empty | WAV played when a tool call fails |
| `CLAUDE_SPEAK_IDLE_MINUTES` | `30` | Minutes before the idle server exits |

Voices are listed in Kokoro's
[`VOICES.md`](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md).
The reply language and the voice are separate: with `/speak language fr` a
Chinese voice such as `zf_xiaoxiao` reads French replies with French phonetics,
in its own accent. With `auto`, replies are read as English.

Pronunciations are in `~/.claude/claude-speak/pronunciations.tsv`: one
`written<TAB>spoken` pair per line, matched as whole words.

Set `CLAUDE_SPEAK_HOME` to keep the data folder elsewhere.

## How it works

```
Claude Code ── plugin (hooks/register.ts) ── server/client.py ── Unix socket ── server/server.py
               reads each reply step,         starts the server     Kokoro synthesis,
               queues the 🎤 parts            when needed           paplay or Windows playback
```

- `hooks/register.ts` is a Claude Code plugin module. It hooks `prompt.compose`
  to add the voice rules to the system prompt, `turn.step` to read each step's
  text when the model finishes it, `turn.complete` and
  `tool.call` for the sounds, and `session.start` to warm the server up. A timer
  delivers queued messages one at a time.
- `server/client.py` (system `python3`, standard library only) builds the Nix
  environment on first use, starts the server, and delivers one request.
- `server/server.py` keeps Kokoro loaded, assigns voices (answering a refusal
  that the plugin turns into a warning when none is free), generates speech
  sentence by sentence and plays it in order (`server/players.py`: `paplay`,
  or a single long-lived PowerShell player on WSL).

After a plugin update, the client stops a server still running the old
version's code, and the next message starts the new one.

Logs are in `~/.claude/claude-speak/`: `server.log`, `client.log`, `build.log`.
They are trimmed to their last 500 lines when the server starts.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for the commit, versioning and comment rules.

```
nix develop                       # Python with Kokoro, TypeScript, ruff
python3 -m unittest discover -s server
claude plugin validate .
claude plugin test .
```

A `.env` at the repository root overrides `~/.claude/claude-speak/.env`.

To try local changes, add your checkout as a marketplace:
`/plugin marketplace add /path/to/Claude-Speak`.

## License

[MIT](LICENSE)
