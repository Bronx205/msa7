"""A private page on this Mac for choosing which files go."""

import json
import secrets
import threading
import webbrowser
from collections.abc import Callable, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files as package_files
from pathlib import PurePosixPath
from types import TracebackType
from typing import Self
from urllib.parse import parse_qs, urlsplit

from msa7.classify import Verdict
from msa7.whatsapp import MediaFile, Reviewed

MAX_BODY_BYTES = 5_000_000
POLL_SECONDS = 0.05
DATA_SLOT = "__DATA__"
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'none'; img-src 'self'; connect-src 'self'; "
        "style-src 'unsafe-inline'; script-src 'unsafe-inline'"
    ),
}


def _section(item: Reviewed) -> str:
    if item.file.kind == "video":
        return "video"
    return "suggested" if item.verdict is Verdict.SUGGEST else "unclear"


def _page(items: Sequence[Reviewed]) -> str:
    rows = [
        {
            "id": index,
            "name": PurePosixPath(item.file.path).name,
            "bytes": item.file.bytes,
            "section": _section(item),
            "ticked": item.verdict is Verdict.SUGGEST,
            "people": item.has_people,
            "thumb": item.thumb is not None,
        }
        for index, item in enumerate(items)
        if item.verdict is not Verdict.KEEP
    ]
    data = json.dumps({"items": rows, "kept": len(items) - len(rows)}).replace("<", "\\u003c")
    template = package_files("msa7").joinpath("review.html").read_text(encoding="utf-8")
    return template.replace(DATA_SLOT, data)


class ReviewServer:
    """Serves the page on 127.0.0.1 and waits for one answer."""

    def __init__(self, items: Sequence[Reviewed]) -> None:
        self.items = tuple(items)
        self.token = secrets.token_urlsafe(32)
        self.page = _page(self.items).encode()
        self._answered = threading.Event()
        self._chosen: tuple[int, ...] = ()
        self._http = ThreadingHTTPServer(("127.0.0.1", 0), _handler_for(self))
        self.host = f"127.0.0.1:{self._http.server_port}"
        self.url = f"http://{self.host}/?t={self.token}"

    def __enter__(self) -> Self:
        threading.Thread(target=self._http.serve_forever, args=(POLL_SECONDS,), daemon=True).start()
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._http.shutdown()
        self._http.server_close()

    def thumbnail(self, name: str) -> bytes | None:
        index = int(name) if name.isascii() and name.isdigit() else len(self.items)
        thumb = self.items[index].thumb if index < len(self.items) else None
        return thumb.read_bytes() if thumb is not None and thumb.exists() else None

    def parse_choice(self, body: bytes) -> tuple[int, ...] | None:
        """Valid item numbers, or None if anything in the request is off."""
        try:
            ids = json.loads(body)
        except ValueError:
            return None
        offered = {i for i, item in enumerate(self.items) if item.verdict is not Verdict.KEEP}
        if not isinstance(ids, list) or any(type(i) is not int or i not in offered for i in ids):
            return None
        return tuple(sorted(set(ids)))

    def answer(self, chosen: tuple[int, ...]) -> None:
        self._chosen = chosen
        self._answered.set()

    def wait(self) -> tuple[MediaFile, ...]:
        self._answered.wait()
        return tuple(self.items[index].file for index in self._chosen)


def _handler_for(server: ReviewServer) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            """Stay quiet: the terminal belongs to the msa7 prompts."""

        def _allowed(self) -> bool:
            token = parse_qs(urlsplit(self.path).query).get("t", [""])[0]
            right_token = secrets.compare_digest(token.encode(), server.token.encode())
            return right_token and self.headers.get("Host") == server.host

        def _reply(self, status: int, body: bytes = b"", kind: str = "text/plain") -> None:
            self.send_response(status)
            headers = {**SECURITY_HEADERS, "Content-Type": kind, "Content-Length": str(len(body))}
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if not self._allowed():
                self._reply(403)
            elif path == "/":
                self._reply(200, server.page, "text/html; charset=utf-8")
            else:
                name = path.removeprefix("/thumb/")
                picture = server.thumbnail(name) if name != path else None
                self._reply(404 if picture is None else 200, picture or b"", "image/jpeg")

        def do_POST(self) -> None:
            path = urlsplit(self.path).path
            length = self.headers.get("Content-Length", "")
            if not self._allowed():
                self._reply(403)
                return
            if not length.isdigit() or int(length) > MAX_BODY_BYTES:
                self._reply(400)
                return
            body = self.rfile.read(int(length))
            chosen = () if path == "/cancel" else server.parse_choice(body)
            if path not in ("/select", "/cancel") or chosen is None:
                self._reply(400)
                return
            self._reply(200)
            server.answer(chosen)

    return Handler


def run_review(
    items: Sequence[Reviewed], open_page: Callable[[str], object] = webbrowser.open
) -> tuple[MediaFile, ...]:
    """Show the page and block until the user submits or cancels."""
    with ReviewServer(items) as server:
        open_page(server.url)
        return server.wait()
