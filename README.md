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
- **Blends and more voices.** Mix voices with weights
  (`/speak voice af_heart:0.7,af_bella:0.3`). Voices come from several Kokoro
  models: the 54 of `hexgrad/Kokoro-82M`, the 103 of
  `hexgrad/Kokoro-82M-v1.1-zh` (100 Chinese speakers), and any you add (see
  [Voice sources](#voice-sources)).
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
  while it speaks: `🎤 ♀️ ZH 🔊 xiaoxiao`. `/speak mode present`,
  `/speak stop`, `/speak speed 1.2`, `/speak volume 60`, `/speak language fr`,
  and `/speak try Hello af_bella 0.6 1.2` to hear a voice before choosing it.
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
- About 1.5 GB of free RAM while the voice server runs, and about 0.5 GB more
  for each further voice source in use. It exits after 30 idle minutes.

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
| `/speak help` | List the commands |
| `/speak`, `/speak status` | Show the mode, the server, this conversation's voice, speed, volume, language and what is playing |
| `/speak mode` | List the speaking modes and show the current one |
| `/speak mode <mode>` | Set the speaking mode of this conversation only (see [Speaking modes](#speaking-modes)) |
| `/speak stop` | Stop what is playing now and the rest of the current reply |
| `/speak replay` | Replay everything spoken in the latest reply |
| `/speak voice` | List the voices, by source, language and gender |
| `/speak voice <name>` | Make `<name>` the main voice, e.g. `/speak voice af_bella` |
| `/speak voice <a:w,b:w>` | Make a weighted blend the main voice, e.g. `/speak voice af_heart:0.7,af_bella:0.3` |
| `/speak speed` | Show the speaking speed |
| `/speak speed <0.5-2>` | Set the speaking speed, 1 is normal, e.g. `/speak speed 1.2` |
| `/speak volume` | Show the volume |
| `/speak volume <1-100>` | Set the volume of speech and sounds, e.g. `/speak volume 60` |
| `/speak language` | List the reply languages |
| `/speak language <code>` | Pronounce replies as that language, e.g. `/speak language fr` |
| `/speak try [message] [voice] [volume] [speed]` | Hear a message once before choosing settings, e.g. `/speak try Hello there af_bella 0.6 1.2`. Volume is 0.01 to 1, speed 0.5 to 2; what is left out uses the current voice, volume and speed, and with no message it says a sample sentence. The settings are the last words, and numbers count only right after a voice, so `/speak try I have 3 cats` says it all. It plays at once and saves nothing, even in quiet mode: what it cut off resumes after it, after the pause between messages |
| `/speak server restart` | Stop every voice server (of any plugin copy) and start this copy's |
| `/speak server stop` | Stop every voice server; the next message to speak starts one again |
| `/speak pronounce` | List the pronunciations |
| `/speak pronounce <word> <pronunciation>` | Set how a word is said, e.g. `/speak pronounce WSL W S L`, and say the word at once (what is playing resumes after it) |
| `/speak pronounce <word>` | Reset a word: back to its default pronunciation, or read as written |

Claude also accepts `<speak>...</speak>` as the marker.

### Speaking modes

| Mode | What Claude does |
| --- | --- |
| `quiet` | Stays silent and writes no markers. The server keeps running for other sessions; `/speak server stop` shuts it down |
| `brief` (default) | Writes for reading and speaks the key points: progress, questions, warnings and a short recap |
| `present` | Presents out loud: tables, code and lists become numbered figures (`**Figure 1: title**`), each shown before the speech that walks through it. Progress is spoken at milestones only, and options for a decision are shown as figures before the question |
| `conversation` | Writes for listening: shorter, spoken-first, with few tables, little long code and few long lists |

Each conversation has its own mode: it starts at `brief`, and `/speak mode`
changes only the conversation it is typed in, so some can stay `quiet` while
another runs in `conversation`. The mode is not saved: a restarted or resumed
conversation starts at `brief` again. Each mode's rules are in
[`prompts/modes`](prompts/modes).

## Configuration

Settings live in `~/.claude/claude-speak/.env`, created from
[`.env.example`](.env.example) on first run, and are read on every message: no
restart needed. Set `CLAUDE_SPEAK_HOME` to keep the data folder elsewhere.

| Setting | Default | Meaning |
| --- | --- | --- |
| `CLAUDE_SPEAK_VOICE` | `zf_xiaoxiao` | Main voice (set with `/speak voice`): the first conversation gets it, the next ones a random voice of its source and language (same gender first), then of its source in English. Blends with commas, optionally weighted (`af_heart:0.7,af_bella:0.3`) |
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
[`VOICES.md`](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md)
and in the [v1.1-zh model card](https://huggingface.co/hexgrad/Kokoro-82M-v1.1-zh).
The reply language and the voice are separate: with `/speak language fr` a
Chinese voice such as `zf_xiaoxiao` reads French replies with French phonetics,
in its own accent. With `auto`, replies are read as English.

### Voice specs and blends

A voice spec is one voice or a blend, as parts joined with commas, each
`[source/]name[:weight]`:

- `af_bella`: one voice.
- `af_heart,af_bella`: an even blend.
- `af_heart:0.7,af_bella:0.3`: a weighted blend. Weights are any positive
  numbers, scaled to add up to 1 (`af_heart:7,af_bella:3` is the same).
- `v1.1-zh/zf_001`: a voice named with its source. A bare name belongs to the
  first source that has it, so the prefix is needed only for names that
  several sources share.

A blend takes voices of one source only: each source is a separate model, and
its voices do not fit the others. Conversations after the first take voices
from the main voice's source, so only one model stays loaded.

### Voice sources

Built-in sources are in [`server/sources.json`](server/sources.json): `v1.0`
(`hexgrad/Kokoro-82M`) and `v1.1-zh` (`hexgrad/Kokoro-82M-v1.1-zh`). To add a
Kokoro model repository on Hugging Face, list it in
`~/.claude/claude-speak/sources.json` in the same format; a source with a
built-in id replaces it:

```json
[
  {
    "id": "my-model",
    "repo": "someone/Kokoro-82M-custom",
    "model": "kokoro-custom.pth",
    "voices": ["af_custom", "am_custom"],
    "slow_long_sentences": {"from": 83, "to": 183, "factor": 0.8}
  }
]
```

The repository must hold `config.json`, the `model` file and `voices/<name>.pt`
for each voice. Voice names start with a language letter and a gender letter
(`af_`, `zm_`), which decide the reply language and the voices offered to the
next conversations. `slow_long_sentences` is optional: for models that rush long
sentences, the speed falls linearly to `factor` between `from` and `to`
phonemes, as `hexgrad/Kokoro-82M-v1.1-zh` recommends. A broken file is ignored,
and `/speak voice` says why.

### Pronunciations

Pronunciations are in `~/.claude/claude-speak/pronunciations.tsv`: one
`written<TAB>spoken` pair per line, matched as whole words. Add one with
`/speak pronounce <word> <pronunciation>`.

## Troubleshooting

### Speech crackles on WSL

WSLg's audio bridge crackles when synthesis keeps the CPU busy during playback,
most often in the `present` and `conversation` modes, where the next sentence
synthesizes while the current one plays. To find the cause, play a test tone
with nothing synthesizing: `paplay some.wav`.

- **The tone crackles too:** WSLg itself is at fault. Restart it with
  `wsl --shutdown` from Windows, or use the Windows player below.
- **The tone is clean:** the crackle comes from CPU load. In
  `~/.claude/claude-speak/.env`, in order of effect:
  1. `CLAUDE_SPEAK_PLAYER=windows` plays through Windows, outside WSL, and
     usually removes it entirely.
  2. `CLAUDE_SPEAK_THREADS=2` lowers synthesis load. Below 2, synthesis falls
     behind speech and adds gaps.
  3. A larger `CLAUDE_SPEAK_LATENCY_MS`, such as `1500`, for paplay only.

The thread count applies once the server restarts: `/speak server restart`.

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
- `server/voices.py` reads the voice sources and parses voice specs;
  `server/server.py` loads one Kokoro model per source in use, assigns voices (answering a refusal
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
