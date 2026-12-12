"""Kokoro's voices, where they come from, and the pool each conversation's voice is
picked from (stdlib only).

A voice name starts with its language letter and gender letter: zf_xiaoxiao is a
Mandarin Chinese (z) female (f) voice. Each voice belongs to a source: a Kokoro
model repository and the voices made for it (sources.json). A voice spec names a
voice or a blend of voices of one source, as parts joined with commas, each
`[source/]name[:weight]`: af_bella, af_heart:0.7,af_bella:0.3, v1.1-zh/zf_001.
"""
from __future__ import annotations

import json
import math
import os
import random
import textwrap
from dataclasses import dataclass

BUILTIN_SOURCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sources.json")

LANGUAGES = {
    "a": ("EN-US", "American English"),
    "b": ("EN-GB", "British English"),
    "e": ("ES", "Spanish"),
    "f": ("FR", "French"),
    "h": ("HI", "Hindi"),
    "i": ("IT", "Italian"),
    "j": ("JA", "Japanese"),
    "p": ("PT-BR", "Brazilian Portuguese"),
    "z": ("ZH", "Mandarin Chinese"),
}

# Other names accepted for the reply language, besides the codes above.
LANGUAGE_ALIASES = {
    "en": "a", "english": "a", "us": "a", "gb": "b", "uk": "b", "en-uk": "b",
    "spanish": "e", "french": "f", "hindi": "h", "italian": "i",
    "jp": "j", "japanese": "j", "pt": "p", "br": "p", "portuguese": "p",
    "cn": "z", "zh-cn": "z", "chinese": "z", "mandarin": "z",
}

GENDER_SIGNS = {"f": "♀️", "m": "♂️"}


@dataclass(frozen=True)
class Source:
    id: str
    repo: str
    model: str
    voices: tuple
    # (from, to, factor): the speed falls linearly to `factor` between `from` and
    # `to` phonemes, for models that rush long sentences.
    slowdown: tuple | None = None

    def speed_factor(self, phonemes):
        if not self.slowdown:
            return 1.0
        start, end, factor = self.slowdown
        if phonemes <= start:
            return 1.0
        if phonemes >= end:
            return factor
        return 1.0 - (1.0 - factor) * (phonemes - start) / (end - start)


@dataclass(frozen=True)
class Part:
    source: str
    name: str
    weight: float


def read_sources(path):
    """The sources in the JSON file at `path`; ValueError if it is malformed."""
    with open(path, encoding="utf-8") as f:
        entries = json.load(f)
    if not isinstance(entries, list):
        raise ValueError(f"{path}: expected a list of sources")
    sources = []
    for entry in entries:
        try:
            source_id, repo, model = entry["id"], entry["repo"], entry["model"]
            names = tuple(entry["voices"])
            slow = entry.get("slow_long_sentences")
            slowdown = (float(slow["from"]), float(slow["to"]), float(slow["factor"])) if slow else None
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"{path}: a source needs id, repo, model and voices ({e!r})") from e
        # These characters separate the parts of a voice spec.
        if not source_id or any(c in source_id for c in "/:,"):
            raise ValueError(f"{path}: source id {source_id!r} must not contain / : or ,")
        bad = [n for n in names if not isinstance(n, str) or any(c in n for c in "/:,")]
        if bad:
            raise ValueError(f"{path}: invalid voice names in {source_id}: {bad}")
        sources.append(Source(source_id, repo, model, names, slowdown))
    return sources


class Catalog:
    """Every voice of every source. A bare name is the first source's that has it;
    `source/name` picks another."""

    def __init__(self, sources, warnings=()):
        self.sources = {s.id: s for s in sources}
        self.warnings = list(warnings)

    @classmethod
    def load(cls, extra_path=None):
        """The built-in sources, then those in `extra_path`; an extra source with a
        built-in id replaces it. A broken extra file is skipped with a warning."""
        sources = {s.id: s for s in read_sources(BUILTIN_SOURCES)}
        warnings = []
        if extra_path and os.path.exists(extra_path):
            try:
                sources.update((s.id, s) for s in read_sources(extra_path))
            except (OSError, ValueError) as e:
                warnings.append(f"ignored {extra_path}: {e}")
        return cls(sources.values(), warnings)

    def owner(self, name):
        """The id of the first source with a voice called `name`, or None."""
        return next((s.id for s in self.sources.values() if name in s.voices), None)

    def ref(self, source_id, name):
        """How to write a voice: bare when its name leads to its source."""
        return name if self.owner(name) == source_id else f"{source_id}/{name}"

    def parse(self, spec):
        """The parts of a voice spec; ValueError naming what is wrong."""
        parts = []
        for raw in spec.split(","):
            raw = raw.strip()
            ref, has_weight, weight_text = raw.partition(":")
            if not ref:
                raise ValueError("a voice name is missing")
            weight = 1.0
            if has_weight:
                try:
                    weight = float(weight_text)
                except ValueError:
                    raise ValueError(f"{raw}: the weight after ':' must be a number") from None
                if not (weight > 0 and math.isfinite(weight)):
                    raise ValueError(f"{raw}: the weight must be above 0")
            source_id, has_source, name = ref.rpartition("/")
            if has_source:
                if source_id not in self.sources:
                    raise ValueError(f"unknown source {source_id!r} (sources: {', '.join(self.sources)})")
                if name not in self.sources[source_id].voices:
                    raise ValueError(f"unknown voice {name!r} in source {source_id}")
            else:
                source_id = self.owner(name)
                if source_id is None:
                    raise ValueError(f"unknown voice {name!r}")
            parts.append(Part(source_id, name, weight))
        if len({p.source for p in parts}) > 1:
            raise ValueError("a blend takes voices of one source only, as each source has its own"
                             f" model: {', '.join(sorted({p.source for p in parts}))}")
        if len({p.name for p in parts}) < len(parts):
            raise ValueError("a blend names each voice once")
        return parts

    def canonical(self, parts):
        """The spec for `parts`, weights scaled to add up to 1 and left out when equal."""
        weights = normalized(parts)
        refs = [self.ref(p.source, p.name) for p in parts]
        if max(weights) - min(weights) < 1e-9:
            return ",".join(refs)
        return ",".join(f"{ref}:{w:.3g}" for ref, w in zip(refs, weights))

    def normalize(self, spec):
        return self.canonical(self.parse(spec))


def normalized(parts):
    total = sum(p.weight for p in parts)
    return [p.weight / total for p in parts]


def first_name(spec):
    """The first voice name of a spec, without its source and weight."""
    return spec.split(",")[0].split(":")[0].rpartition("/")[2].strip()


def language_letter(name):
    """Kokoro's language letter for a language code, alias or letter; None if unknown."""
    name = name.strip().lower().replace("_", "-")
    if name in LANGUAGES:
        return name
    for letter, (code, _) in LANGUAGES.items():
        if name == code.lower():
            return letter
    return LANGUAGE_ALIASES.get(name)


def lang_for(voice, language="auto"):
    """The language letter text is pronounced in: the reply language when set, else
    English (British for a British voice); other voices keep their own accent."""
    letter = language_letter(language or "auto")
    if letter:
        return letter
    return "b" if first_name(voice)[:1] == "b" else "a"


def describe_languages(current):
    lines = [f"Reply language: {current}", "", "Languages:"]
    lines += [f"  {code.lower():<6} {name}" for code, name in LANGUAGES.values()]
    lines += [
        "  auto   English, or British English for a British voice",
        "",
        "Choose one with /speak language <code>, e.g. /speak language fr.",
        "It sets how replies are pronounced; the voice keeps its own accent.",
    ]
    return "\n".join(lines)


ENGLISH = "ab"


def tiers_for(main, catalog):
    """The voices conversations take, as tiers tried in order: the main voice, then,
    from its source, its language and gender, its language and the other gender,
    English and its gender, English and the other gender. A voice is in its first
    tier only. Staying in one source keeps one model loaded."""
    parts = catalog.parse(main)
    main = catalog.canonical(parts)
    source, first = parts[0].source, parts[0].name
    lang, gender = first[:1], first[1:2]
    other = {"f": "m", "m": "f"}.get(gender, "")
    pool = [catalog.ref(source, n) for n in catalog.sources[source].voices]
    tiers, seen = [[main]], {main}
    for langs, g in ((lang, gender), (lang, other), (ENGLISH, gender), (ENGLISH, other)):
        tier = [v for v in pool if first_name(v)[:1] in langs and first_name(v)[1:2] == g and v not in seen]
        seen.update(tier)
        tiers.append(tier)
    return tiers


def pick(tiers, taken, rng=random):
    """A random free voice from the first tier that has one; None when all are taken."""
    for tier in tiers:
        free = [v for v in tier if v not in taken]
        if free:
            return rng.choice(free)
    return None


def describe_tiers(tiers, shown=8):
    """One line per tier after the main voice, as /speak voice shows them."""
    lines = []
    for i, tier in enumerate(tiers[1:], 1):
        names = ", ".join(tier[:shown]) + (f" and {len(tier) - shown} more" if len(tier) > shown else "")
        lines.append(f"  {i}. {names or '(none)'}")
    return lines


def describe(main, tiers, catalog):
    """The text /speak voice shows: the main voice, the tiers and every voice."""
    first = first_name(main)
    code, name = LANGUAGES.get(first[:1], ("?", "unknown language"))
    in_main = set()
    try:
        in_main = {(p.source, p.name) for p in catalog.parse(main)}
    except ValueError:
        pass
    lines = [
        *(f"Warning: {w}" for w in catalog.warnings),
        f"Main voice: {main} ({GENDER_SIGNS.get(first[1:2], '')} {code}, {name})",
        f"The first conversation to speak gets {tiers[0][0]}; each next one a random",
        "free voice from the first of these groups that has one:",
        *describe_tiers(tiers),
        "When every voice is in use, a new conversation is not spoken and is warned.",
        "",
        "Voices by source (* in the main voice):",
    ]
    for source in catalog.sources.values():
        lines.append(f"{source.id}  ({source.repo})")
        for lang, (code, _) in LANGUAGES.items():
            for gender, sign in GENDER_SIGNS.items():
                names = [n[3:] + ("*" if (source.id, n) in in_main else "")
                         for n in source.voices if n[:1] == lang and n[1:2] == gender]
                if names:
                    lines += textwrap.wrap(", ".join(names), 88, initial_indent=f"  {code:<6}{sign} ",
                                           subsequent_indent=" " * 11)
    lines += [
        "",
        "Choose one with /speak voice <name>, e.g. /speak voice af_bella.",
        "Blend voices of one source with commas, weighted with ':' if you like:",
        "  /speak voice af_heart:0.7,af_bella:0.3  (weights are scaled to add up to 1)",
        "A name that several sources share takes its source first: v1.1-zh/zf_001.",
        "Voices of another source load its model too, about 0.5 GB more RAM.",
    ]
    return "\n".join(lines)
