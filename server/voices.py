"""Kokoro's voices, and the pool each conversation's voice is picked from (stdlib only).

A voice name starts with its language letter and gender letter: zf_xiaoxiao is a
Mandarin Chinese (z) female (f) voice. A blend joins names with commas.
"""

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


def unknown_parts(voice):
    """The parts of a voice or blend that are not Kokoro voices."""
    parts = [p.strip() for p in voice.split(",")]
    return [p or "(empty)" for p in parts if p not in CATALOG]


def pool_for(main):
    """The main voice first, then its language's voices: same gender, then the other."""
    first = main.split(",")[0].strip()
    lang, gender = first[:1], first[1:2]
    same_language = [v for v in CATALOG if v[0] == lang]
    ordered = [v for v in same_language if v[1] == gender] + [v for v in same_language if v[1] != gender]
    return [main] + [v for v in ordered if v != main]


def describe(main, pool):
    """The text /speak voice shows: the main voice, the pool and every voice."""
    first = main.split(",")[0]
    code, name = LANGUAGES.get(first[:1], ("?", "unknown language"))
    lines = [
        f"Main voice: {main} ({GENDER_SIGNS.get(first[1:2], '')} {code}, {name})",
        f"Conversations take, in order: {', '.join(pool)}",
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
