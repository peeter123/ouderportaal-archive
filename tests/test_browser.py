import json
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

from ouderportaal_archive import browser, cli
from ouderportaal_archive.browser import BrowserError, DevTools, find_browser, login_window
from ouderportaal_archive.portal import COOKIE, Portal, TokenStore

URL = "https://demo.ouderportaal.nl"
TOKEN = "made.up.token"


def test_missing_browser_is_an_error(monkeypatch):
    monkeypatch.setattr(browser.shutil, "which", lambda name: None)
    with pytest.raises(BrowserError):
        find_browser()


def test_configured_browser_comes_first_and_macos_paths_are_known(monkeypatch):
    monkeypatch.setattr(browser.shutil, "which", lambda name: name)
    assert find_browser("own") == "own"
    for name in ("Google Chrome", "Microsoft Edge", "Chromium"):
        assert f"/Applications/{name}.app/Contents/MacOS/{name}" in browser.BROWSERS


def test_edge_on_linux_and_per_user_installs_on_windows_are_known(monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", "C:/Users/demo/AppData/Local")
    tried = []
    monkeypatch.setattr(browser.shutil, "which", tried.append)
    with pytest.raises(BrowserError):
        find_browser()
    assert "/usr/bin/microsoft-edge" in tried
    if sys.platform == "win32":  # only Windows expands %NAME%
        for name in ("Google/Chrome", "Chromium"):
            assert f"C:/Users/demo/AppData/Local/{name}/Application/chrome.exe" in tried


# --- DevTools client --------------------------------------------------------------------------------------------


@pytest.fixture
def pair():
    """A client, the commands it sends and the end where a test writes the replies."""
    received, commands = browser._pipe()
    replies, answers = browser._pipe()
    client = DevTools(commands, replies)
    yield client, received, answers
    received.close()
    answers.close()
    client.close()
    assert commands.closed and replies.closed


def soon(seconds=5):
    return time.monotonic() + seconds


def message(value) -> bytes:
    return json.dumps(value).encode() + b"\0"


def test_split_message(pair):
    client, received, answers = pair
    data = message({"id": 1, "result": {"a": 1}})

    def answer():
        for part in (data[:5], data[5:9], data[9:]):
            answers.write(part)
            time.sleep(0.05)

    thread = threading.Thread(target=answer)
    thread.start()
    assert client.call("Test.split", soon()) == {"a": 1}
    thread.join()
    assert received.read(1000) == message({"id": 1, "method": "Test.split"})


def test_long_message(pair):
    client, _, answers = pair
    result = {"text": "y" * 300_000}
    thread = threading.Thread(target=answers.write, args=(message({"id": 1, "result": result}),))
    thread.start()
    assert client.call("Test.long", soon()) == result
    thread.join()


def test_events_between_replies_are_skipped(pair):
    client, _, answers = pair
    event = message({"method": "Some.event"})
    answers.write(event + message({"id": 1, "result": {"n": 1}}) + event + event)
    answers.write(message({"id": 2, "result": {"n": 2}}))
    assert [client.call("Test.one", soon()), client.call("Test.two", soon())] == [{"n": 1}, {"n": 2}]


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        (message({"id": 1, "error": {"message": TOKEN}}), "refused Test.bad"),
        (message({"id": 1, "result": TOKEN}), "refused Test.bad"),
        (message([TOKEN]), "cannot be read"),
        (message(TOKEN), "cannot be read"),
        (TOKEN.encode() + b"\0", "cannot be read"),
        (b"\xff" + TOKEN.encode() + b"\0", "cannot be read"),
    ],
)
def test_bad_reply_is_not_repeated_in_the_error(pair, reply, error):
    client, _, answers = pair
    answers.write(reply)
    with pytest.raises(BrowserError, match=error) as caught:
        client.call("Test.bad", soon())
    assert TOKEN not in str(caught.value)
    assert caught.value.__context__ is None


@pytest.mark.parametrize("data", [b"", message({"id": 1, "result": {}})[:-1]])
def test_closed_pipe(pair, data):
    client, _, answers = pair
    answers.write(data)
    answers.close()
    for _ in range(2):  # the second call does not wait for a reply either
        with pytest.raises(BrowserError, match="window was closed"):
            client.call("Test.closed", soon())


def test_browser_that_no_longer_reads(pair):
    client, received, _ = pair
    received.close()
    with pytest.raises(BrowserError, match="window was closed"):
        client.call("Test.closed", soon())


@pytest.mark.parametrize("part", [b"", b"x", message({"method": "Some.event"})])
@pytest.mark.parametrize(("limit", "error"), [(5, "stopped responding"), (0.2, "five minutes")])
def test_missing_reply(pair, monkeypatch, part, limit, error):
    """The time limit is for the whole reply, also when data keeps coming in."""
    client, _, answers = pair
    monkeypatch.setattr(browser, "START_TIMEOUT", 0.3)
    done = threading.Event()

    def trickle():
        while not done.wait(0.02):
            answers.write(part)

    thread = threading.Thread(target=trickle)
    thread.start()
    start = time.monotonic()
    try:
        with pytest.raises(BrowserError, match=error):
            client.call("Test.missing", soon(limit))
    finally:
        done.set()
        thread.join()
    assert time.monotonic() - start < 2


@pytest.fixture
def slow(pair, clock):
    """A client whose replies each take 15 seconds of the fake clock."""
    client = pair[0]
    arrival = {}

    def get(timeout):
        clock[0] += timeout
        if clock[0] < arrival.setdefault(client.last_id, clock[0] - timeout + 15):
            raise queue.Empty
        return message({"id": client.last_id, "result": {}})[:-1]

    client.messages = SimpleNamespace(get=get, put=lambda message: None)
    return client


def test_only_the_first_reply_may_take_longer(slow, clock):
    assert browser.REPLY_TIMEOUT < 15 < browser.START_TIMEOUT
    assert slow.call("Test.first", 300) == {}
    assert clock[0] == 15
    with pytest.raises(BrowserError, match="stopped responding"):
        slow.call("Test.second", 300)
    assert clock[0] == 15 + browser.REPLY_TIMEOUT


def test_close_does_not_wait_longer_when_it_is_the_first_call(pair, slow, clock):
    process = SimpleNamespace(wait=lambda timeout: pair[2].close(), poll=lambda: 0)  # its end closes when it ends
    browser._stop(process, slow)
    assert slow.last_id == 1 and clock[0] == browser.EXIT_TIMEOUT


# --- Start of the browser ---------------------------------------------------------------------------------------

# Answers one command over the pipes, found in the same way as a browser does.
STAND_IN = """
import json, os, sys
switch = "--remote-debugging-io-pipes="
handles = [argument.removeprefix(switch) for argument in sys.argv if argument.startswith(switch)]
if handles:
    import msvcrt
    source, target = (msvcrt.open_osfhandle(int(handle), 0) for handle in handles[0].split(","))
else:
    source, target = 3, 4
command = json.loads(os.read(source, 1000).rstrip(bytes(1)))
os.write(target, json.dumps({"id": command["id"], "result": {"method": command["method"]}}).encode() + bytes(1))
"""


def test_start_connects_the_pipes_to_the_process(pair):
    client, received, answers = pair
    process = browser._start([sys.executable, "-c", STAND_IN, URL], received.fileno(), answers.fileno())
    try:
        received.close()
        answers.close()
        assert client.call("Test.start", soon(30)) == {"method": "Test.start"}
        with pytest.raises(BrowserError, match="window was closed"):  # no copy of the end stays open here
            client.call("Test.ended", soon(30))
        assert process.wait(30) == 0
    finally:
        process.kill()


# The start for Linux and macOS without a second process: Popen only moves the pipe ends, as a child would.
MOVE = """
import os
from ouderportaal_archive import browser

first, second = os.pipe(), os.pipe()
assert first == (3, 4), first
if SWAPPED:  # the browser reads from 4 and writes to 3
    read_end, write_end, commands, replies = 4, 3, second[1], os.dup(3)
    os.dup2(4, 3)
    os.dup2(second[0], 4)
else:
    (read_end, commands), (replies, write_end) = first, second

def popen(command, pass_fds, preexec_fn, **streams):
    assert command == ["chromium", "address"] and pass_fds == (3, 4)
    own = os.dup(commands)  # number 4 can be the tool's own end, which a child replaces
    preexec_fn()
    os.write(own, b"command")
    assert os.read(3, 100) == b"command"
    os.write(4, b"reply")
    assert os.read(replies, 100) == b"reply"
    return "process"

browser.subprocess.Popen = popen
assert browser._start_posix(["chromium", "address"], read_end, write_end) == "process"
"""


@pytest.mark.parametrize("swapped", [True, False])
def test_posix_start_moves_pipe_ends_that_are_already_3_or_4(swapped):
    script = MOVE.replace("SWAPPED", str(swapped))
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr


# --- Login window -----------------------------------------------------------------------------------------------


def cookie(value=TOKEN, domain="demo.ouderportaal.nl", name=COOKIE):
    return {"name": name, "domain": domain, "value": value}


def poll(*cookies, pages=1):
    """What the browser reports in one round."""
    targets = [{"type": "page"}] * pages + [{"type": "service_worker"}]
    return {"Target.getTargets": {"targetInfos": targets}, "Storage.getCookies": {"cookies": list(cookies)}}


OTHER_HOST = poll(cookie(domain="other.ouderportaal.nl"))


class FakeBrowser:
    """Stands in for the browser process and its replies. Each round takes the next of `polls`; an error is raised."""

    def __init__(self, polls, start=None, close=None, wait=None, ends=True):
        self.polls = list(polls)
        self.start = start
        self.close = close
        self.interrupts = [wait] if wait else []
        self.ends = ends
        self.calls = []
        self.pipes = []
        self.running = True
        self.killed = False

    def pipe(self):
        self.pipes.append(real_pipe())
        return self.pipes[-1]

    def popen(self, command, **options):
        self.command, self.options = command, options
        self.profile = Path(command[1].removeprefix("--user-data-dir="))
        assert self.profile.is_dir()
        if self.start:
            raise self.start
        return self

    def call(self, client, method, limit):
        (browser_input, commands), (replies, browser_output) = self.pipes
        assert browser_input.closed and browser_output.closed
        assert not commands.closed and not replies.closed
        self.calls.append(method)
        if method == "Browser.close":
            if self.close:
                raise self.close
            self.running = not self.ends
            return {}
        if method == "Target.getTargets":
            self.round = self.polls.pop(0) if len(self.polls) > 1 else self.polls[0]
        if isinstance(self.round, BaseException):
            raise self.round
        answer = self.round[method]
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def poll(self):
        return None if self.running else 0

    def wait(self, timeout):
        if self.interrupts:
            raise self.interrupts.pop()
        if self.running:
            raise subprocess.TimeoutExpired("browser", timeout)
        return 0

    def kill(self):
        self.killed, self.running = True, False

    def cleaned_up(self):
        return not self.profile.exists() and all(end.closed for pipe in self.pipes for end in pipe)


real_pipe = browser._pipe


@pytest.fixture
def clock(monkeypatch):
    """Time that only passes by sleeping."""
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    monkeypatch.setattr(browser, "time", SimpleNamespace(monotonic=lambda: now[0], sleep=sleep))
    return now


@pytest.fixture
def window(monkeypatch, clock):
    def make(*polls, **options):
        fake = FakeBrowser(polls, **options)
        monkeypatch.setattr(browser, "_pipe", fake.pipe)
        monkeypatch.setattr(browser.subprocess, "Popen", fake.popen)
        monkeypatch.setattr(browser.DevTools, "call", lambda *args: fake.call(*args))
        return fake

    return make


def test_login_window_returns_the_token(window):
    fake = window(poll(), poll(cookie()))
    assert login_window("chromium", URL, pytest.fail) == TOKEN
    assert fake.calls == ["Target.getTargets", "Storage.getCookies"] * 2 + ["Browser.close"]
    assert not fake.killed and fake.cleaned_up()


def test_browser_command_has_a_pipe_and_no_port(window):
    fake = window(poll(cookie()))
    login_window("chromium", URL, pytest.fail)
    assert fake.command[0] == "chromium" and fake.command[-1] == URL
    for switch in ("--remote-debugging-pipe", "--no-first-run", "--no-default-browser-check", "--disable-sync"):
        assert switch in fake.command
    assert not any(part.startswith("--remote-debugging-port") for part in fake.command)
    assert {fake.options[name] for name in ("stdin", "stdout", "stderr")} == {subprocess.DEVNULL}


@pytest.mark.skipif(sys.platform != "win32", reason="handles exist only on Windows")
def test_windows_browser_inherits_only_its_own_handles(window, monkeypatch):
    import msvcrt

    fake = window(poll(cookie()))
    inheritable = []

    def popen(command, **options):
        for pipe in fake.pipes:
            inheritable.extend(msvcrt.get_osfhandle(end.fileno()) for end in pipe if os.get_inheritable(end.fileno()))
        return fake.popen(command, **options)

    monkeypatch.setattr(browser.subprocess, "Popen", popen)
    login_window("chromium", URL, pytest.fail)
    assert len(inheritable) == 2
    assert fake.options["startupinfo"].lpAttributeList == {"handle_list": inheritable}
    assert "--remote-debugging-io-pipes={},{}".format(*inheritable) in fake.command


def test_other_cookies_are_ignored(window):
    others = [
        cookie(domain="other.ouderportaal.nl"),
        cookie(domain=".demo.ouderportaal.nl"),
        cookie(name="refresh_token"),
        cookie(value=""),
    ]
    fake = window(poll(*others), poll(*others, cookie("right.one.here")))
    assert login_window("chromium", URL, pytest.fail) == "right.one.here"
    assert fake.cleaned_up()


def test_no_page_yet_is_not_a_closed_window(window):
    window(poll(pages=0), poll(pages=0), poll(), poll(cookie()))
    assert login_window("chromium", URL, pytest.fail) == TOKEN


def test_cookie_counts_when_the_page_has_just_closed(window):
    window(poll(), poll(cookie(), pages=0))
    assert login_window("chromium", URL, pytest.fail) == TOKEN


@pytest.mark.parametrize(
    "end",
    [
        poll(pages=0),
        BrowserError(browser.CLOSED),
        poll() | {"Storage.getCookies": BrowserError(browser.CLOSED)},
    ],
)
def test_closed_window(window, end):
    fake = window(poll(pages=2), poll(), end)
    with pytest.raises(BrowserError, match="window was closed"):
        login_window("chromium", URL, pytest.fail)
    assert fake.cleaned_up()


@pytest.mark.parametrize("polls", [OTHER_HOST, poll(pages=0)])
def test_time_limit(window, clock, polls):
    fake = window(polls)
    with pytest.raises(BrowserError, match="five minutes"):
        login_window("chromium", URL, pytest.fail)
    assert clock[0] == browser.LOGIN_LIMIT
    assert not fake.killed and fake.cleaned_up()


def test_browser_that_hangs_is_killed(window):
    fake = window(BrowserError(browser.SILENT), close=BrowserError(browser.SILENT))
    with pytest.raises(BrowserError, match="stopped responding"):
        login_window("chromium", URL, pytest.fail)
    assert fake.killed and fake.cleaned_up()


@pytest.mark.parametrize("error", [OSError("no start"), KeyboardInterrupt()])
def test_failed_start(window, error):
    fake = window(start=error)
    with pytest.raises(type(error)):
        login_window("chromium", URL, pytest.fail)
    assert fake.calls == [] and fake.cleaned_up()


@pytest.mark.parametrize("error", [OSError("no pipe"), KeyboardInterrupt()])
def test_failed_second_pipe_closes_the_first(monkeypatch, tmp_path, error):
    profile, first = tmp_path / "profile", real_pipe()
    profile.mkdir()
    results = [first]

    def pipe():
        if results:
            return results.pop()
        raise error

    monkeypatch.setattr(browser.tempfile, "mkdtemp", lambda prefix: str(profile))
    monkeypatch.setattr(browser, "_pipe", pipe)
    with pytest.raises(type(error)):
        login_window("chromium", URL, pytest.fail)
    assert all(end.closed for end in first) and not profile.exists()


@pytest.mark.parametrize("method", ["Target.getTargets", "Storage.getCookies"])
def test_reply_without_the_expected_list_is_unreadable(window, method):
    fake = window(poll() | {method: {"other": TOKEN}})
    with pytest.raises(BrowserError, match="cannot be read") as caught:
        login_window("chromium", URL, pytest.fail)
    assert TOKEN not in str(caught.value) and fake.cleaned_up()


@pytest.mark.parametrize("polls", [[KeyboardInterrupt()], [poll(), KeyboardInterrupt()]])
def test_interrupt_closes_the_browser_and_deletes_the_profile(window, polls):
    """The first case is Ctrl+C right after the start."""
    fake = window(*polls)
    with pytest.raises(KeyboardInterrupt):
        login_window("chromium", URL, pytest.fail)
    assert fake.calls[-1] == "Browser.close"
    assert not fake.killed and fake.cleaned_up()


@pytest.mark.parametrize("moment", ["close", "wait"])
def test_second_interrupt_during_the_close_kills_the_browser(window, moment):
    fake = window(KeyboardInterrupt(), ends=False, **{moment: KeyboardInterrupt()})
    with pytest.raises(KeyboardInterrupt):
        login_window("chromium", URL, pytest.fail)
    assert fake.killed and fake.cleaned_up()


@pytest.fixture
def locked(monkeypatch):
    """A profile that cannot be deleted during the test."""
    profiles, rmtree = [], browser.shutil.rmtree
    monkeypatch.setattr(browser.shutil, "rmtree", lambda path, **options: profiles.append(path))
    yield
    for profile in set(profiles):
        rmtree(profile)


def test_profile_that_cannot_be_deleted_is_reported(window, locked):
    fake = window(poll(cookie()))
    messages = []
    assert login_window("chromium", URL, messages.append) == TOKEN
    assert len(messages) == 1 and str(fake.profile) in messages[0] and TOKEN not in messages[0]


def test_second_interrupt_during_the_deletion_reports_the_profile(window, locked, monkeypatch):
    fake = window(KeyboardInterrupt())
    messages = []

    def interrupt(seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(browser.time, "sleep", interrupt)
    with pytest.raises(KeyboardInterrupt):
        login_window("chromium", URL, messages.append)
    assert len(messages) == 1 and str(fake.profile) in messages[0]


# --- The login command ------------------------------------------------------------------------------------------


@pytest.fixture
def command(tmp_path, monkeypatch):
    """Runs `login demo` with a stored token, a fake portal and no way to reach a real browser or prompt."""

    def send(portal, request):
        return b'{"authToken": "access"}', []

    monkeypatch.setattr(cli, "CONFIG_FOLDER", tmp_path)
    monkeypatch.setattr(Portal, "_send", send)
    monkeypatch.setattr(cli, "find_browser", lambda configured: configured or "chromium")
    monkeypatch.setattr(cli, "login_window", lambda *args: pytest.fail("no window expected"))
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: pytest.fail("no prompt expected"))
    TokenStore(tmp_path).save("demo", "old.old.old")
    return lambda *options: cli.main(["login", "demo", *options])


def stored(folder):
    return TokenStore(folder).load("demo")


def output(capsys):
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert TOKEN not in text
    return text


@pytest.mark.parametrize(
    ("config", "used"),
    [(None, "chromium"), ('providers = ["demo"]\n', "chromium"), ('browser = "own"\n', "own")],
)
def test_login_opens_a_window(command, tmp_path, monkeypatch, capsys, config, used):
    if config:
        (tmp_path / "config.toml").write_text(config, encoding="utf-8")
    opened = []
    monkeypatch.setattr(cli, "login_window", lambda *args: opened.append(args[:2]) or TOKEN)
    assert command() == 0
    assert opened == [(used, URL)]
    assert stored(tmp_path) == TOKEN
    assert "closes by itself" in output(capsys)


@pytest.mark.parametrize(
    "polls",
    [[poll(), poll(pages=0)], [OTHER_HOST], [BrowserError(browser.SILENT)]],
)
def test_unfinished_login_keeps_the_stored_token(command, tmp_path, monkeypatch, capsys, window, polls):
    window(*polls)
    monkeypatch.setattr(cli, "login_window", login_window)
    assert command() == 1
    assert stored(tmp_path) == "old.old.old"
    assert "Error: " in output(capsys)


def test_interrupted_login_ends_without_a_traceback(command, tmp_path, monkeypatch, capsys, window):
    window(KeyboardInterrupt())
    monkeypatch.setattr(cli, "login_window", login_window)
    assert command() == 130
    assert stored(tmp_path) == "old.old.old"
    assert capsys.readouterr().err == "Stopped\n"


def test_refused_token_asks_to_log_in_again(command, monkeypatch, capsys):
    def refuse(portal, request):
        raise urllib.error.HTTPError(URL, 401, "", {}, None)

    monkeypatch.setattr(Portal, "_send", refuse)
    monkeypatch.setattr(cli, "login_window", lambda *args: TOKEN)
    assert command() == 1
    assert "login demo" in output(capsys)


def test_paste_opens_no_window(command, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: TOKEN)
    assert command("--paste") == 0
    assert stored(tmp_path) == TOKEN
    output(capsys)


def test_without_a_browser_the_token_is_asked(command, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "find_browser", find_browser)
    monkeypatch.setattr(browser.shutil, "which", lambda name: None)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: TOKEN)
    assert command() == 0
    assert stored(tmp_path) == TOKEN
    assert "No Chromium browser found" in output(capsys)


def test_from_file_opens_no_window(command, tmp_path, capsys):
    (tmp_path / "value").write_text(TOKEN, encoding="utf-8")
    assert command("--from-file", str(tmp_path / "value")) == 0
    assert stored(tmp_path) == TOKEN
    output(capsys)


def test_paste_and_from_file_exclude_each_other(command, capsys):
    with pytest.raises(SystemExit):
        command("--paste", "--from-file", "value")
    assert "not allowed with" in capsys.readouterr().err
