import tomllib
import urllib.error
from pathlib import Path

import pytest
from test_branding import SVG, URL, FakeWeb, theme_files

from ouderportaal_archive import cli, portal
from ouderportaal_archive.config import ConfigError, Provider, config_text, load_config, portal_provider


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A configuration folder that does not exist yet, and a home folder for ~."""
    monkeypatch.setattr(cli, "CONFIG_FOLDER", tmp_path / "config")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    return tmp_path / "config"


@pytest.fixture
def web(monkeypatch):
    fake = FakeWeb(theme_files())
    monkeypatch.setattr("ouderportaal_archive.branding.new_opener", lambda: fake)
    monkeypatch.setattr(portal.time, "sleep", lambda seconds: None)
    return fake


def answers(monkeypatch, *lines):
    """Type the lines. An exception in place of a line is raised. No further question is expected."""
    remaining = list(lines)

    def fake_input(question):
        line = remaining.pop(0)
        if isinstance(line, type):
            raise line
        return line

    monkeypatch.setattr("builtins.input", fake_input)
    return remaining


def written(folder) -> str:
    return (folder / "config.toml").read_bytes().decode("utf-8")


def test_new_configuration(tmp_path, folder, web, monkeypatch, capsys):
    archive = tmp_path / "my archive"
    answers(monkeypatch, str(archive), URL, "")
    assert cli.main(["init"]) == 0
    config = load_config(folder)
    assert (config.archive, config.providers) == (archive, {"demo": Provider("demo", URL, "Demo")})
    assert 'providers = ["demo"]\n' in written(folder)
    assert "\r" not in written(folder)
    assert (archive / "_data" / "branding" / "demo.svg").read_bytes() == SVG
    output = capsys.readouterr().out
    assert output.index("demo: reading the logo and colour from") < output.index("demo: saved the logo and colour")
    assert "ouderportaal-archive login demo" in output and "ouderportaal-archive fetch" in output


def test_provider_name_without_an_address(tmp_path, folder, web, monkeypatch):
    answers(monkeypatch, str(tmp_path / "a"), "demo", "")
    assert cli.main(["init"]) == 0
    assert load_config(folder).providers["demo"].url == URL


@pytest.mark.parametrize(
    "address",
    [
        "demo.ouderportaal.nl",
        "DEMO.Ouderportaal.nl/",
        "https://demo.ouderportaal.nl/auth/login",
        "https://demo.ouderportaal.nl?a=@b",
        "demo.ouderportaal.nl#/login",
    ],
)
def test_pasted_address_keeps_only_the_host(address):
    assert portal_provider(address) == Provider("demo", URL, "Demo")


@pytest.mark.parametrize(
    "address",
    [
        "http://demo.ouderportaal.nl",
        "https://demo.example/demo.ouderportaal.nl",
        "demo.ouderportaal.nl.example",
        "https://user@demo.ouderportaal.nl",
        "demo.ouderportaal.nl:443",
        "https://demo.ouderportaal.nl\\@demo.example",
        "ouderportaal.nl",
    ],
)
def test_other_pasted_addresses_are_refused(address):
    with pytest.raises(ConfigError):
        portal_provider(address)


@pytest.mark.parametrize("name", ["a\0b", "a\ud800"])
def test_unusable_folder_name_is_asked_again(tmp_path, folder, web, monkeypatch, capsys, name):
    remaining = answers(monkeypatch, str(tmp_path / name), str(tmp_path / "a"), "demo", "")
    assert cli.main(["init"]) == 0
    assert remaining == []
    assert load_config(folder).archive == tmp_path / "a"
    assert "cannot be used" in capsys.readouterr().out


def test_folder_that_cannot_be_made_writes_no_configuration(tmp_path, folder, web, monkeypatch, capsys):
    def fail(path, *args, **kwargs):
        raise PermissionError(f"Access denied: {path.name}")

    monkeypatch.setattr(Path, "mkdir", fail)
    answers(monkeypatch, str(tmp_path / "a"), "demo", "")
    assert cli.main(["init"]) == 1
    assert "Access denied" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []
    assert web.requests == []


@pytest.mark.parametrize(
    ("files", "line"),
    [
        (theme_files(css=b""), "demo: saved the logo, no usable colour found"),
        (theme_files(data=b"<html>"), "demo: saved the colour, no usable logo found"),
        ({"/auth-api/theme": b"{}"}, "demo: no branding saved: the portal names no usable theme"),
    ],
)
def test_missing_parts_are_reported(tmp_path, folder, web, monkeypatch, capsys, files, line):
    web.files = files
    answers(monkeypatch, str(tmp_path / "a"), "demo", "")
    assert cli.main(["init"]) == 0
    assert line in capsys.readouterr().out


def test_invalid_answers_are_asked_again(tmp_path, folder, web, monkeypatch, capsys):
    (tmp_path / "file").write_bytes(b"")
    remaining = answers(
        monkeypatch,
        "",
        str(tmp_path / "file" / "inside"),
        "~/kept",
        "",
        "http://demo.ouderportaal.nl",
        "https://demo.ouderportaal.nl:443",
        "Demo",
        URL,
        "https://demo.sub.ouderportaal.nl",
        "",
    )
    assert cli.main(["init"]) == 0
    assert remaining == []
    assert load_config(folder).archive == tmp_path / "home" / "kept"
    assert list(load_config(folder).providers) == ["demo"]
    output = capsys.readouterr().out
    for reason in (
        "Enter a folder",
        "inside a file",
        "at least one portal",
        "without user name or port",
        "demo is in the list already",
    ):
        assert reason in output


@pytest.mark.parametrize("quote", ['"', "'"])
def test_quoted_and_relative_paths(tmp_path, folder, web, monkeypatch, quote):
    monkeypatch.chdir(tmp_path)
    answers(monkeypatch, f"{quote}some folder{quote}", "demo", "")
    assert cli.main(["init"]) == 0
    assert load_config(folder).archive == tmp_path / "some folder"
    assert (tmp_path / "some folder").is_dir()


@pytest.mark.parametrize(
    "path",
    ["C:\\Users\\new\\My Archive", "\\\\server\\share", 'a "b" \x7f \t é'],
)
def test_path_reads_back_the_same(path):
    text = config_text(path, [Provider("demo", URL, "Demo")])
    assert tomllib.loads(text)["archive"] == path


def test_other_address_is_written_as_a_table(tmp_path, folder, web, monkeypatch):
    answers(monkeypatch, str(tmp_path / "a"), "https://demo.sub.ouderportaal.nl", "other", "")
    assert cli.main(["init"]) == 0
    assert "[providers.demo]\n" in written(folder)
    providers = load_config(folder).providers
    assert providers["demo"].url == "https://demo.sub.ouderportaal.nl"
    assert providers["other"].url == "https://other.ouderportaal.nl"


@pytest.mark.parametrize("stop", [KeyboardInterrupt, EOFError])
@pytest.mark.parametrize("before", [0, 1, 2])
def test_stopping_during_the_questions_writes_nothing(tmp_path, folder, web, monkeypatch, stop, before):
    answers(monkeypatch, *[str(tmp_path / "a"), "demo"][:before], stop)
    assert cli.main(["init"]) == 130
    assert list(tmp_path.iterdir()) == []
    assert web.requests == []


def test_existing_configuration_stays_and_only_missing_branding_is_fetched(tmp_path, folder, web, monkeypatch, capsys):
    folder.mkdir()
    archive = (tmp_path / "a").as_posix()
    text = f"# mine\r\narchive = '{archive}'\r\nproviders = ['demo']\r\n".encode()
    (folder / "config.toml").write_bytes(text)
    answers(monkeypatch)
    assert cli.main(["init"]) == 0
    assert (tmp_path / "a" / "_data" / "branding" / "demo.json").exists()
    web.requests.clear()
    capsys.readouterr()
    assert cli.main(["init"]) == 0
    assert web.requests == []
    assert "ouderportaal-archive login demo" in capsys.readouterr().out
    assert (folder / "config.toml").read_bytes() == text


def test_portal_that_does_not_answer(tmp_path, folder, web, monkeypatch, capsys):
    web.files = {"/auth-api/theme": urllib.error.URLError("no route")}
    answers(monkeypatch, str(tmp_path / "a"), "demo", "other", "")
    assert cli.main(["init"]) == 0
    output = capsys.readouterr().out
    assert "demo: no branding saved: <urlopen error no route>" in output
    assert "other: no branding saved" in output
    assert not (tmp_path / "a" / "_data").exists()
