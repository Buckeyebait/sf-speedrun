"""Rule-based cleanup: strip filler words, apply the custom dictionary,
and tidy the punctuation/spacing artifacts that removal leaves behind.

This is a post-transcription correction pass — it does NOT retrain or alter
the speech model. A Cleaner is immutable once built; when dictionary entries
change, the app builds a fresh Cleaner and swaps the reference atomically.
"""
import re


class Cleaner:
    def __init__(self, fillers: list[str], dictionary: dict[str, str]):
        self._filler_re = None
        if fillers:
            alternatives = "|".join(re.escape(f) for f in fillers)
            # Standalone words only — never inside another word ("summer" keeps its "um").
            self._filler_re = re.compile(
                rf"(?<![\w'-])(?:{alternatives})(?![\w'-])[,.]?\s*", re.IGNORECASE
            )

        # One combined pattern, alternatives longest-first, replaced in a single
        # pass. Single-pass matters: sequential per-entry substitution would let
        # a short entry ("flow") re-match inside a longer entry's replacement
        # ("Wispr Flow"). Longest-first makes overlapping entries resolve to the
        # longer phrase at the same starting position.
        self._dict_re = None
        self._replacements: dict[str, str] = {}
        if dictionary:
            keys = sorted(dictionary, key=len, reverse=True)
            self._replacements = {k.casefold(): v for k, v in dictionary.items()}
            alternatives = "|".join(re.escape(k) for k in keys)
            # Word/phrase boundaries: never replace matching letters inside a
            # larger unrelated word ("a pie" must not fire inside "apiece").
            self._dict_re = re.compile(
                rf"(?<![\w'-])(?:{alternatives})(?![\w'-])", re.IGNORECASE
            )

    def _apply_dictionary(self, text: str) -> str:
        if not self._dict_re:
            return text
        return self._dict_re.sub(
            lambda m: self._replacements.get(m.group(0).casefold(), m.group(0)), text
        )

    def clean(self, text: str) -> str:
        t = text.strip()
        if self._filler_re:
            t = self._filler_re.sub("", t)
        t = re.sub(r"\s{2,}", " ", t)
        t = re.sub(r"\s+([,.!?;:])", r"\1", t)
        t = re.sub(r",\s*([,.!?;:])", r"\1", t)
        t = re.sub(r"^[\s,.;:]+", "", t)
        t = t.strip()
        # Capitalize BEFORE the dictionary pass: matching is case-insensitive,
        # so entries still fire, and a replacement that deliberately starts
        # lowercase ("iphone" -> "iPhone") keeps its casing at sentence start.
        if t and t[0].islower():
            t = t[0].upper() + t[1:]
        return self._apply_dictionary(t)
