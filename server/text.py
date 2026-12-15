"""Turn reply text into something a voice reads well."""
import re

# Applied in order; each is (pattern, replacement).
NORMALIZE = [
    (r"\be\.g\.", "for example"),
    (r"\bi\.e\.", "that is"),
    (r"\betc\.", "et cetera"),
    (r"\bvs\.?(?=\s)", "versus"),
    (r"~\s*(?=\d)", "about "),
    (r"≈\s*", "about "),
    (r"(\d)\s*×", r"\1 times"),
    (r"\s*×\s*", " by "),
    (r"\s*(→|->)\s*", " to "),
    (r"\s*&\s*", " and "),
    (r"(\d)\s*%", r"\1 percent"),
    (r"(\d)\s*ms\b", r"\1 milliseconds"),
    (r"(\d)\s+s\b", r"\1 seconds"),
    (r"(\d)\s*(KiB|KB)\b", r"\1 kilobytes"),
    (r"(\d)\s*(MiB|MB)\b", r"\1 megabytes"),
    (r"(\d)\s*(GiB|GB)\b", r"\1 gigabytes"),
    (r"#(\d+)", r"number \1"),
]


def strip_markdown(md):
    md = re.sub(r"```.*?```", " ", md, flags=re.S)
    md = re.sub(r"`([^`]*)`", r"\1", md)
    # A /phonemes/ target is Misaki's inline pronunciation: keep it for the pipeline.
    md = re.sub(r"!?\[([^\]]*)\]\((?!/[^)]*/\))[^)]*\)", r"\1", md)
    md = re.sub(r"https?://\S+", "a link", md)
    md = re.sub(r"^\s*(#+|>|[-*+]|\d+\.)\s+", "", md, flags=re.M)
    md = re.sub(r"^\s*\|.*\|\s*$", " ", md, flags=re.M)
    # Kept for NORMALIZE: a lone ~ ("about") and # before a number ("number").
    md = re.sub(r"[*_|]|~~|#(?!\d)", "", md)
    # Emoji and other symbols the voice would spell out.
    md = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", "", md)
    return re.sub(r"\s+", " ", md).strip()


def load_pronunciations(path):
    """Tab-separated `written<TAB>spoken` lines; # starts a comment."""
    pairs = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.startswith("#") or "\t" not in line:
                    continue
                written, spoken = line.rstrip("\n").split("\t", 1)
                if written:
                    pairs.append((written, spoken))
    except OSError:
        pass
    # Longest first, so "CLAUDE.md" wins over "CLAUDE".
    return sorted(pairs, key=lambda p: -len(p[0]))


def apply_pronunciations(text, pairs):
    for written, spoken in pairs:
        text = re.sub(rf"(?<!\w){re.escape(written)}(?!\w)", spoken, text)
    return text


def to_speech(text, pronunciations=()):
    text = strip_markdown(text)
    # Before NORMALIZE, so entries like "CLAUDE.md" are not split apart first.
    text = apply_pronunciations(text, pronunciations)
    for pattern, replacement in NORMALIZE:
        text = re.sub(pattern, replacement, text)
    return re.sub(r"\s+", " ", text).strip()
