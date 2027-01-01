"""Decide what to do with a picture. When in doubt, it is unclear."""

import re
import unicodedata
from dataclasses import dataclass
from enum import Enum

MAX_GREETING_WORDS = 40
MAX_PAGE_WORDS = 12
MAX_DIGITS = 4
DOCUMENT_LABELS = frozenset(
    "checkbook credit_card diagram chart map money newspaper passport receipt ticket".split()
)
# Apple Vision also gives these to plain greeting cards, so they only limit length.
PAGE_LABELS = frozenset({"document", "printed_page", "screenshot"})
GREETINGS = (
    "good morning",
    "good night",
    "good evening",
    "good afternoon",
    "have a nice day",
    "have a great day",
    "have a good day",
    "have a blessed day",
    "happy friday",
    "bonjour",
    "bonsoir",
    "bonne journée",
    "bonne soirée",
    "bonne nuit",
    "bon week-end",
    "bon vendredi",
    "صباح الخير",
    "صباح النور",
    "مساء الخير",
    "مساء النور",
    "تصبح على خير",
    "تصبحون على خير",
    "جمعة مباركة",
    "جمعة طيبة",
    "يوم سعيد",
    "نهارك سعيد",
)
_ARABIC_FORMS = str.maketrans({"ٱ": "ا", "ى": "ي", "ة": "ه", "ـ": None})


@dataclass(frozen=True)
class ImageFacts:
    faces: int
    humans: int
    text: str
    has_barcode: bool
    labels: frozenset[str]


class Verdict(Enum):
    KEEP = "keep"
    SUGGEST = "suggest"
    UNCLEAR = "unclear"


def _normalise(text: str) -> str:
    """Lower-case words without accents, Arabic vowel marks or punctuation."""
    decomposed = unicodedata.normalize("NFKD", text)
    bare = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.findall(r"\w+", bare.casefold().translate(_ARABIC_FORMS)))


_PHRASES = tuple(_normalise(phrase) for phrase in GREETINGS)


def classify(facts: ImageFacts | None) -> Verdict:
    if facts is None:
        return Verdict.UNCLEAR
    if facts.faces or facts.humans:
        return Verdict.KEEP
    text = _normalise(facts.text)
    if facts.has_barcode or facts.labels & DOCUMENT_LABELS:
        return Verdict.UNCLEAR
    word_limit = MAX_PAGE_WORDS if facts.labels & PAGE_LABELS else MAX_GREETING_WORDS
    if len(text.split()) > word_limit or sum(map(str.isdigit, text)) > MAX_DIGITS:
        return Verdict.UNCLEAR
    has_greeting = any(f" {phrase} " in f" {text} " for phrase in _PHRASES)
    return Verdict.SUGGEST if has_greeting else Verdict.UNCLEAR
