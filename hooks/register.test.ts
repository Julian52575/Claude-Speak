import { expect, test } from 'claude-code/testing'

import { columns, modeOf, refusalOf, spokenParts, statusEntry } from './register'

test('microphone pairs and speak tags are both spoken, in order', async () => {
  const reply = 'Intro 🎤 First part. 🎤 detail <speak>Second part.</speak> end 🎤Third.🎤'
  expect(spokenParts(reply)).toEqual(['First part.', 'Second part.', 'Third.'])
})

test('markers shown inside code are not spoken', async () => {
  const reply = 'Use `🎤 like this 🎤` to mark.\n```\n<speak>no</speak>\n```\n🎤 Yes. 🎤'
  expect(spokenParts(reply)).toEqual(['Yes.'])
})

test('inline code inside a spoken part is spoken', async () => {
  const reply = '🎤 It is written as `type/subtype`, like `video/mp4`. 🎤'
  expect(spokenParts(reply)).toEqual(['It is written as `type/subtype`, like `video/mp4`.'])
})

test('a quoted marker is named, not used, so the pairs around it hold', async () => {
  const reply = "🎤 First. 🎤 Each '🎤' pair, or “🎤”, is one message. 🎤 Second. 🎤"
  expect(spokenParts(reply)).toEqual(['First.', 'Second.'])
})

test('a reply with no markers stays silent', async () => {
  expect(spokenParts('Nothing to say out loud here.')).toEqual([])
})

test('the status entry shows gender, language and name, and 🔊 while speaking', async () => {
  expect(statusEntry(undefined, false, false)).toBe('🎤')
  expect(statusEntry('zf_xiaoxiao', false, false)).toBe('🎤 ♀️ ZH xiaoxiao')
  expect(statusEntry('zf_xiaoxiao', true, false)).toBe('🎤 ♀️ ZH 🔊 xiaoxiao')
  expect(statusEntry('bm_george,bm_lewis', true, false)).toBe('🎤 ♂️ EN-GB 🔊 george+lewis')
  expect(statusEntry('zf_xiaoxiao', true, true)).toBe('🎤 🔇 quiet')
})

test('a weighted blend shows each share, and a source prefix is left out', async () => {
  expect(statusEntry('af_heart:0.7,af_bella:0.3', false, false)).toBe('🎤 ♀️ EN-US heart 70%+bella 30%')
  expect(statusEntry('v1.1-zh/zf_001', false, false)).toBe('🎤 ♀️ ZH 001')
  expect(statusEntry('zm_010:0.25,zm_009:0.75', true, false)).toBe('🎤 ♂️ ZH 🔊 010 25%+009 75%')
})

test('a refused conversation shows that no voice is free until it gets one', async () => {
  expect(statusEntry(undefined, false, false, true)).toBe('🎤 ⚠️ no free voice')
  expect(statusEntry('zf_xiaobei', false, false, true)).toBe('🎤 ♀️ ZH xiaobei')
})

test('the server reply names a refusal only when there is one', async () => {
  expect(refusalOf('{"refused": "all 54 voices are in use"}')).toBe('all 54 voices are in use')
  expect(refusalOf('{"voice": "zf_xiaoni"}')).toBeUndefined()
  expect(refusalOf('{}')).toBeUndefined()
  expect(refusalOf('not json')).toBeUndefined()
})

test('the mode file sets the mode, and the retired mute file still means quiet', async () => {
  expect(modeOf('present\n', '')).toBe('present')
  expect(modeOf(' Conversation ', 'on')).toBe('conversation')
  expect(modeOf('', 'on\n')).toBe('quiet')
  expect(modeOf('', 'off')).toBe('brief')
  expect(modeOf('loud', '')).toBe('brief')
})

test('columns line up the second column with spaces', async () => {
  expect(columns([['mode:', 'quiet'], ['speaking now:', 'no']], '  ')).toEqual([
    '  mode:          quiet',
    '  speaking now:  no',
  ])
})
