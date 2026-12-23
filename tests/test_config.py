import json
import re
import urllib.parse
from pathlib import Path

import pytest
from test_archive import WINTER, journal, photo
from test_media import jpeg

from ouderportaal_archive import cli
from ouderportaal_archive.config import ConfigError, Provider, check_url, load_config, load_provider
from ouderportaal_archive.portal import COOKIE, Portal, TokenStore

README = Path(__file__).parents[1] / "README.md"
BAD_URLS = [
    "http://demo.ouderportaal.nl",
    "https://demo.example",
    "https://demo.ouderportaal.nl.example",
    "https://ouderportaal.nl.example",
    "https://evilouderportaal.nl",
    "https://ouderportaal.nl",
    "https://user@demo.ouderportaal.nl",
    "https://user:secret@demo.ouderportaal.nl",
    "https://demo.example@demo.ouderportaal.nl",
    "https://demo.example\\@demo.ouderportaal.nl",
    "https://demo.ouderportaal.nl:443",
    "https://demo.ouderportaal.nl/path",
    "https://demo.ouderportaal.nl//",
    "https://demo.ouderportaal.nl?a=1",
    "https://demo.ouderportaal.nl#a",
    "https://demo.ouderportaal.nl\n",
    "demo.ouderportaal.nl",
    "",
    5,
]


def configure(folder: Path, text: str | bytes) -> Path:
    (folder / "config.toml").write_bytes(text.encode() if isinstance(text, str) else text)
    return folder


def table(url="https://demo.ouderportaal.nl", name="Demo") -> str:
    # A JSON string or number reads as the same TOML value.
    return f'archive = "a"\n[providers.demo]\nurl = {json.dumps(url)}\nname = {json.dumps(name)}\n'


@pytest.fixture
def cards():
    return [journal("j1", [photo("p1")], WINTER)]


@pytest.fixture
def web(tmp_path, monkeypatch, cards):
    """Runs the commands with tmp_path as configuration folder and records the requests instead of sending them."""
    requests = []

    def send(portal, request):
        requests.append(request.full_url)
        path = urllib.parse.urlparse(request.full_url).path
        if path == "/auth-api/token":
            return b'{"authToken": "access"}', [f"{COOKIE}=d.e.f"]
        if path.endswith("/timeline/cards/v2/0"):
            return json.dumps(cards).encode(), []
        if path.endswith("/albums/"):
            return b'{"photos": []}', []
        if path.startswith("/restservices-parent"):
            return b"[]", []
        return jpeg(), []

    monkeypatch.setattr(cli, "CONFIG_FOLDER", tmp_path)
    monkeypatch.setattr(Portal, "_send", send)
    return requests


def test_list_of_names(tmp_path):
    config = load_config(configure(tmp_path, 'archive = "a"\nproviders = ["demo"]\n'))
    assert config.providers == {"demo": Provider("demo", "https://demo.ouderportaal.nl", "Demo")}
    assert (config.archive, config.browser, config.style) == (Path("a"), None, "classic")


def test_provider_list_and_table_together_are_an_error(tmp_path):
    text = 'archive = "a"\nproviders = ["demo"]\n[providers.demo]\nname = "Demo"\n'
    with pytest.raises(ConfigError, match=r"Cannot read .*config\.toml.*providers"):
        load_config(configure(tmp_path, text))


def test_provider_tables(tmp_path):
    text = """
    archive = "a"
    browser = "browser"
    [providers.demo]
    url = "https://Other.Ouderportaal.nl/"
    name = "Demo Care"
    color = "#000000"
    logo = "logos/demo.svg"
    [providers.plain]
    [book]
    style = "own.css"
    """
    config = load_config(configure(tmp_path, text))
    assert list(config.providers.values()) == [
        Provider("demo", "https://other.ouderportaal.nl", "Demo Care", "#000000", tmp_path / "logos" / "demo.svg"),
        Provider("plain", "https://plain.ouderportaal.nl", "Plain"),
    ]
    assert (config.browser, config.style) == ("browser", tmp_path / "own.css")


def test_unknown_book_setting_is_an_error(tmp_path):
    text = 'archive = "a"\nproviders = ["demo"]\n[book]\nstyel = "own.css"\n'
    with pytest.raises(ConfigError, match=r"'book\.styel'"):
        load_config(configure(tmp_path, text))


def test_absolute_paths_stay(tmp_path):
    logo, style = (tmp_path / "logo.svg").as_posix(), (tmp_path / "own.css").as_posix()
    text = f'archive = "a"\n[providers.demo]\nlogo = "{logo}"\n[book]\nstyle = "{style}"\n'
    config = load_config(configure(tmp_path / "..", text))
    assert (config.providers["demo"].logo, config.style) == (Path(logo), Path(style))


@pytest.mark.parametrize("text", ['providers = ["demo"]\n', 'archive = "a"\n', 'archive = "a"\nproviders = []\n'])
def test_missing_setting_names_the_setting_and_the_file(tmp_path, text):
    with pytest.raises(ConfigError, match=r"'archive'.*config\.toml"):
        load_config(configure(tmp_path, text))


@pytest.mark.parametrize(
    "text",
    [
        'archive = 1\nproviders = ["demo"]\n',
        'archive = "a"\nproviders = "demo"\n',
        'archive = "a"\n[providers]\ndemo = "x"\n',
        'archive = "a"\n[providers.demo]\nname = 1\n',
        "archive =\n",
        'archive = "café"\nproviders = ["demo"]\n'.encode("cp1252"),
    ],
)
def test_unusable_settings_are_errors(tmp_path, text):
    with pytest.raises(ConfigError):
        load_config(configure(tmp_path, text))


@pytest.mark.parametrize(
    ("setting", "line"),
    [("ulr", 'ulr = "https://other.ouderportaal.nl"'), ("browser", 'browser = "browser"')],
)
def test_unknown_provider_setting_sends_no_request(tmp_path, web, setting, line):
    configure(tmp_path, f'archive = "a"\n[providers.demo]\n{line}\n')
    with pytest.raises(ConfigError, match=rf"'providers\.demo\.{setting}'"):
        load_config(tmp_path)
    TokenStore(tmp_path).save("demo", "a.b.c")
    assert cli.main(["fetch"]) == 1
    assert cli.main(["login", "demo"]) == 1
    assert web == []


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ('archive = "a"\n[providers.Demo]\n', "Demo"),
        ('archive = "a"\nproviders = ["demo", "evil.example/x"]\n', "evil.example/x"),
    ],
)
def test_invalid_key_in_the_file_sends_no_request(tmp_path, web, capsys, text, key):
    configure(tmp_path, text)
    TokenStore(tmp_path).save("demo", "a.b.c")
    assert cli.main(["fetch"]) == 1
    assert cli.main(["login", "demo"]) == 1
    assert repr(key) in capsys.readouterr().err
    assert web == []


@pytest.mark.parametrize("command", [["login", "Demo"], ["fetch", "demo", "evil.example/x"]])
def test_invalid_key_on_the_command_line_sends_no_request(tmp_path, web, capsys, command):
    configure(tmp_path, f'archive = "{(tmp_path / "archive").as_posix()}"\nproviders = ["demo"]\n')
    TokenStore(tmp_path).save("demo", "a.b.c")
    assert cli.main(command) == 1
    assert repr(command[-1]) in capsys.readouterr().err
    assert web == []


@pytest.mark.parametrize(
    "text",
    ['archive = "a"\n[providers.manifest]\n', 'archive = "a"\nproviders = ["demo", "manifest"]\n'],
)
def test_manifest_is_no_provider_name(tmp_path, web, capsys, text):
    configure(tmp_path, text)
    assert cli.main(["fetch"]) == 1
    assert cli.main(["login", "manifest"]) == 1
    assert "'manifest': the archive has its own file with that name" in capsys.readouterr().err
    assert web == []


def test_check_url_accepts_portals():
    assert check_url("https://demo.ouderportaal.nl", "url") == "https://demo.ouderportaal.nl"
    assert check_url("https://demo.ouderportaal.nl/", "url") == "https://demo.ouderportaal.nl"


@pytest.mark.parametrize("url", BAD_URLS)
def test_check_url_refuses_other_addresses(url):
    with pytest.raises(ConfigError, match=r"'providers\.demo\.url'"):
        check_url(url, "providers.demo.url")


@pytest.mark.parametrize("url", BAD_URLS)
def test_bad_address_sends_no_request_and_keeps_the_token(tmp_path, web, url):
    configure(tmp_path, table(url))
    TokenStore(tmp_path).save("demo", "a.b.c")
    (tmp_path / "value").write_text("g.h.i", encoding="utf-8")
    assert cli.main(["fetch"]) == 1
    assert cli.main(["login", "demo", "--from-file", str(tmp_path / "value")]) == 1
    assert web == []
    assert TokenStore(tmp_path).load("demo") == "a.b.c"


@pytest.mark.parametrize(
    ("text", "host"),
    [
        (None, "demo"),
        ('providers = ["demo"]\n', "demo"),
        (table("https://other.ouderportaal.nl"), "other"),
        ('[providers.demo]\nurl = "https://other.ouderportaal.nl"\n', "other"),
    ],
)
def test_login_uses_the_configured_address_when_there_is_one(tmp_path, web, text, host):
    if text:
        configure(tmp_path, text)
    (tmp_path / "value").write_text("a.b.c", encoding="utf-8")
    assert cli.main(["login", "demo", "--from-file", str(tmp_path / "value")]) == 0
    assert web == [f"https://{host}.ouderportaal.nl/auth-api/token"]


def test_fetch_accepts_a_provider_that_is_not_configured(tmp_path, web):
    configure(tmp_path, f'archive = "{(tmp_path / "archive").as_posix()}"\nproviders = ["demo"]\n')
    TokenStore(tmp_path).save("extra", "a.b.c")
    assert cli.main(["fetch", "extra"]) == 0
    assert web[0] == "https://extra.ouderportaal.nl/auth-api/token"
    assert load_provider(tmp_path, "extra").name == "Extra"


def test_changed_name_and_address_keep_files_and_download_nothing_again(tmp_path, web, cards):
    archive = tmp_path / "archive"

    def fetch(url, name):
        configure(tmp_path, table(url, name).replace('"a"', json.dumps(str(archive)), 1))
        web.clear()
        assert cli.main(["fetch"]) == 0
        files = sorted(p.relative_to(archive).as_posix() for p in archive.rglob("*") if p.is_file())
        manifest = json.loads((archive / "_data" / "manifest.json").read_text(encoding="utf-8"))
        return files, manifest

    TokenStore(tmp_path).save("demo", "a.b.c")
    first = fetch("https://demo.ouderportaal.nl", "Demo")
    assert any("resource.kidskonnect.cloud" in url for url in web)
    assert list(first[1]) == ["demo:p1"]
    cards[0]["journal"]["photos"].append(photo("p2"))
    files, manifest = fetch("https://other.ouderportaal.nl", "Other Name")
    media = [url for url in web if not url.startswith("https://other.ouderportaal.nl/")]
    assert media == ["https://resource.kidskonnect.cloud/p2?Signature=secret"]
    assert set(files) - set(first[0]) == {"2026/2026-03/2026-03-04_demo_02.jpg"}
    assert set(first[0]) <= set(files)
    assert list(manifest) == ["demo:p1", "demo:p2"]
    assert manifest["demo:p1"] == first[1]["demo:p1"]
    assert manifest["demo:p2"]["file"] == "2026/2026-03/2026-03-04_demo_02.jpg"


def test_readme_examples_load(tmp_path):
    examples = re.findall(r"^( *)```toml\n(.*?)^ *```", README.read_text(encoding="utf-8"), re.M | re.S)
    loaded = []
    for indent, text in examples:
        loaded.append(load_config(configure(tmp_path, re.sub(f"(?m)^{indent}", "", text))))
    providers = [provider for config in loaded for provider in config.providers.values()]
    assert any(p.url != f"https://{p.key}.ouderportaal.nl" for p in providers)
    assert any(p.name == "My Provider" and p.color and p.logo for p in providers)
