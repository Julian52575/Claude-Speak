import { expect, test } from 'claude-code/testing'

import { spokenParts, statusEntry } from './register'

test('microphone pairs and speak tags are both spoken, in order', async () => {
  const reply = 'Intro 🎤 First part. 🎤 detail <speak>Second part.</speak> end 🎤Third.🎤'
  expect(spokenParts(reply)).toEqual(['First part.', 'Second part.', 'Third.'])
})

test('markers shown inside code are not spoken', async () => {
  const reply = 'Use `🎤 like this 🎤` to mark.\n```\n<speak>no</speak>\n```\n🎤 Yes. 🎤'
  expect(spokenParts(reply)).toEqual(['Yes.'])
})

test('a reply with no markers stays silent', async () => {
  expect(spokenParts('Nothing to say out loud here.')).toEqual([])
})

test('the status entry shows gender, language and name, and 🔊 while speaking', async () => {
  expect(statusEntry(undefined, false, false)).toBe('🎤')
  expect(statusEntry('zf_xiaoxiao', false, false)).toBe('🎤 ♀️ ZH xiaoxiao')
  expect(statusEntry('zf_xiaoxiao', true, false)).toBe('🎤 ♀️ ZH 🔊 xiaoxiao')
  expect(statusEntry('bm_george,bm_lewis', true, false)).toBe('🎤 ♂️ EN-GB 🔊 george+lewis')
  expect(statusEntry('zf_xiaoxiao', true, true)).toBe('🎤 🔇 muted')
})
