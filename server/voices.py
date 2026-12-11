"""Kokoro's voices, and the pool each conversation's voice is picked from (stdlib only).

A voice name starts with its language letter and gender letter: zf_xiaoxiao is a
Mandarin Chinese (z) female (f) voice. A blend joins names with commas.
"""
import random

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

# Kokoro-82M v1.0, as listed in its VOICES.md.
CATALOG = [
    "af_heart", "af_alloy", "af_aoede", "af_bella", "af_jessica", "af_kore",
    "af_nicole", "af_nova", "af_river", "af_sarah", "af_sky",
    "am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam", "am_michael",
    "am_onyx", "am_puck", "am_santa",
    "bf_alice", "bf_emma", "bf_isabella", "bf_lily",
    "bm_daniel", "bm_fable", "bm_george", "bm_lewis",
    "ef_dora", "em_alex", "em_santa",
    "ff_siwis",
    "hf_alpha", "hf_beta", "hm_omega", "hm_psi",
    "if_sara", "im_nicola",
    "jf_alpha", "jf_gongitsune", "jf_nezumi", "jf_tebukuro", "jm_kumo",
    "pf_dora", "pm_alex", "pm_santa",
    "zf_xiaobei", "zf_xiaoni", "zf_xiaoxiao", "zf_xiaoyi",
    "zm_yunjian", "zm_yunxi", "zm_yunxia", "zm_yunyang",
]

GENDER_SIGNS = {"f": "♀️", "m": "♂️"}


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
    return "b" if voice[:1] == "b" else "a"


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


def unknown_parts(voice):
    """The parts of a voice or blend that are not Kokoro voices."""
    parts = [p.strip() for p in voice.split(",")]
    return [p or "(empty)" for p in parts if p not in CATALOG]


ENGLISH = "ab"


def tiers_for(main):
    """The voices conversations take, as tiers tried in order: the main voice, then
    its language and gender, its language and the other gender, English and its
    gender, English and the other gender. A voice is in its first tier only."""
    first = main.split(",")[0].strip()
    lang, gender = first[:1], first[1:2]
    other = {"f": "m", "m": "f"}.get(gender, "")
    tiers, seen = [[main]], {main}
    for langs, g in ((lang, gender), (lang, other), (ENGLISH, gender), (ENGLISH, other)):
        tier = [v for v in CATALOG if v[0] in langs and v[1] == g and v not in seen]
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


def describe_tiers(tiers):
    """One line per tier after the main voice, as /speak voice shows them."""
    return [f"  {i}. {', '.join(tier) or '(none)'}" for i, tier in enumerate(tiers[1:], 1)]


def describe(main, tiers):
    """The text /speak voice shows: the main voice, the tiers and every voice."""
    first = main.split(",")[0]
    code, name = LANGUAGES.get(first[:1], ("?", "unknown language"))
    lines = [
        f"Main voice: {main} ({GENDER_SIGNS.get(first[1:2], '')} {code}, {name})",
        f"The first conversation to speak gets {tiers[0][0]}; each next one a random",
        "free voice from the first of these groups that has one:",
        *describe_tiers(tiers),
        "When every voice is in use, a new conversation is not spoken and is warned.",
        "",
        "Voices (* main):",
    ]
    for lang, (code, name) in LANGUAGES.items():
        groups = []
        for gender, sign in GENDER_SIGNS.items():
            names = [v[3:] + ("*" if v == main else "") for v in CATALOG if v[0] == lang and v[1] == gender]
            if names:
                groups.append(f"{sign} {', '.join(names)}")
        lines.append(f"  {code:<6} {'   '.join(groups)}")
    lines += [
        "",
        "Choose one with /speak voice <name>, e.g. /speak voice af_bella",
        "(a blend joins names with commas: af_heart,af_bella).",
    ]
    return "\n".join(lines)
