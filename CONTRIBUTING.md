# Contributing to Claude-Speak

Thank you for helping. These rules apply from version 0.6.0 on; earlier history
is left as it is.

## Commits: Conventional Commits

Every commit message follows [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/):

```
<type>(<optional scope>): <description>

<optional body>

<optional footer(s)>
```

- **Types:** `feat` (a new feature), `fix` (a bug fix), `docs`, `refactor`,
  `perf`, `test`, `build` (Nix, dependencies), `ci`, `style`, `chore`.
- **Scopes** name the part touched: `server`, `client`, `plugin` (the hooks
  module), `prompts`, `nix`, `release`.
- **Description:** imperative, lower case, no final period, about 72 characters
  at most: `feat(client): stop servers left from an older version`.
- **Breaking changes:** add `!` after the type or scope, and a
  `BREAKING CHANGE: <what to do>` footer. A change is breaking when users must act,
  for example when a setting in `.env` is renamed or removed.
- One logical change per commit.

## Versioning: derived from the commits

The version lives in `.claude-plugin/plugin.json` and follows
[Semantic Versioning](https://semver.org/). The commits since the last release
decide the next version:

| Commits since the last release | Before 1.0.0 | From 1.0.0 on |
|---|---|---|
| A breaking change (`!` or `BREAKING CHANGE:`) | minor | major |
| At least one `feat` | minor | minor |
| Only `fix` or `perf` | patch | patch |
| Only other types | no release needed | no release needed |

To release, bump the version in a commit of its own,
`chore(release): <version>`, tag it `v<version>`, and push the tag. Claude Code
only offers an update when the version changes, so a fix that users should get
needs a release.

## Comments: PEP 350 codetags

Keep comments short, and only where the code is not self-explanatory: say why,
not what. When a comment marks work or a known issue, start it with a
[PEP 350](https://peps.python.org/pep-0350/) codetag, in Python and TypeScript
alike:

```python
# TODO: retry once when the sound server restarts <jd 2026-12-11>
# FIXME: the clip is cut short when paplay is killed mid-buffer
# HACK: WSLg needs PULSE_SERVER set explicitly
```

The usual tags are `TODO` (work to do), `FIXME` (known broken), `BUG`
(a reported bug), `HACK` (a workaround to replace), `XXX` (needs attention), and
`NOTE` (a warning worth reading). The optional `<author date>` field at the end
says who wrote it and when. Search for them with
`grep -rnE '\b(TODO|FIXME|BUG|HACK|XXX)\b' server hooks`.

## Command output: a Usage section

A `/speak` command that takes parameters prints a short Usage section, like a
terminal tool, when it runs without arguments and after an error: the syntax
first, then a few examples. `[x]` is a parameter, `?[x]` an optional one
that falls back to the current setting. Build it with `client.usage()`:

```
Usage:
    /speak try [message] ?[voice] ?[volume] ?[speed]
    /speak try "Nice to meet you !" zf_xiaoxiao 0.5
```

Keep it simple and short.

## Before you push

```
nix develop                                  # Python, TypeScript and ruff, pinned
python3 -m unittest discover -s server       # server tests
claude plugin validate .                     # plugin manifest
claude plugin test .                         # plugin module tests
```

## Testing the speaking modes

Prompt changes (`prompts/`) have no automated tests: check them by hand. Load the
plugin from your working copy, set a mode with `/speak mode <mode>`, and send this
prompt from the repository's root:

```
Hi ! Can you tell me how this claude plugins works ? How does claude supports it ? When are each information exchanged ? What is going to the neural network and what is a classical program ?
```

It asks several questions at once, some precise and some loose, so it exercises
the structure of a long reply. In `present` mode, check that figures come before
the speech that refers to them, that their numbers never restart, that warnings
are said aloud, and that every spoken part is closed.
