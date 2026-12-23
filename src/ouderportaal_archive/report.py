"""Turn portal HTML into plain lines and Markdown."""

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

BLOCKS = {"p", "div", "br", "table", "tr", "td", "li", "ul", "ol", "h1", "h2", "h3", "h4"}


@dataclass
class Moment:
    """One entry of the day rhythm, such as a meal or a nap."""

    title: str
    details: list[str] = field(default_factory=list)


@dataclass
class Entry:
    """What one provider recorded about one child on one day."""

    provider: str
    author: str = ""
    text: list[str] = field(default_factory=list)
    moments: list[Moment] = field(default_factory=list)
    photos: list[str] = field(default_factory=list)


class _Lines(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines: list[tuple[bool, str]] = []
        self._title = False
        self._buffer = ""

    def flush(self):
        text = " ".join(self._buffer.split())
        if text:
            self.lines.append((self._title, text))
        self._buffer = ""

    def handle_starttag(self, tag, attrs):
        classes = (dict(attrs).get("class") or "").split()
        if tag in BLOCKS:
            self.flush()
            self._title = False
        elif tag == "span":
            self._buffer += " "
        if "moment-title" in classes:
            self._title = True

    def handle_endtag(self, tag):
        if tag in BLOCKS:
            self.flush()
            self._title = False

    def handle_data(self, data):
        self._buffer += data


def _parse(html: str | None) -> list[tuple[bool, str]]:
    parser = _Lines()
    parser.feed(html or "")
    parser.close()
    parser.flush()
    return parser.lines


def text_lines(html: str | None) -> list[str]:
    return [text for _, text in _parse(html)]


def moments(html: str | None) -> list[Moment]:
    result: list[Moment] = []
    for is_title, text in _parse(html):
        if is_title or not result:
            result.append(Moment(text))
        else:
            result[-1].details.append(text)
    return result


def escape(text: str) -> str:
    text = re.sub(r"([\\`*_\[\]<>])", r"\\\1", text)
    text = re.sub(r"^(\d+)([.)])(?=\s)", r"\1\\\2", text)
    return re.sub(r"^(#|[-+](?=\s))", r"\\\1", text)


def markdown(child: str, day: str, entries: list[Entry]) -> str:
    """The day report. Photo names are files in the same folder."""
    out = [f"# {escape(child)}, {day}", ""]
    for entry in entries:
        out += [f"## {entry.provider.capitalize()}", ""]
        if entry.author:
            out += [f"Geschreven door: {escape(entry.author)}", ""]
        for line in entry.text:
            out += [escape(line), ""]
        if entry.moments:
            out += ["### Dagritme", ""]
            for moment in entry.moments:
                details = "; ".join(escape(detail) for detail in moment.details)
                out.append(f"- **{escape(moment.title)}**" + (f": {details}" if details else ""))
            out.append("")
        if entry.photos:
            out += ["### Foto's en video's", ""]
            for name in entry.photos:
                out += [f"[{name}]({name})" if name.endswith((".mp4", ".mov")) else f"![{name}]({name})", ""]
    return "\n".join(out).rstrip() + "\n"
