import type { EngineInterface, Register } from 'claude-code'

// Speaks the parts of Claude's replies wrapped in a pair of 🎤 (or in
// <speak>...</speak>), through the Kokoro server in ../server. Hooks only queue
// requests; a timer started at session.start delivers them one at a time, so they
// reach the server in order.

const SPEAK = /🎤([\s\S]*?)🎤|<speak>([\s\S]*?)<\/speak>/gi
// A marker written in quotes ('🎤', "🎤", ‘🎤’, “🎤”, «🎤») names the marker: it is not one.
const QUOTED_MARKER = /(['"‘“«])🎤\uFE0F?(['"’”»])/g
const BOLD = (text: string): string => `\x1b[1m${text}\x1b[0m`
// The commands a new user needs first are listed first, in bold.
const COMMANDS: [string, string, boolean][] = [
  ['help', 'print usage', true],
  ['status', 'shows active parameters', true],
  ['try [message] [voice] [volume 0.01-1] [speed 0.5-2]', 'hear a message once', true],
  ['mode [quiet|brief|present|conversation]', 'list the speaking modes, or set this conversation\'s', true],
  ['voice [name]', 'list the voices, or set the main voice', true],
  ['volume [1-100]', 'show or set the volume', true],
  ['language [code]', 'list the reply languages, or set one', true],
  ['stop', 'stop what is playing now and the rest of the current reply', false],
  ['replay', 'replay everything spoken in the latest reply', false],
  ['speed [0.5-2]', 'show or set the speaking speed, 1 is normal', false],
  ['pronounce [word] [pronunciation]', 'list the pronunciations, set how a word is said, or reset it (word alone)', false],
  ['server restart|stop', 'restart the voice server, or stop it until the next message', false],
]
export const MODES: [string, string][] = [
  ['quiet', 'Claude stays silent. (The server keeps running for other sessions; use `/speak server stop` to shut it down.)'],
  ['brief', 'Claude speaks the key points (progress, questions, warnings, short recap) so you can follow along.'],
  ['present', 'Claude presents out loud. Tables, code and lists become numbered figures for you to look at.'],
  ['conversation', 'Claude writes for listening: shorter, spoken-first, and few tables, long code or long lists.'],
]
const DEFAULT_MODE = 'brief'
/** Rows of two columns, the second aligned with spaces: tab stops differ between terminals. */
export function columns(rows: [string, string][], indent = ''): string[] {
  const width = Math.max(...rows.map(([left]) => left.length))
  return rows.map(([left, right]) => `${indent}${left.padEnd(width)}  ${right}`)
}
const HELP = [
  BOLD('----- Available commands -----'),
  ...columns(COMMANDS.map(([cmd, what]) => [cmd, what]), '  ').map((line, i) =>
    COMMANDS[i]?.[2] ? BOLD(line) : line,
  ),
].join('\n')
const PUMP_MS = 200
const STATUS_MS = 1000
// Covers a server that has to start first (it loads its model in ~10 s).
const SEND_TIMEOUT_MS = 180_000

type Request = { args: string[]; stdin?: string }

const outbox: Request[] = []
let isSending = false
let session = ''
let client = ''
let dataDir = ''
// Per conversation: each session keeps its own mode, starting at the default.
let mode = DEFAULT_MODE
// This plugin's entry at the end of the status line.
let statusText = '🎤'
// The rules that tell Claude what to mark for speaking: ../prompts/voice.md, shared,
// and ../prompts/modes/<mode>.md, by mode.
let voiceRules = ''
const modeRules: Record<string, string> = {}
// Set while the server refuses this conversation because every voice is in use;
// the conversation is warned once each time it becomes set.
let refusal: string | undefined
// The main loop's turn in progress, and one that /speak stop silenced: its later
// spoken parts and its done sound are dropped.
let currentTurn: string | undefined
let silencedTurn: string | undefined
// Spoken parts of the turn in progress and of the latest finished reply, for /speak replay.
// Kept even when the turn was silenced, so a stopped reply can be heard again.
let turnParts: string[] = []
let lastReplyParts: string[] = []

/** The marked parts of a reply, in order, leaving out markers shown inside code or quotes. */
export function spokenParts(text: string): string[] {
  const visible = text
    .replace(/```[\s\S]*?```/g, ' ')
    // Inline code is spoken, unless it shows a marker rather than using it.
    .replace(/`[^`\n]*`/g, code => (/🎤|<\/?speak>/i.test(code) ? ' ' : code))
    .replace(QUOTED_MARKER, '$1$2')
  return [...visible.matchAll(SPEAK)]
    .map(m => (m[1] ?? m[2] ?? '').trim())
    .filter(part => part !== '')
}

function queue(args: string[], stdin?: string): void {
  outbox.push({ args, stdin })
}

/** The reason the server refused a `say`, from the client's JSON reply. */
export function refusalOf(stdout: string): string | undefined {
  try {
    const reply = JSON.parse(stdout)
    return typeof reply?.refused === 'string' ? reply.refused : undefined
  } catch {
    return undefined
  }
}

async function noteReply($: EngineInterface, stdout: string): Promise<void> {
  const reason = refusalOf(stdout)
  const isNew = reason !== undefined && refusal === undefined
  if (reason === undefined && stdout.trim() === '{}') return // dropped or muted: no news
  refusal = reason
  await refreshStatus($)
  if (!isNew) return
  $.ui.toast(`Claude-Speak: this conversation is not spoken (${reason}).`)
  await $.session.append({
    message: {
      type: 'user',
      content: [{
        type: 'text',
        text:
          `Claude-Speak warning: your voice is not played in this conversation: ${reason}. ` +
          'Tell the user briefly in your next reply. It plays again once a voice frees up ' +
          '(after another conversation stays quiet for the idle time).',
      }],
    },
  }).catch(() => undefined)
}

async function pump($: EngineInterface): Promise<void> {
  if (isSending || outbox.length === 0) return
  isSending = true
  try {
    while (outbox.length > 0) {
      const request = outbox.shift() as Request
      const ran = await $.process
        .run(['python3', client, ...request.args], {
          stdin: request.stdin,
          timeoutMs: SEND_TIMEOUT_MS,
        })
        .catch(() => undefined)
      if (request.args[0] === 'say' && ran?.exitCode === 0) await noteReply($, ran.stdout)
    }
  } finally {
    isSending = false
  }
}

/** Drop the queued speech and silence the server now, not behind the queue. */
async function stopNow($: EngineInterface): Promise<void> {
  const wasSending = isSending
  for (let i = outbox.length - 1; i >= 0; i--) {
    const kind = outbox[i]?.args[0]
    if (kind === 'say' || kind === 'sound') outbox.splice(i, 1)
  }
  await $.process.run(['python3', client, 'stop']).catch(() => undefined)
  // A say already on its way can reach the server after this stop.
  if (wasSending) queue(['stop'])
}

async function readText($: EngineInterface, path: string): Promise<string> {
  try {
    return String(await $.fs.read(path))
  } catch {
    return ''
  }
}

function isMuted(): boolean {
  return mode === 'quiet'
}

// Kokoro voice names start with a language letter and a gender letter: zf_xiaoxiao.
// Language codes, not flags: Windows' emoji font has no flags.
const LANGUAGES: Record<string, string> = {
  a: 'EN-US', b: 'EN-GB', e: 'ES', f: 'FR', h: 'HI', i: 'IT', j: 'JA', p: 'PT-BR', z: 'ZH',
}
const GENDERS: Record<string, string> = { f: '♀️', m: '♂️' }

/** A blend part as the status line shows it: `v1.1-zh/zf_001:0.25` is `001 25%`. */
function partLabel(part: string): string {
  const [ref = '', weight] = part.split(':')
  const name = (ref.split('/').pop() ?? '').replace(/^[a-z]{2}_/, '')
  return weight === undefined ? name : `${name} ${Math.round(Number(weight) * 100)}%`
}

/** The status line entry: 🎤, then the voice's gender, language and name, 🔊 while speaking. */
export function statusEntry(
  voice: string | undefined,
  isSpeaking: boolean,
  isMuted: boolean,
  isRefused = false,
): string {
  if (isMuted) return '🎤 🔇 quiet'
  if (isRefused && voice === undefined) return '🎤 ⚠️ no free voice'
  const parts = (voice ?? '').split(',').filter(part => part !== '')
  if (parts[0] === undefined) return '🎤'
  const first = parts[0].split(':')[0]?.split('/').pop() ?? ''
  // A blend shows its first voice's gender and language.
  const gender = GENDERS[first[1] ?? ''] ?? ''
  const language = LANGUAGES[first[0] ?? ''] ?? ''
  const names = parts.map(partLabel).join('+')
  return ['🎤', gender, language, isSpeaking ? '🔊' : '', names].filter(piece => piece !== '').join(' ')
}

async function refreshStatus($: EngineInterface): Promise<void> {
  let voice: string | undefined
  let isSpeaking = false
  try {
    const status = JSON.parse(await readText($, `${dataDir}/status.json`))
    voice = status.voices?.[session]
    isSpeaking = status.speaking === session
  } catch {
    // No status file: the server is not running.
  }
  const text = statusEntry(voice, isSpeaking, isMuted(), refusal !== undefined)
  if (text !== statusText) {
    statusText = text
    $.ui.invalidate('ui.render')
  }
}

function duration(seconds: number): string {
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  return h > 0 ? `${h}h ${m}m` : m > 0 ? `${m}m ${seconds % 60}s` : `${seconds}s`
}

async function runCommand($: EngineInterface, args: string): Promise<string> {
  const [first = '', ...rest] = args.trim().split(/\s+/)
  const action = first.toLowerCase()
  if (action === 'try' || action === 'server' || (action === 'pronounce' && rest.length > 0)) {
    // Can wait for the server to start.
    const ran = await $.process
      .run(['python3', client, action, ...rest], { timeoutMs: SEND_TIMEOUT_MS })
      .catch(() => undefined)
    if (ran === undefined) return 'The voice server did not answer in time.'
    await refreshStatus($)
    return (ran.exitCode === 0 ? ran.stdout : ran.stderr).trim()
  }
  if (['voice', 'speed', 'volume', 'language', 'pronounce'].includes(action)) {
    const ran = await $.process.run(['python3', client, action, ...rest])
    await refreshStatus($)
    return (ran.exitCode === 0 ? ran.stdout : ran.stderr).trim()
  }
  if (action === 'mode') {
    const list = columns(MODES, '  ').join('\n')
    const wanted = (rest[0] ?? '').toLowerCase()
    if (wanted === '') return `${mode}\n${list}\n\n  change current mode with \`/speak mode <mode>\``
    if (!MODES.some(([name]) => name === wanted)) return `Unknown mode: ${rest[0]}\n${list}`
    mode = wanted
    if (wanted === 'quiet') await stopNow($)
    await refreshStatus($)
    return `Claude-Speak mode for this conversation: ${wanted}.`
  }
  if (action === 'stop') {
    silencedTurn = currentTurn
    await stopNow($)
    return currentTurn === undefined ? 'Stopped speaking.' : 'Stopped speaking, for the rest of this reply too.'
  }
  if (action === 'replay') {
    if (lastReplyParts.length === 0) return 'Nothing to replay: no reply has been spoken yet.'
    await stopNow($)
    for (const part of lastReplyParts) queue(['say', session], part)
    return `Replaying the latest reply (${lastReplyParts.length} spoken part${lastReplyParts.length === 1 ? '' : 's'}).`
  }
  if (action === 'help') return `\n${HELP}`
  if (action !== '' && action !== 'status') {
    return `Unknown command: ${first}\n${HELP}`
  }
  const ran = await $.process.run(['python3', client, 'status'])
  try {
    const status = JSON.parse(ran.stdout)
    const voice = status.voices?.[session]
    const settings = columns([
      ['mode:', mode],
      [
        'server:',
        !status.running
          ? 'not running'
          : status.uptime === undefined
            ? 'running (an older version without details)'
            : `${status.version}, running for ${duration(status.uptime)}, ${Math.round(status.memory / 2 ** 20)} MB RAM in use, from ${status.root}`,
      ],
      ['default voice:', status.defaultVoice],
      ['voice for this conversation:', voice ?? (refusal ? `none, ${refusal}` : 'assigned when it first speaks')],
      ['speed:', String(status.speed)],
      ['volume:', String(status.volume)],
      ['reply language:', status.language],
      ['speaking now:', status.speaking === session ? 'yes' : status.speaking ? 'another conversation' : 'no'],
    ])
    return '\n' + [
      ...settings,
      status.envReady ? '' : 'The voice environment is still being built with Nix (first run).',
      action === '' ? BOLD('Commands: /speak help') : '',
    ]
      .filter(line => line !== '')
      .join('\n')
  } catch {
    return `Claude-Speak: could not read its status (${ran.stderr.trim() || 'no output'}). Commands: /speak help`
  }
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const result = await next(e)
    const home = (await $.env.get('HOME')) ?? ''
    dataDir = (await $.env.get('CLAUDE_SPEAK_HOME')) || `${home}/.claude/claude-speak`
    client = `${$.plugin.root}/server/client.py`
    voiceRules = (await readText($, `${$.plugin.root}/prompts/voice.md`)).trim()
    for (const [name] of MODES) {
      modeRules[name] = (await readText($, `${$.plugin.root}/prompts/modes/${name}.md`)).trim()
    }
    const { transcriptPath } = await $.session.info()
    session =
      transcriptPath.split('/').pop()?.replace(/\.jsonl$/, '') ||
      `session-${Math.random().toString(36).slice(2)}`

    await $.command.register({
      name: 'speak',
      description: 'Claude-Speak: status, mode, stop, replay, voice, speed, volume, reply language, try a voice or pronunciations',
      argumentHint: 'help|mode|voice|volume|try',
      immediate: true,
    })
    // Build the env on first run and load the model now, not at the first reply.
    queue(['warmup', '--background'])
    $.clock.every(PUMP_MS, () => void pump($))
    $.clock.every(STATUS_MS, () => void refreshStatus($))
    return result
  })

  on('ui.render', { component: 'StatusLine' }, ($, e, next) =>
    next({ ...e, props: { ...e.props, text: [e.props.text, statusText].filter(Boolean).join('  ') } }),
  )

  on('prompt.compose', async ($, e, next) => {
    const composed = await next(e)
    // Quiet mode leaves the rules out, so Claude writes no markers at all.
    if (voiceRules === '' || mode === 'quiet') return composed
    const text = [voiceRules, modeRules[mode] ?? ''].filter(part => part !== '').join('\n\n')
    return {
      ...composed,
      sections: [...composed.sections, { id: 'kokoro-speak:voice', text, scope: 'session' }],
    }
  })

  on('command.run', { command: 'speak' }, async ($, e) => ({ text: await runCommand($, e.args) }))

  on('turn.step', async function* ($, e, next) {
    // A subagent's steps are its own work, not a reply to the person.
    if (e.agentId === undefined) currentTurn = e.turnId
    const response = yield* next(e)
    if (e.agentId === undefined) {
      const parts = spokenParts(response.answer)
      turnParts.push(...parts)
      if (e.turnId !== silencedTurn && !isMuted()) {
        for (const part of parts) queue(['say', session], part)
      }
    }
    return response
  })

  on('turn.complete', async ($, e, next) => {
    if (e.agentId === undefined) {
      if (e.reason === 'answer' && e.turnId !== silencedTurn && !isMuted()) queue(['sound', session, 'done'])
      if (turnParts.length > 0) lastReplyParts = turnParts
      turnParts = []
      currentTurn = undefined
      silencedTurn = undefined
    }
    return next(e)
  })

  on('tool.call', async ($, e, next) => {
    const ran = await next(e)
    if (ran.deny === undefined && ran.isError === true && silencedTurn === undefined && !isMuted()) queue(['sound', session, 'error'])
    return ran
  }).catch(($, e, next) => next(e))
}
