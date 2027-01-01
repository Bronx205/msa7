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


MESSAGES = [
    "CAFE ATLAS\nBonjour\n2 cafés 30 DH\nMerci de votre visite",
    "CAFE ATLAS\nBonjour\nMerci",
    "TRAIN Casablanca - Rabat\nBonjour et bon voyage\nVoie 4 Place 12",
    "Clinique Atlas\nBonjour Mme Alami, votre rendez-vous est confirmé lundi",
    "Good morning\nThe door code is 4821",
    "Good morning 4821",
    "Bonjour\nLe mot de passe du wifi est soleil",
    "صباح الخير\nموعدك مع الطبيب يوم الاثنين",
    "صباح الخير ٠٩",
    "Bonjour Madame, nous confirmons la réception de votre dossier",
]


@pytest.mark.parametrize("text", MESSAGES)
def test_messages_that_open_with_a_greeting_are_unclear(text: str) -> None:
    assert classify(facts(text)) is Verdict.UNCLEAR


@pytest.mark.parametrize(
    "text",
    [
        "Good morning my dear friends, have a blessed day",
        "Bonne journée à tous mes amis",
        "صباح الخير والنور يا أصدقائي",
        "Good morning Fatima",
    ],
)
def test_card_wording_and_one_unknown_word_are_still_suggested(text: str) -> None:
    assert classify(facts(text)) is Verdict.SUGGEST


def test_page_like_pictures_allow_no_unknown_word() -> None:
    labels = frozenset({"screenshot"})
    assert classify(facts("Good morning friends", labels=labels)) is Verdict.SUGGEST
    assert classify(facts("Good morning Fatima", labels=labels)) is Verdict.UNCLEAR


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
