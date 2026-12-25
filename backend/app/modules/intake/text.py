"""Reduce email HTML to text without loading external resources."""

import re
from html import unescape
from html.parser import HTMLParser

from app.modules.intake.limits import invalid_file


class _PlainHTML(HTMLParser):
    _SKIP = {"head", "script", "style", "template", "svg"}
    _BREAK = {"br", "p", "div", "li", "tr", "blockquote"}

    def __init__(self) -> None:
        super().__init__()
        self.text: list[str] = []
        self.hidden: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._SKIP:
            self.hidden.append(tag)
        elif tag in self._BREAK and not self.hidden:
            self.text.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self.hidden and self.hidden[-1] == tag:
            self.hidden.pop()
        elif tag in self._BREAK and not self.hidden:
            self.text.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.text.append(data)


def body_text(bodies: dict[str, str]) -> str:
    html = bodies.get("text/html", "")
    # Even the unused HTML alternative is retained in the original message.
    if re.search(r"(?i)\bdata\s*:\s*(?:[\w.+-]+/|;base64|,)", unescape(html)):
        raise invalid_file()
    if plain := bodies.get("text/plain", "").strip():
        return plain
    parser = _PlainHTML()
    parser.feed(html)
    parser.close()
    return "".join(parser.text).strip()
