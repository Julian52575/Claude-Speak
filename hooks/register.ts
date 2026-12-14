import type { EngineInterface, Register } from 'claude-code'

// Speaks the parts of Claude's replies wrapped in a pair of 🎤 (or in
// <speak>...</speak>), through the Kokoro server in ../server. Hooks only queue
// requests; a timer started at session.start delivers them one at a time, so they
// reach the server in order.

const SPEAK = /🎤([\s\S]*?)🎤|<speak>([\s\S]*?)<\/speak>/gi
// A marker written in quotes ('🎤', "🎤", ‘🎤’, “🎤”, «🎤») names the marker: it is not one.
const QUOTED_MARKER = /(['"‘“«])🎤\uFE0F?(['"’”»])/g
const USAGE =
  '[status|mute|unmute|stop|voice [name]|speed [0.5-2]|volume [1-100]|language [code]|' +
  'try [message] [voice] [volume 0.01-1] [speed 0.5-2]]'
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
// This plugin's entry at the end of the status line.
let statusText = '🎤'
// The rules that tell Claude what to mark for speaking, from ../prompts/voice.md.
let voiceRules = ''
// Set while the server refuses this conversation because every voice is in use;
// the conversation is warned once each time it becomes set.
let refusal: string | undefined
// The main loop's turn in progress, and one that /speak stop silenced: its later
// spoken parts and its done sound are dropped.
let currentTurn: string | undefined
let silencedTurn: string | undefined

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

async function isMuted($: EngineInterface): Promise<boolean> {
  return ['on', '1', 'true', 'yes'].includes((await readText($, `${dataDir}/mute`)).trim().toLowerCase())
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
  if (isMuted) return '🎤 🔇 muted'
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
  const text = statusEntry(voice, isSpeaking, await isMuted($), refusal !== undefined)
  if (text !== statusText) {
    statusText = text
    $.ui.invalidate('ui.render')
  }
}

async function runCommand($: EngineInterface, args: string): Promise<string> {
  const [first = '', ...rest] = args.trim().split(/\s+/)
  const action = first.toLowerCase()
  if (action === 'try') {
    // Can wait for the server to start.
    const ran = await $.process
      .run(['python3', client, 'try', ...rest], { timeoutMs: SEND_TIMEOUT_MS })
      .catch(() => undefined)
    if (ran === undefined) return 'Could not play the sample: the voice server did not answer in time.'
    return (ran.exitCode === 0 ? ran.stdout : ran.stderr).trim()
  }
  if (action === 'voice' || action === 'speed' || action === 'volume' || action === 'language') {
    const ran = await $.process.run(['python3', client, action, ...rest])
    await refreshStatus($)
    return (ran.exitCode === 0 ? ran.stdout : ran.stderr).trim()
  }
  if (action === 'mute' || action === 'unmute') {
    await $.fs.write(`${dataDir}/mute`, action === 'mute' ? 'on\n' : 'off\n')
    if (action === 'mute') await stopNow($)
    await refreshStatus($)
    return action === 'mute' ? 'Claude-Speak muted.' : 'Claude-Speak unmuted.'
  }
  if (action === 'stop') {
    silencedTurn = currentTurn
    await stopNow($)
    return currentTurn === undefined ? 'Stopped speaking.' : 'Stopped speaking, for the rest of this reply too.'
  }
  if (action !== '' && action !== 'status') {
    return `Usage: /speak ${USAGE}`
  }
  const ran = await $.process.run(['python3', client, 'status'])
  try {
    const status = JSON.parse(ran.stdout)
    const voice = status.voices?.[session]
    return [
      `Claude-Speak: ${status.muted ? 'muted' : 'on'}`,
      `voice for this conversation: ${voice ?? (refusal ? `none, ${refusal}` : 'assigned when it first speaks')}`,
      `speed: ${status.speed}`,
      `volume: ${status.volume}`,
      `reply language: ${status.language}`,
      `speaking now: ${status.speaking === session ? 'yes' : status.speaking ? 'another conversation' : 'no'}`,
      status.envReady ? '' : 'The voice environment is still being built with Nix (first run).',
    ]
      .filter(line => line !== '')
      .join('\n')
  } catch {
    return `Claude-Speak: could not read its status (${ran.stderr.trim() || 'no output'}).`
  }
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const result = await next(e)
    const home = (await $.env.get('HOME')) ?? ''
    dataDir = (await $.env.get('CLAUDE_SPEAK_HOME')) || `${home}/.claude/claude-speak`
    client = `${$.plugin.root}/server/client.py`
    voiceRules = (await readText($, `${$.plugin.root}/prompts/voice.md`)).trim()
    const { transcriptPath } = await $.session.info()
    session =
      transcriptPath.split('/').pop()?.replace(/\.jsonl$/, '') ||
      `session-${Math.random().toString(36).slice(2)}`

    await $.command.register({
      name: 'speak',
      description: 'Claude-Speak: status, mute, unmute, stop, voice, speed, volume, reply language or try a voice',
      argumentHint: USAGE,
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
    if (voiceRules === '') return composed
    return {
      ...composed,
      sections: [...composed.sections, { id: 'kokoro-speak:voice', text: voiceRules, scope: 'session' }],
    }
  })

  on('command.run', { command: 'speak' }, async ($, e) => ({ text: await runCommand($, e.args) }))

  on('turn.step', async function* ($, e, next) {
    // A subagent's steps are its own work, not a reply to the person.
    if (e.agentId === undefined) currentTurn = e.turnId
    const response = yield* next(e)
    if (e.agentId === undefined && e.turnId !== silencedTurn) {
      for (const part of spokenParts(response.answer)) queue(['say', session], part)
    }
    return response
  })

  on('turn.complete', async ($, e, next) => {
    if (e.agentId === undefined) {
      if (e.reason === 'answer' && e.turnId !== silencedTurn) queue(['sound', session, 'done'])
      currentTurn = undefined
      silencedTurn = undefined
    }
    return next(e)
  })

  on('tool.call', async ($, e, next) => {
    const ran = await next(e)
    if (ran.deny === undefined && ran.isError === true && silencedTurn === undefined) queue(['sound', session, 'error'])
    return ran
  }).catch(($, e, next) => next(e))
}
