"""Detect user corrections to dictated text and turn them into dictionary
suggestions.

Flow: after SF SpeedRun pastes a transcript, the app waits a few seconds and
re-reads the focused text field (Accessibility API — the same permission that
enables pasting). If the user edited exactly one word or short phrase inside
what was pasted, that edit is a correction worth remembering: "heard X, meant
Y" — precisely what the dictionary fixes on the next dictation.

find_correction() is pure and unit-tested; focused_text() is the only part
that touches macOS.
"""
import difflib
import re

MAX_PHRASE_WORDS = 3
MAX_FIELD_LEN = 60
# A correction happens in place, seconds after the paste — the field shouldn't
# have grown by more than a sentence or two. Anything bigger (dictating into a
# large document) makes the word-level diff quadratically expensive AND
# meaningless, so bail before running it.
MAX_EXTRA_WORDS = 120
_EDGE_PUNCT = ",.;:!?…\"'“”‘’()[]{}"


def _words(text: str) -> list[str]:
    return re.findall(r"\S+", text)


def _strip_edges(phrase: str) -> str:
    return phrase.strip(_EDGE_PUNCT + " ")


def find_correction(pasted: str, current: str) -> tuple[str, str] | None:
    """If `current` (the field's text now) contains `pasted` with exactly one
    contiguous word/short-phrase edit, return (heard, replacement). Returns
    None for no edit, multiple edits, or restructurings — a rewrite is not a
    correction, and guessing wrong here would pollute the dictionary."""
    pasted = pasted.strip()
    if not pasted or not current or pasted in current:
        return None

    p_words = _words(pasted)
    c_words = _words(current)
    if not p_words or not c_words:
        return None
    if len(c_words) > len(p_words) + MAX_EXTRA_WORDS:
        return None  # focused field is a whole document, not our paste + an edit

    ops = difflib.SequenceMatcher(None, p_words, c_words, autojunk=False).get_opcodes()

    replace = None
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal":
            continue
        if tag == "insert" and (i1 == 0 or i1 == len(p_words)):
            continue  # surrounding document text before/after the pasted region
        if tag == "replace" and replace is None:
            replace = (i1, i2, j1, j2)
            continue
        return None  # deletions, interior insertions, or a second edit

    if replace is None:
        return None
    i1, i2, j1, j2 = replace
    if (i2 - i1) > MAX_PHRASE_WORDS or (j2 - j1) > MAX_PHRASE_WORDS:
        return None

    heard = _strip_edges(" ".join(p_words[i1:i2]))
    replacement = _strip_edges(" ".join(c_words[j1:j2]))
    if not heard or not replacement:
        return None
    if heard == replacement:
        return None  # only surrounding punctuation changed
    if len(heard) > MAX_FIELD_LEN or len(replacement) > MAX_FIELD_LEN:
        return None
    if "\n" in heard or "\n" in replacement:
        return None
    if not any(ch.isalnum() for ch in heard) or not any(ch.isalnum() for ch in replacement):
        return None
    return heard, replacement


def focused_text() -> str | None:
    """The text of the UI element that currently has keyboard focus, via the
    Accessibility API. None when there is no focused text element, the app
    doesn't expose its text (some Electron/secure fields), or the Accessibility
    permission is missing. Never raises."""
    try:
        from ApplicationServices import (
            AXUIElementCopyAttributeValue,
            AXUIElementCreateSystemWide,
            kAXFocusedUIElementAttribute,
            kAXValueAttribute,
        )

        system = AXUIElementCreateSystemWide()
        err, focused = AXUIElementCopyAttributeValue(
            system, kAXFocusedUIElementAttribute, None
        )
        if err != 0 or focused is None:
            return None
        err, value = AXUIElementCopyAttributeValue(focused, kAXValueAttribute, None)
        if err != 0 or value is None:
            return None
        text = str(value)
        return text if text else None
    except Exception:
        return None
