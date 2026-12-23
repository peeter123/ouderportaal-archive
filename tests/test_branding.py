import io
import json
import urllib.error
from email.message import Message

import pytest
from PIL import Image
from test_archive import FakePortal, journal, photo

from ouderportaal_archive import portal
from ouderportaal_archive.archive import Archive
from ouderportaal_archive.branding import (
    MAX_LOGO,
    Branding,
    BrandingError,
    Found,
    branding_path,
    check_color,
    check_name,
    fetch_branding,
    load_branding,
    logo_suffix,
    save_branding,
)
from ouderportaal_archive.config import ConfigError, Provider

URL = "https://demo.ouderportaal.nl"
SVG = b'<?xml version="1.0"?>\n<!-- made up -->\n<svg xmlns="http://www.w3.org/2000/svg"><rect/></svg>'


def image(image_format, size=(4, 2), mode="RGB") -> bytes:
    stream = io.BytesIO()
    Image.new(mode, size).save(stream, image_format)
    return stream.getvalue()


PNG = image("PNG")
JPG = image("JPEG")
CSS = b":root { --primary-color: #0a7d5a; --header-logo-background-color: #123; }"


class Response(io.BytesIO):
    headers = Message()


class FakeWeb:
    """Stands in for the opener. A file that is missing gives 404, and an exception is raised as it is."""

    def __init__(self, files):
        self.files = files
        self.requests = []

    def open(self, request, timeout):
        self.requests.append(request)
        result = self.files.get(request.full_url.removeprefix(URL))
        if result is None:
            raise urllib.error.HTTPError(request.full_url, 404, "Not Found", Message(), None)
        if isinstance(result, Exception):
            raise result
        return Response(result)

    @property
    def paths(self):
        return [request.full_url.removeprefix(URL) for request in self.requests]


def theme_files(theme="demo-2", logo="logo.svg", data=SVG, css=CSS) -> dict:
    resources = [{"type": "login_logo", "filename": "white.svg"}, {"type": "logo", "filename": logo}]
    return {
        "/auth-api/theme": json.dumps({"theme": theme}).encode(),
        f"/themes/{theme}/manifest.json": json.dumps({"resources": resources}).encode(),
        f"/themes/{theme}/main.css": css,
        f"/themes/{theme}/{logo}": data,
    }


@pytest.fixture
def pauses(monkeypatch):
    slept = []
    monkeypatch.setattr(portal.time, "sleep", slept.append)
    return slept


@pytest.fixture
def web(monkeypatch, pauses):
    fake = FakeWeb(theme_files())
    monkeypatch.setattr("ouderportaal_archive.branding.new_opener", lambda: fake)
    return fake


@pytest.mark.parametrize("name", ["demo", "demo-2.1", "Logo_1.svg", "..."])
def test_plain_names_are_accepted(name):
    assert check_name(name) == name


@pytest.mark.parametrize(
    "name",
    [
        "",
        ".",
        "..",
        "a/b",
        "../a",
        "a\\b",
        "//evil.example",
        "https://evil.example/a.svg",
        "a@b",
        "a:443",
        "a?b=1",
        "a#b",
        "a%2e",
        "a b",
        "a\n",
        "é.svg",
        None,
        5,
    ],
)
def test_other_names_are_refused(name):
    assert check_name(name) is None


@pytest.mark.parametrize("color", ["#000", "#0a7D5a"])
def test_hexadecimal_colours_are_accepted(color):
    assert check_color(color) == color


@pytest.mark.parametrize(
    "color",
    ["", "000", "#00", "#0000", "#12345g", "#1234567", "red", "rgb(0,0,0)", "var(--a)", "#000;x", "#000\n", 0],
)
def test_other_colours_are_refused(color):
    assert check_color(color) is None


@pytest.mark.parametrize(
    ("data", "suffix"),
    [
        (SVG, "svg"),
        (b"\xef\xbb\xbf<svg/>", "svg"),
        (b'<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "a.dtd">\n<svg>', "svg"),
        (PNG, "png"),
        (JPG, "jpg"),
        (PNG + bytes(MAX_LOGO - len(PNG)), "png"),
        (PNG + bytes(MAX_LOGO), None),
        (b"<svg>" + bytes(MAX_LOGO), None),
        (b"GIF89a", None),
        (b"<html><svg/></html>", None),
        (b"<!-- <svg> -->", None),
        (b"<!-- a -->" * 50 + b"<html>", None),
        (b"", None),
        (b'<!DOCTYPE svg SYSTEM "x><svg " [<!ENTITY a "b">]><svg/>', None),
        (b'<svg><!entity a "b"></svg>', None),
        (PNG[:8] + b"made up", None),
        (JPG[:3] + b"made up", None),
        (PNG[:-20], None),
        (JPG[:-20], None),
        (image("PNG", (5000, 4000), "1"), "png"),
        (image("PNG", (5001, 4000), "1"), None),
        (image("PNG", (20000, 10000), "1"), None),
    ],
)
def test_logo_type_comes_from_the_content(data, suffix):
    assert logo_suffix(data) == suffix


def test_fetch_reads_four_files_without_token_or_cookie(web, pauses):
    assert fetch_branding(URL) == Found("#0a7d5a", SVG, "#123")
    assert web.paths == [
        "/auth-api/theme",
        "/themes/demo-2/manifest.json",
        "/themes/demo-2/main.css",
        "/themes/demo-2/logo.svg",
    ]
    assert all(request.get_method() == "GET" and not request.header_items() for request in web.requests)
    assert pauses == [portal.PAUSE] * 4


def test_fetch_uses_an_opener_without_redirects_and_cookies():
    handlers = portal.new_opener().handlers
    assert any(isinstance(handler, portal._NoRedirect) for handler in handlers)
    assert not any("Cookie" in type(handler).__name__ for handler in handlers)


@pytest.mark.parametrize(
    "css",
    [
        b":root { --primary-color: var(--a); --header-logo-background-color: var(--b); }",
        b"/* --primary-color: #000; */ .a { --old--primary-color: #000 }",
    ],
)
def test_unexpected_colour_is_ignored_and_the_logo_is_used(web, css):
    web.files = theme_files(css=css)
    assert fetch_branding(URL) == Found(None, SVG, None)


@pytest.mark.parametrize(
    "missing", ["/themes/demo-2/manifest.json", "/themes/demo-2/logo.svg", "/themes/demo-2/main.css"]
)
def test_a_missing_file_leaves_the_other_parts(web, missing):
    del web.files[missing]
    expected = Found(None, SVG, None) if missing.endswith("css") else Found("#0a7d5a")
    assert fetch_branding(URL) == expected


@pytest.mark.parametrize(
    "css",
    [
        b":root { --primary-color: #111; } .dark { --primary-color: #222; }",
        b":root { --primary-color: #111; } /* unclosed --primary-color: #222;",
    ],
)
def test_the_first_colour_counts(web, css):
    web.files = theme_files(css=css)
    assert fetch_branding(URL).color == "#111"


def test_a_colour_in_an_unclosed_comment_is_ignored(web):
    web.files = theme_files(css=b"/* --primary-color: #111; " + b"/* " * 100_000)
    assert fetch_branding(URL) == Found(None, SVG)


@pytest.mark.parametrize("theme", ["../evil", "//evil.example", "https://evil.example", "a%2fb"])
def test_unexpected_theme_name_is_not_requested(web, theme):
    web.files = {"/auth-api/theme": json.dumps({"theme": theme}).encode()}
    with pytest.raises(BrandingError):
        fetch_branding(URL)
    assert web.paths == ["/auth-api/theme"]


@pytest.mark.parametrize("name", ["../logo.svg", "//evil.example/logo.svg", "https://evil.example/logo.svg", ".."])
def test_unexpected_logo_name_is_not_requested(web, name):
    web.files = theme_files(logo=name)
    assert fetch_branding(URL) == Found("#0a7d5a")
    assert len(web.paths) == 3


@pytest.mark.parametrize("data", [b"<html></html>", PNG + bytes(MAX_LOGO)])
def test_unusable_logo_is_left_out(web, data):
    web.files = theme_files(data=data)
    assert fetch_branding(URL) == Found("#0a7d5a")


@pytest.mark.parametrize(
    "files",
    [
        {},
        {"/auth-api/theme": b"<html></html>"},
        {"/auth-api/theme": b"[]"},
        theme_files() | {"/auth-api/theme": b'{"payload": {"theme": "demo-2"}}'},
        {"/auth-api/theme": b'{"theme": "demo"}'},
        {"/auth-api/theme": urllib.error.URLError("no route")},
        theme_files() | {"/themes/demo-2/logo.svg": TimeoutError("timed out")},
        theme_files() | {"/themes/demo-2/main.css": urllib.error.HTTPError(URL, 503, "Unavailable", Message(), None)},
    ],
)
def test_nothing_usable_or_network_trouble_is_an_error(web, files):
    web.files = files
    with pytest.raises(BrandingError):
        fetch_branding(URL)


def test_stored_branding_reads_back(tmp_path):
    save_branding(tmp_path, "demo", Found("#000", PNG, "#fff"))
    logo = tmp_path / "_data" / "branding" / "demo.png"
    assert logo.read_bytes() == PNG
    assert load_branding(tmp_path, Provider("demo", URL, "Demo")) == Branding("Demo", "#000", logo, "#fff")


def test_colour_without_logo_is_stored(tmp_path):
    save_branding(tmp_path, "demo", Found("#000"))
    assert json.loads(branding_path(tmp_path, "demo").read_text(encoding="utf-8")) == {"color": "#000"}
    assert load_branding(tmp_path, Provider("demo", URL, "Demo")) == Branding("Demo", "#000")


@pytest.mark.parametrize(
    "stored", [None, "not json", "[]", '"#000"', '{"color": "red", "logo": "../../x.svg", "logo_background": "#000"}']
)
def test_missing_or_unusable_stored_branding_is_left_out(tmp_path, stored):
    if stored:
        branding_path(tmp_path, "demo").parent.mkdir(parents=True)
        branding_path(tmp_path, "demo").write_text(stored, encoding="utf-8")
    assert load_branding(tmp_path, Provider("demo", URL, "Demo")) == Branding("Demo")


def test_settings_win_and_an_own_logo_has_no_fetched_background(tmp_path):
    save_branding(tmp_path, "demo", Found("#000", PNG, "#fff"))
    own = tmp_path / "own.svg"
    own.write_bytes(SVG)
    provider = Provider("demo", URL, "Own Name", "#abc", own)
    assert load_branding(tmp_path, provider) == Branding("Own Name", "#abc", own)


@pytest.mark.parametrize("content", [None, b"GIF89a", PNG + bytes(MAX_LOGO), PNG[:-20]])
def test_unusable_own_logo_is_an_error(tmp_path, content):
    own = tmp_path / "own.png"
    if content:
        own.write_bytes(content)
    with pytest.raises(ConfigError, match=r"'providers\.demo\.logo'"):
        load_branding(tmp_path, Provider("demo", URL, "Demo", logo=own))


@pytest.mark.parametrize("color", ["green", ""])
def test_unusable_own_colour_is_an_error(tmp_path, color):
    with pytest.raises(ConfigError, match=r"'providers\.demo\.color'"):
        load_branding(tmp_path, Provider("demo", URL, "Demo", color))


def test_branding_folder_is_no_provider_and_passes_verify(tmp_path):
    archive = Archive(tmp_path, lambda message: None)
    archive.fetch(FakePortal([journal("j1", [photo("p1")])], []))
    save_branding(tmp_path, "demo", Found("#000", PNG))
    save_branding(tmp_path, "other", Found("#000"))
    assert archive.providers() == ["demo"]
    assert archive.verify() == []
