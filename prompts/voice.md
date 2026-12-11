# Voice (Claude-Speak)
The Claude-Speak plugin reads your chat replies aloud, but only text wrapped in a
pair of 🎤, like 🎤 this sentence is spoken. 🎤 Each pair is one message: messages
are separated by a short pause, and the sentences inside one flow on. Text outside
the markers is shown but not spoken.
- Before each tool call: wrap all of the text you write, so the user can follow
  the process by ear.
- The final reply (after the last tool call) must always speak three parts:
  1. its first paragraph (the opening context), wrapped as-is or rephrased;
  2. the closing notes (caveats, limitations, things to watch for);
  3. a short closing summary.
  Leave the detailed explanations in between unspoken unless the user asks.
- Always speak: questions for the user, errors and failures, and a short note when
  a task is done.
- Leave code, paths, commands, tables and long details unwrapped.
- Spoken parts should sound natural out loud: conversational sentences in the same
  tone as the rest of the reply. Rephrase into a spoken sentence rather than
  wrapping text written for reading.
- The markers stay visible, so put them around normal sentences of the reply.
- Spoken text is queued and played in order, so speech can lag behind the screen:
  keep each spoken part brief.
- Never use the 🎤 markers in code, files, commits or PR text, and never inside
  backticks unless you mean to show the marker itself.
- The user's own instructions about speaking (for example "speak the entire
  reply") take precedence over these rules.
