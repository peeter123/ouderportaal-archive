import base64
import http.client
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import Message

import pytest

from ouderportaal_archive import archive, cli
from ouderportaal_archive import portal as portal_module
from ouderportaal_archive.portal import (
    COOKIE,
    LoginRequired,
    Portal,
    PortalError,
    TokenStore,
    clean_token,
    send,
    token_expiry,
)

URL = "https://demo.ouderportaal.nl"


def http_error(code):
    return urllib.error.HTTPError("https://demo.ouderportaal.nl", code, "", {}, None)


class FakeWeb:
    """Answers requests from a function and records them."""

    def __init__(self, portal, answer):
        self.requests = []
        self.answer = answer
        portal._send = self.send

    def send(self, request):
        self.requests.append(request)
        result = self.answer(request)
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture
def portal(tmp_path):
    store = TokenStore(tmp_path)
    store.save("demo", "a.b.c")
    return Portal("demo", URL, store, pause=0)


def refreshed(value="d.e.f"):
    return json.dumps({"authToken": "access"}).encode(), [f"{COOKIE}={value}; Path=/; Secure; HttpOnly"]


def test_clean_token_accepts_value_and_pair():
    assert clean_token(" aa.bb.cc \n") == "aa.bb.cc"
    assert clean_token(f"{COOKIE}=aa.bb.cc; Path=/") == "aa.bb.cc"
    with pytest.raises(PortalError):
        clean_token("not a token")


def test_token_expiry():
    body = base64.urlsafe_b64encode(json.dumps({"exp": 1000}).encode()).decode().rstrip("=")
    assert token_expiry(f"x.{body}.y") == 1000
    assert token_expiry("nonsense") is None


def test_refresh_saves_the_rotated_token(portal):
    web = FakeWeb(portal, lambda request: refreshed())
    portal.refresh()
    assert portal.store.load("demo") == "d.e.f"
    assert web.requests[0].get_header("Cookie") == f"{COOKIE}=a.b.c"
    assert web.requests[0].get_method() == "PUT"


@pytest.mark.parametrize("code", [400, 401, 403])
def test_ended_session_asks_for_login(portal, code):
    FakeWeb(portal, lambda request: http_error(code))
    with pytest.raises(LoginRequired, match="Run: ouderportaal-archive login demo"):
        portal.refresh()


def test_missing_session_asks_for_login(tmp_path):
    with pytest.raises(LoginRequired):
        Portal("demo", URL, TokenStore(tmp_path / "none"), pause=0).refresh()


def test_timeline_uses_card_offsets_until_empty(portal):
    cards = [{"n": n} for n in range(8)]

    def answer(request):
        if request.full_url.endswith("/auth-api/token"):
            return refreshed()
        offset = int(request.full_url.rsplit("/", 1)[1])
        return json.dumps(cards[offset : offset + 6]).encode(), []

    web = FakeWeb(portal, answer)
    assert list(portal.timeline()) == cards
    assert [r.full_url.rsplit("/", 1)[1] for r in web.requests[1:]] == ["0", "6", "8"]


def test_expired_access_token_is_renewed_once(portal):
    portal._access = "old"

    def answer(request):
        if request.full_url.endswith("/auth-api/token"):
            return refreshed()
        return http_error(401) if request.get_header("Authorization") == "Bearer old" else (b"[]", [])

    FakeWeb(portal, answer)
    assert list(portal.timeline()) == []


def test_media_sends_no_token_and_refuses_other_hosts(portal):
    web = FakeWeb(portal, lambda request: (b"data", []))
    portal._access = "secret"
    assert portal.media("https://resource.kidskonnect.cloud/a.jpg?Signature=x") == b"data"
    assert not web.requests[0].header_items()
    for url in (
        "https://example.com/a.jpg",
        "http://resource.kidskonnect.cloud/a.jpg",
        "https://evilkidskonnect.cloud/",
    ):
        with pytest.raises(PortalError):
            portal.media(url)


def test_cut_off_answer_is_retried_and_then_an_error():
    class CutOff(io.BytesIO):
        headers = Message()
        length = 5  # bytes that the server announced and did not send

    class Opener:
        opened = 0

        def open(self, request, timeout):
            self.opened += 1
            return CutOff(b"half")

    opener = Opener()
    with pytest.raises(ConnectionError, match="cut off"):
        send(opener, urllib.request.Request(URL), 0, limit=100)
    assert opener.opened == 3


def test_provider_name_cannot_change_the_host(tmp_path):
    with pytest.raises(PortalError):
        Portal("evil.example/", URL, TokenStore(tmp_path))


def fetch_two(tmp_path, monkeypatch, failing, failure):
    """Runs fetch for two providers. The requests to the failing one get the failure instead of an answer."""
    asked = []

    def answer(opener, request, pause):
        provider = urllib.parse.urlparse(request.full_url).hostname.split(".")[0]
        asked.append(provider)
        if provider == failing and failure is not None:
            if isinstance(failure, Exception):
                raise failure
            return failure, []
        if request.full_url.endswith("/auth-api/token"):
            return refreshed()
        return (b'{"photos": []}' if "/albums/" in request.full_url else b"[]"), []

    monkeypatch.setattr(portal_module, "send", answer)
    monkeypatch.setattr(cli, "CONFIG_FOLDER", tmp_path)
    folder = json.dumps(str(tmp_path / "archive"))
    (tmp_path / "config.toml").write_text(f'archive = {folder}\nproviders = ["first", "last"]\n', encoding="utf-8")
    for provider in ("first", "last"):
        TokenStore(tmp_path).save(provider, "a.b.c")
    return asked


@pytest.mark.parametrize(("failing", "other"), [("first", "last"), ("last", "first")])
@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (http_error(400), "The session for {} has ended. Run: ouderportaal-archive login {}"),
        (http_error(503), "{}: Token refresh failed: HTTP 503"),
        (urllib.error.URLError("no address"), "{}: Network error: <urlopen error no address>"),
        (http.client.IncompleteRead(b""), "{}: Network error: IncompleteRead"),
        (b"<html>", "{}: The answer is not JSON"),
        (b"[]", "{}: The answer has an unexpected shape: token"),
        (b'{"payload": "x"}', "{}: The answer has an unexpected shape: token"),
    ],
)
def test_fetch_goes_on_after_a_provider_that_fails(tmp_path, monkeypatch, capsys, failing, other, failure, message):
    asked = fetch_two(tmp_path, monkeypatch, failing, failure)
    old = tmp_path / "archive" / "_data" / f"{failing}.json"
    old.parent.mkdir(parents=True)
    old.write_text('{"album": {}, "cards": {}}', encoding="utf-8")
    assert cli.main(["fetch"]) == 1
    output = capsys.readouterr()
    assert output.err == f"Error: {message.format(failing, failing)}\n"
    assert f"{other}: 0 downloaded" in output.out
    assert other in asked
    assert old.read_text(encoding="utf-8") == '{"album": {}, "cards": {}}'


CARD = '[{"type": "journal", "children": [], %s}]'


@pytest.mark.parametrize(
    ("call", "answer", "what"),
    [
        ("timeline", "{}", "timeline"),
        ("timeline", "null", "timeline"),
        ("timeline", "[1]", "timeline"),
        ("timeline", '[{"children": null}]', "children"),
        ("timeline", '[{"children": ["x"]}]', "children"),
        ("timeline", CARD % '"journal": null', "journal"),
        ("timeline", CARD % '"journal": {"photos": {}}', "photos"),
        ("timeline", CARD % '"journal": {}, "photos": "x"', "photos"),
        ("timeline", CARD % '"journal": {}, "photos": [1]', "photos"),
        ("albums", "[]", "album"),
        ("albums", '{"photos": {}}', "photos"),
        ("albums", '{"photos": ["x"]}', "photos"),
        ("albums", '{"photos": [{"childTags": ["x"]}]}', "childTags"),
    ],
)
def test_fetch_goes_on_after_an_answer_of_the_wrong_shape(tmp_path, monkeypatch, capsys, call, answer, what):
    fetch_two(tmp_path, monkeypatch, None, None)
    usual = portal_module.send

    def send(opener, request, pause):
        if request.full_url.startswith("https://first.") and f"/{call}/" in request.full_url:
            return answer.encode(), []
        return usual(opener, request, pause)

    monkeypatch.setattr(portal_module, "send", send)
    assert cli.main(["fetch"]) == 1
    output = capsys.readouterr()
    assert output.err == f"Error: first: The answer has an unexpected shape: {what}\n"
    assert "last: 0 downloaded" in output.out
    assert not (tmp_path / "archive" / "_data" / "first.json").exists()


def test_album_failure_keeps_the_data_of_an_earlier_fetch(tmp_path, monkeypatch):
    fetch_two(tmp_path, monkeypatch, None, None)
    failing = False

    def send(opener, request, pause):
        url = request.full_url
        if url.endswith("/auth-api/token"):
            return refreshed()
        if "media" in url or "kidskonnect" in url:
            return b"\x00\x00\x00\x1cftypM4V ", []
        if "/albums/" in url:
            if failing:
                raise urllib.error.URLError("gone")
            return b'{"photos": []}', []
        if not url.endswith("/0"):
            return b"[]", []
        photo = {"id": "new" if failing else "p1", "date": 0}
        photo["fullSizeUrl"] = "https://resource.kidskonnect.cloud/p"
        card = {"type": "photo", "date": 0, "children": [{"id": "k", "firstName": "Kind"}], "photos": [photo]}
        return json.dumps([card]).encode(), []

    monkeypatch.setattr(portal_module, "send", send)
    assert cli.main(["fetch", "first"]) == 0
    data = tmp_path / "archive" / "_data"
    before = {name: (data / name).read_bytes() for name in ("first.json", "manifest.json")}
    assert b"first:p1" in before["manifest.json"]
    failing = True
    assert cli.main(["fetch", "first"]) == 1
    assert {name: (data / name).read_bytes() for name in before} == before


def test_network_error_does_not_show_a_signed_link(portal, monkeypatch):
    def send(opener, request, pause):
        raise http.client.InvalidURL(f"URL can't contain control characters. {request.full_url!r}")

    monkeypatch.setattr(portal_module, "send", send)
    with pytest.raises(PortalError, match=re.escape("Network error: InvalidURL")) as caught:
        portal.media("https://resource.kidskonnect.cloud/a.jpg?Signature=secret")
    assert str(caught.value) == "Network error: InvalidURL"


def test_login_reports_until_when_the_session_is_valid(tmp_path, monkeypatch, capsys):
    expiry = 1_800_000_000
    body = base64.urlsafe_b64encode(json.dumps({"exp": expiry}).encode()).decode().rstrip("=")
    monkeypatch.setattr(portal_module, "send", lambda opener, request, pause: refreshed(f"x.{body}.y"))
    monkeypatch.setattr(cli, "CONFIG_FOLDER", tmp_path)
    (tmp_path / "value").write_text("a.b.c", encoding="utf-8")
    assert cli.main(["login", "demo", "--from-file", str(tmp_path / "value")]) == 0
    until = time.strftime("%H:%M", time.localtime(expiry))
    assert capsys.readouterr().out == f"demo: logged in, session valid until {until}\n"


def test_fetch_goes_on_after_a_missing_session(tmp_path, monkeypatch, capsys):
    asked = fetch_two(tmp_path, monkeypatch, "first", None)
    TokenStore(tmp_path).path("first").unlink()
    assert cli.main(["fetch"]) == 1
    assert capsys.readouterr().err == "Error: No session for first. Run: ouderportaal-archive login first\n"
    assert set(asked) == {"last"}


def test_fetch_stops_at_a_disk_error(tmp_path, monkeypatch, capsys):
    asked = fetch_two(tmp_path, monkeypatch, "first", None)

    def full(path, value):
        raise OSError("disk full")

    monkeypatch.setattr(archive, "write_json", full)
    assert cli.main(["fetch"]) == 1
    assert capsys.readouterr().err == "Error: disk full\n"
    assert set(asked) == {"first"}
