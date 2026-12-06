"""Replaceable offline suggestion adapter."""

from dataclasses import dataclass
from difflib import SequenceMatcher
import unicodedata


def normalize(text):
    return "".join(char for char in unicodedata.normalize("NFKC", text).casefold()
                   if char.isalnum())


@dataclass(frozen=True)
class Suggestion:
    line_id: str
    score: float
    matched: str


class LocalAdapter:
    def suggest(self, reading, lines):
        normalized = normalize(reading)
        if not normalized:
            return []
        suggestions = []
        for line in lines:
            forms = (line.text, *line.variants)
            scores = [SequenceMatcher(None, normalized, normalize(form), autojunk=False).ratio()
                      for form in forms]
            best = max(range(len(forms)), key=scores.__getitem__)
            if scores[best] >= 0.60:
                suggestions.append(Suggestion(line.id, round(scores[best], 3), forms[best]))
        return sorted(suggestions, key=lambda candidate: -candidate.score)
