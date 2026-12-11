import { expect, test } from 'claude-code/testing'

import { spokenParts } from './register'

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
