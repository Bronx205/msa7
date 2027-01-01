"""Decide what to do with a picture. When in doubt, it is unclear."""

import re
import unicodedata
from dataclasses import dataclass
from enum import Enum

# Words left once greetings and usual card wording are taken out. More than this
# and the picture is probably a message, receipt or ticket that says hello.
MAX_UNKNOWN_WORDS = 1
DOCUMENT_LABELS = frozenset(
    "checkbook credit_card diagram chart map money newspaper passport receipt ticket".split()
)
# Apple Vision also gives these to plain greeting cards, so they only rule out unknown words.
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
CARD_WORDS = (
    "a all and beautiful blessed blessings dear everyone family for friend friends great happy "
    "have joy love lovely morning my nice of peace smile smiles sweet the to very wish wishing "
    "with wonderful you your "
    "a amour amies amis ami amie avec belle beau bonne bon de des douce et excellente famille "
    "joie la le les mes mon ma merveilleuse paix pour sourire souhaite te toi tous toutes tout "
    "un une vous je "
    "و يا الله الخير بالخير والخير النور والنور الورد والورد البركة والبركة بالبركة السعادة "
    "والسعادة للجميع الجميع احبابي احبتي اصدقائي صديقي عائلتي جميل جميلة سعيد سعيدة حب محبة"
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


_PHRASES = tuple(sorted((_normalise(phrase) for phrase in GREETINGS), key=len, reverse=True))
_CARD_WORDS = frozenset(_normalise(CARD_WORDS).split())


def _is_greeting_card(text: str, allowed_unknown: int) -> bool:
    """True if the text is a greeting and next to nothing else."""
    rest = f" {text} "
    for phrase in _PHRASES:
        rest = rest.replace(f" {phrase} ", "  ")
    has_greeting = rest != f" {text} "
    unknown = [word for word in rest.split() if word not in _CARD_WORDS]
    return has_greeting and len(unknown) <= allowed_unknown


def classify(facts: ImageFacts | None) -> Verdict:
    if facts is None:
        return Verdict.UNCLEAR
    if facts.faces or facts.humans:
        return Verdict.KEEP
    text = _normalise(facts.text)
    if facts.has_barcode or facts.labels & DOCUMENT_LABELS:
        return Verdict.UNCLEAR
    if any(char.isdigit() for char in text):
        return Verdict.UNCLEAR
    allowed = 0 if facts.labels & PAGE_LABELS else MAX_UNKNOWN_WORDS
    return Verdict.SUGGEST if _is_greeting_card(text, allowed) else Verdict.UNCLEAR
