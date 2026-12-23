import re
import subprocess
from datetime import date
from pathlib import Path

import pytest

from ouderportaal_archive import book, cli
from ouderportaal_archive.archive import Archive, write_json
from ouderportaal_archive.book import CLASSIC, BookError, html, make_books
from ouderportaal_archive.branding import Branding
from ouderportaal_archive.config import ConfigError, Provider
from ouderportaal_archive.report import Entry

DOCS = Path(__file__).parents[1] / "docs" / "yearbook-style.md"
DAY = date(2026, 3, 4)
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2 1"><rect width="2" height="1"/></svg>'
CARE = Branding("Demo Care", "#0a7d5a", Path("logo-demo.svg"))
CLUB = Branding("Other Club", "#ffd400", Path("logo-other.png"))
WHEN = 1772578800000  # 2026-03-04 00:00 in the Netherlands


def page(brands: dict[str, Branding]) -> str:
    days = {DAY: [Entry(key, "Juf", ["Dag"]) for key in brands]}
    return html("Kind", 2026, days, lambda day, name: None, brands)


def cover(text: str) -> str:
    return re.search(r"<div class='cover.*?(?=<h2>)", text).group()


def reports(text: str) -> list[str]:
    return re.findall(r"<section .*?</section>", text)


def test_one_provider():
    text = page({"demo": CARE})
    [report] = reports(text)
    assert report.startswith("<section class='report' data-provider='demo' style='--provider-color: #0a7d5a'>")
    assert "<img class='logo' src='logo-demo.svg' alt='Demo Care'>" in report
    assert "<span class='provider-name'>Demo Care</span><span class='author'>, Juf</span>" in report
    assert cover(text).startswith(
        "<div class='cover single-provider' data-provider='demo' style='--provider-color: #0a"
    )
    assert "src='logo-demo.svg'" in cover(text)


def test_two_providers():
    text = page({"demo": CARE, "other": CLUB})
    first, second = reports(text)
    assert "#0a7d5a" in first and "logo-demo.svg" in first and "#ffd400" not in first
    assert "#ffd400" in second and "logo-other.png" in second and "#0a7d5a" not in second
    assert cover(text).startswith("<div class='cover multiple-providers'><h1>")
    assert "--provider-color" not in cover(text)
    assert re.findall(r"src='(.*?)'", cover(text)) == ["logo-demo.svg", "logo-other.png"]


def test_no_branding():
    text = page({"demo": Branding("Demo")})
    assert "<section class='report' data-provider='demo'><h3><span class='provider-name'>Demo</span>" in text
    assert "<img" not in text and "--provider-color" not in text
    assert cover(text) == "<div class='cover single-provider' data-provider='demo'><h1>Kind</h1><p>2026</p></div>"


def test_logo_background():
    text = page({"demo": Branding("Demo", None, Path("logo-demo.svg"), "#123456")})
    assert text.count("style='background-color: #123456'>") == 2


def test_display_name_with_markup_is_escaped():
    text = page({"demo": Branding("<b a='1'>&", None, Path("logo-demo.svg"))})
    assert "<b " not in text
    assert text.count("&lt;b a=&#x27;1&#x27;&gt;&amp;") == 3


def test_cover_shows_the_name_of_a_provider_without_a_logo():
    text = page({"demo": CARE, "other": Branding("<Other>", "#ffd400")})
    assert "<img class='logo' src='logo-demo.svg' alt='Demo Care'><span class='cover-name'>&lt;Other&gt;</span>" in (
        cover(text)
    )
    assert "Demo Care</span>" not in cover(text)


def test_cover_of_providers_without_logos_has_only_child_and_year():
    text = page({"demo": Branding("Demo", "#0a7d5a"), "other": Branding("Other")})
    assert cover(text) == "<div class='cover multiple-providers'><h1>Kind</h1><p>2026</p></div>"


@pytest.fixture
def archive(tmp_path):
    """Two children. Only the second one has reports of the provider other."""
    archive = Archive(tmp_path / "archive", lambda message: None)
    for key, child in (("demo", "Een"), ("demo", "Twee"), ("other", "Twee")):
        data = archive.load(key)
        card = {"type": "note", "date": WHEN, "children": [{"id": child, "firstName": child}]}
        data["cards"][child] = card
        write_json(archive.data_path(key), data)
    return archive


@pytest.fixture
def printed(monkeypatch):
    """Stands in for the browser and keeps the files of each book."""
    books = {}

    def print_pdf(browser, page, target, profile):
        files = {path.name: path.read_bytes() for path in page.parent.iterdir()}
        books[files["book.html"].decode().split("<h1>")[1].split("<")[0]] = files
        target.write_bytes(b"%PDF-new")

    monkeypatch.setattr(book, "print_pdf", print_pdf)
    return books


def providers(tmp_path, **settings) -> dict[str, Provider]:
    (tmp_path / "own.svg").write_bytes(SVG)
    logo = tmp_path / "own.svg"
    demo = {"name": "Demo Care", "color": "#0a7d5a", "logo": logo} | settings
    return {
        "demo": Provider("demo", "https://demo.ouderportaal.nl", **demo),
        "other": Provider("other", "https://other.ouderportaal.nl", "Other Club", "#ffd400", logo),
    }


def test_cover_has_only_the_providers_of_that_child(tmp_path, archive, printed):
    made = make_books(archive, "browser", providers(tmp_path))
    assert [path.name for path in made] == ["Een 2026.pdf", "Twee 2026.pdf"]
    one, two = (cover(printed[child]["book.html"].decode()) for child in ("Een", "Twee"))
    assert "single-provider" in one and "logo-demo.svg" in one and "other" not in one
    assert "multiple-providers" in two and "logo-demo.svg" in two and "logo-other.svg" in two
    assert printed["Een"]["logo-demo.svg"] == SVG
    assert printed["Een"]["style.css"] == CLASSIC.encode()


def test_provider_that_is_not_configured(archive, printed):
    make_books(archive, "browser", {})
    assert "<span class='provider-name'>Other</span>" in printed["Twee"]["book.html"].decode()


def test_reports_of_two_providers_are_in_order_of_date(archive, printed):
    data = archive.load("demo")
    later = {"type": "note", "date": WHEN + 86_400_000, "children": [{"id": "Een", "firstName": "Een"}]}
    data["cards"] = {"later": later}
    write_json(archive.data_path("demo"), data)
    data = archive.load("other")
    data["cards"]["Een"] = {"type": "note", "date": WHEN, "children": [{"id": "Een", "firstName": "Een"}]}
    write_json(archive.data_path("other"), data)
    make_books(archive, "browser", {})
    text = printed["Een"]["book.html"].decode()
    assert re.findall(r"<h2>(.*?)</h2>|data-provider='(.*?)'", text) == [
        ("Woensdag 4 maart", ""),
        ("", "other"),
        ("Donderdag 5 maart", ""),
        ("", "demo"),
    ]


def test_data_file_without_a_provider_name_is_named(archive, printed):
    copy = archive.data_path("demo (copy)")
    copy.write_bytes(archive.data_path("demo").read_bytes())
    with pytest.raises(ConfigError, match=re.escape(str(copy))):
        make_books(archive, "browser", {})
    assert printed == {}


def test_own_style_sheet_replaces_classic(tmp_path, archive, printed):
    style = tmp_path / "own.css"
    style.write_bytes(b"</style><script></script>")
    make_books(archive, "browser", {}, style)
    assert printed["Een"]["style.css"] == style.read_bytes()
    text = printed["Een"]["book.html"].decode()
    assert "<link rel='stylesheet' href='style.css'>" in text
    assert "<style" not in text and "<script" not in text


@pytest.mark.parametrize(
    ("style", "settings", "setting"),
    [
        ("missing.css", {}, "book.style"),
        (".", {}, "book.style"),
        ("classic", {"color": "red"}, "providers.demo.color"),
        ("classic", {"logo": Path("missing.svg")}, "providers.demo.logo"),
    ],
)
def test_configuration_error_comes_before_any_book(tmp_path, archive, printed, style, settings, setting):
    with pytest.raises(ConfigError, match=re.escape(f"'{setting}'")):
        make_books(
            archive, "browser", providers(tmp_path, **settings), style if style == "classic" else tmp_path / style
        )
    assert printed == {}
    assert not (archive.root / "Jaaroverzicht").exists()


def test_failed_print_keeps_the_book(archive, monkeypatch):
    target = archive.root / "Jaaroverzicht" / "Een 2026.pdf"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"%PDF-old")

    def print_pdf(browser, page, target, profile):
        raise BookError("no")

    monkeypatch.setattr(book, "print_pdf", print_pdf)
    with pytest.raises(BookError):
        make_books(archive, "browser", {})
    assert target.read_bytes() == b"%PDF-old"


def test_print_that_takes_too_long_is_a_book_error(tmp_path, monkeypatch):
    def run(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(BookError, match="did not print book"):
        book.print_pdf("browser", tmp_path / "book.html", tmp_path / "book.pdf", tmp_path / "profile")


def test_failed_write_keeps_the_book(archive, printed, monkeypatch):
    target = archive.root / "Jaaroverzicht" / "Een 2026.pdf"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"%PDF-old")
    write_bytes = Path.write_bytes

    def full_disk(path, data):
        if path.parent != target.parent:
            return write_bytes(path, data)
        write_bytes(path, data[:2])
        raise OSError("No space left on device")

    monkeypatch.setattr(Path, "write_bytes", full_disk)
    with pytest.raises(OSError, match="No space"):
        make_books(archive, "browser", {})
    assert target.read_bytes() == b"%PDF-old"


def test_book_command_uses_the_configured_style(tmp_path, archive, printed, monkeypatch, capsys):
    (tmp_path / "own.css").write_bytes(b"body {}")
    config = f"archive = '{archive.root}'\nproviders = ['demo']\n[book]\nstyle = 'own.css'\n"
    (tmp_path / "config.toml").write_text(config, encoding="utf-8")
    monkeypatch.setattr(cli, "CONFIG_FOLDER", tmp_path)
    monkeypatch.setattr(cli, "find_browser", lambda configured: "browser")
    assert cli.main(["book"]) == 0
    assert printed["Een"]["style.css"] == b"body {}"
    (tmp_path / "own.css").unlink()
    assert cli.main(["book"]) == 1
    assert "'book.style'" in capsys.readouterr().err


def test_documented_example_style_sheet(tmp_path, archive, printed):
    docs = DOCS.read_text(encoding="utf-8")
    [example] = re.findall(r"^```css\n(.*?)^```", docs, re.M | re.S)
    (tmp_path / "own.css").write_text(example, encoding="utf-8")
    make_books(archive, "browser", providers(tmp_path), tmp_path / "own.css")
    text = printed["Een"]["book.html"].decode() + printed["Twee"]["book.html"].decode()
    text += page({"demo": CARE, "other": Branding("Other")})  # a cover with a name in place of a logo
    classes = {name for value in re.findall(r"class='(.*?)'", text) for name in value.split()}
    for name in classes:
        assert f"`.{name}`" in docs, name
    for name in ("data-provider", "--provider-color"):
        assert name in docs and name in example
    for name in (".report", ".cover", ".single-provider", ".multiple-providers", ".logo"):
        assert name in example
