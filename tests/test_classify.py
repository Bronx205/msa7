import pytest

from msa7.classify import ImageFacts, Verdict, classify


def facts(
    text: str = "",
    faces: int = 0,
    humans: int = 0,
    has_barcode: bool = False,
    labels: frozenset[str] = frozenset(),
) -> ImageFacts:
    return ImageFacts(faces, humans, text, has_barcode, labels)


def test_failed_analysis_is_unclear() -> None:
    assert classify(None) is Verdict.UNCLEAR


@pytest.mark.parametrize("people", [{"faces": 1}, {"humans": 1}])
def test_people_are_kept_even_with_a_greeting(people: dict[str, int]) -> None:
    assert classify(facts("Good morning", **people)) is Verdict.KEEP


def test_barcode_is_unclear() -> None:
    assert classify(facts("Good morning", has_barcode=True)) is Verdict.UNCLEAR


@pytest.mark.parametrize("label", ["receipt", "ticket", "passport", "money"])
def test_document_like_pictures_are_unclear(label: str) -> None:
    assert classify(facts("Bonjour", labels=frozenset({label}))) is Verdict.UNCLEAR


@pytest.mark.parametrize("label", ["document", "screenshot", "printed_page"])
def test_page_like_pictures_are_suggested_only_when_short(label: str) -> None:
    labels = frozenset({label})
    assert classify(facts("good morning " + "word " * 10, labels=labels)) is Verdict.SUGGEST
    assert classify(facts("good morning " + "word " * 11, labels=labels)) is Verdict.UNCLEAR


def test_many_digits_are_unclear() -> None:
    assert classify(facts("Bonjour 2026")) is Verdict.SUGGEST
    assert classify(facts("Bonjour, facture 2026 total 120")) is Verdict.UNCLEAR
    assert classify(facts("صباح الخير ٠٩:٤١ ١٢")) is Verdict.UNCLEAR


def test_long_text_is_unclear() -> None:
    assert classify(facts("good morning " + "word " * 38)) is Verdict.SUGGEST
    assert classify(facts("good morning " + "word " * 39)) is Verdict.UNCLEAR


@pytest.mark.parametrize(
    "text",
    [
        "GOOD MORNING",
        "Good\nMorning!",
        "Have a nice day",
        "Bonjour",
        "Bonne journée",
        "BONNE JOURNEE",
        "Bonne nuit",
        "صباح الخير",
        "صَبَاحُ الخير",
        "صبـــاح الخير",
        "مساء الخير",
        "جمعة مباركة",
    ],
)
def test_greetings_are_suggested(text: str) -> None:
    assert classify(facts(text)) is Verdict.SUGGEST


@pytest.mark.parametrize("text", ["", "Invoice 2026", "Réservation", "Bonjourno", "الخير"])
def test_other_pictures_are_unclear(text: str) -> None:
    assert classify(facts(text)) is Verdict.UNCLEAR
