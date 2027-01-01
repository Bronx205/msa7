import http.client
import json
import re
import threading
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from msa7.classify import Verdict
from msa7.review import ReviewServer, run_review
from msa7.whatsapp import MediaFile, Reviewed

NAME = "<!--<script><b>صباح.jpg"  # a real file name cannot contain a slash


def item(name: str, verdict: Verdict, thumb: Path | None = None) -> Reviewed:
    kind = "video" if name.endswith("mp4") else "image"
    return Reviewed(MediaFile(f"/sdcard/x/{name}", 5, 1, kind), verdict, None, thumb)


@pytest.fixture
def items(tmp_path: Path) -> list[Reviewed]:
    thumb = tmp_path / "0.jpg"
    thumb.write_bytes(b"jpegdata")
    return [
        item(NAME, Verdict.SUGGEST, thumb),
        item("unclear.jpg", Verdict.UNCLEAR),
        item("family.jpg", Verdict.KEEP),
        item("v.mp4", Verdict.UNCLEAR),
    ]


@pytest.fixture
def server(items: list[Reviewed]) -> Iterator[ReviewServer]:
    with ReviewServer(items) as running:
        yield running


def ask(
    server: ReviewServer,
    path: str,
    method: str = "GET",
    body: object = None,
    token: str | None = None,
    host: str | None = None,
) -> tuple[int, str]:
    address = urlsplit(server.url)
    assert address.hostname == "127.0.0.1" and address.port
    good = parse_qs(address.query)["t"][0]
    connection = http.client.HTTPConnection(address.hostname, address.port, timeout=5)
    data = None if body is None else json.dumps(body)
    headers = {"Host": host or address.netloc}
    connection.request(method, f"{path}?t={good if token is None else token}", data, headers)
    reply = connection.getresponse()
    return reply.status, reply.read().decode()


def embedded(page: str) -> dict[str, object]:
    match = re.search(r'<script id="data" type="application/json">(.*?)</script>', page, re.S)
    assert match
    return dict(json.loads(match.group(1)))


@pytest.mark.parametrize("path", ["/", "/thumb/0"])
def test_wrong_token_or_host_is_forbidden(server: ReviewServer, path: str) -> None:
    assert ask(server, path)[0] == 200
    assert ask(server, path, token="wrong")[0] == 403
    assert ask(server, path, token="")[0] == 403
    assert ask(server, path, host="evil.example")[0] == 403


def test_posts_need_the_token_too(server: ReviewServer) -> None:
    assert ask(server, "/select", "POST", [0], token="wrong")[0] == 403
    assert ask(server, "/cancel", "POST", [], token="wrong")[0] == 403


def test_only_suggestions_start_ticked_and_people_are_absent(server: ReviewServer) -> None:
    data = embedded(ask(server, "/")[1])
    rows = data["items"]
    assert isinstance(rows, list)
    assert [(r["name"], r["ticked"], r["section"]) for r in rows] == [
        (NAME, True, "suggested"),
        ("unclear.jpg", False, "unclear"),
        ("v.mp4", False, "video"),
    ]
    assert data["kept"] == 1


def test_file_names_cannot_break_out_of_the_page(server: ReviewServer) -> None:
    assert "<b>" not in ask(server, "/")[1]


def test_thumbnails_are_served_only_where_they_exist(server: ReviewServer) -> None:
    assert ask(server, "/thumb/0") == (200, "jpegdata")
    for path in ("/thumb/1", "/thumb/99", "/thumb/-1", "/thumb/x", "/etc/passwd"):
        assert ask(server, path)[0] == 404


@pytest.mark.parametrize("body", [[99], [-1], [2], ["0"], [True], {"a": 1}, None])
def test_unknown_selection_is_rejected(server: ReviewServer, body: object) -> None:
    assert ask(server, "/select", "POST", body)[0] == 400


@pytest.mark.parametrize(
    ("path", "body", "expected"),
    [("/select", [3, 0, 0], [0, 3]), ("/select", [], []), ("/cancel", [], [])],
)
def test_run_review_returns_the_choice(
    items: list[Reviewed], path: str, body: list[int], expected: list[int]
) -> None:
    replies: list[int] = []

    def browser(url: str) -> None:
        address = urlsplit(url)

        def act() -> None:
            connection = http.client.HTTPConnection(address.netloc, timeout=5)
            connection.request("POST", f"{path}?{address.query}", json.dumps(body))
            replies.append(connection.getresponse().status)

        threading.Thread(target=act).start()

    chosen = run_review(items, open_page=browser)
    assert chosen == tuple(items[i].file for i in expected)
