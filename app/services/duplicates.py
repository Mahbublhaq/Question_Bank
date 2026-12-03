"""Finds questions that look alike. Plain text similarity (no AI): it only *flags*,
the operator always decides."""
import difflib
import unicodedata


def normalize(text):
    """Lower-case, keep letters/digits and Bengali vowel signs, drop spaces and punctuation."""
    keep = [ch.lower() for ch in (text or "") if ch.isalnum() or unicodedata.category(ch).startswith("M")]
    return "".join(keep)


def similarity(a, b):
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return 0.0
    m = difflib.SequenceMatcher(None, na, nb, autojunk=False)
    if m.real_quick_ratio() < 0.5 or m.quick_ratio() < 0.5:
        return 0.0
    return m.ratio()


def find_duplicates(items, threshold=0.75):
    """items: list of (id, text). Returns {id: [(other_id, ratio), ...]} for similar pairs."""
    found = {}
    for i, (a_id, a_text) in enumerate(items):
        for b_id, b_text in items[i + 1:]:
            r = similarity(a_text, b_text)
            if r >= threshold:
                found.setdefault(a_id, []).append((b_id, r))
                found.setdefault(b_id, []).append((a_id, r))
    return found
