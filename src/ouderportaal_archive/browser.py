"""An installed Chromium browser: where it is, and a login window that is read over the DevTools Protocol."""

import contextlib
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from io import FileIO
from pathlib import Path
from urllib.parse import urlparse

from .portal import COOKIE

if sys.platform == "win32":
    import msvcrt

BROWSERS = (
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "%LOCALAPPDATA%/Google/Chrome/Application/chrome.exe",
    "%LOCALAPPDATA%/Chromium/Application/chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/microsoft-edge",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)
LOGIN_LIMIT = 5 * 60
POLL = 0.5
START_TIMEOUT = 60  # for the first reply, which also covers the start of the browser
REPLY_TIMEOUT = 10
EXIT_TIMEOUT = 10
DELETE_ATTEMPTS = 20
QUIET = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
CLOSED = "The login was not finished: the browser window was closed"
SILENT = "The login was not finished: the browser stopped responding"
TOO_LONG = "The login took longer than five minutes. Run login again"
UNREADABLE = "The browser sent a reply that cannot be read"


class BrowserError(Exception):
    pass


def find_browser(configured: str | None = None) -> str:
    for candidate in (configured, *map(os.path.expandvars, BROWSERS)):
        if candidate and (found := shutil.which(candidate)):
            return found
    raise BrowserError("No Chromium browser found. Set 'browser' in the configuration file")


class DevTools:
    """A client for the DevTools Protocol over two pipes. The messages are JSON, each ended by a zero byte."""

    def __init__(self, commands: FileIO, replies: FileIO):
        self.commands = commands
        self.replies = replies
        self.messages = queue.SimpleQueue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.last_id = 0

    def _read(self) -> None:
        """Put each message in the queue, and None at the end. A thread, because a pipe read has no time limit."""
        data = b""
        with contextlib.suppress(OSError):
            while chunk := self.replies.read(0x10000):
                *messages, data = (data + chunk).split(b"\0")
                for message in messages:
                    self.messages.put(message)
        self.messages.put(None)

    def call(self, method: str, limit: float) -> dict:
        """Send one command and wait for its reply, but not past `limit`. Other messages are skipped.

        A message can hold cookies, so no error contains any part of it.
        """
        if self.reader.ident is None:
            self.reader.start()  # not earlier, because the browser must be started without other threads
        self.last_id += 1
        timeout = START_TIMEOUT if self.last_id == 1 else REPLY_TIMEOUT
        deadline = min(time.monotonic() + timeout, limit)
        try:
            self.commands.write(json.dumps({"id": self.last_id, "method": method}).encode() + b"\0")
        except OSError:
            raise BrowserError(CLOSED) from None
        while (left := deadline - time.monotonic()) > 0:
            try:
                # A short wait, because Windows handles Ctrl+C only after it.
                message = self.messages.get(timeout=min(left, POLL))
            except queue.Empty:
                continue
            if message is None:
                self.messages.put(None)  # for the next call
                raise BrowserError(CLOSED)
            try:
                reply = json.loads(message)
            except ValueError:
                reply = None
            if not isinstance(reply, dict):
                raise BrowserError(UNREADABLE)
            if reply.get("id") == self.last_id:
                if not isinstance(reply.get("result"), dict):
                    raise BrowserError(f"The browser refused {method}")
                return reply["result"]
        raise BrowserError(SILENT if deadline < limit else TOO_LONG)

    def close(self) -> None:
        """Close both pipes, after the browser has ended. Closing a pipe that is still being read can block."""
        self.commands.close()
        if self.reader.is_alive():
            self.reader.join(EXIT_TIMEOUT)
        if not self.reader.is_alive():
            self.replies.close()


def login_window(browser: str, url: str, log: Callable[[str], None]) -> str:
    """Open the portal with a temporary profile and return the refresh token after the user has logged in there."""
    limit = time.monotonic() + LOGIN_LIMIT
    profile = Path(tempfile.mkdtemp(prefix="ouderportaal-login-"))
    try:
        command = [
            browser,
            f"--user-data-dir={profile}",
            "--remote-debugging-pipe",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-sync",
            url,
        ]
        browser_input, commands = _pipe()
        try:
            replies, browser_output = _pipe()
        except BaseException:
            browser_input.close()
            commands.close()
            raise
        client, process = DevTools(commands, replies), None
        try:
            with browser_input, browser_output:
                process = _start(command, browser_input.fileno(), browser_output.fileno())
            return _wait_for_token(client, urlparse(url).hostname, limit)
        finally:
            _stop(process, client)
    finally:
        _delete(profile, log)


def _pipe() -> tuple[FileIO, FileIO]:
    read_end, write_end = os.pipe()
    return open(read_end, "rb", buffering=0), open(write_end, "wb", buffering=0)


def _start(command: list[str], read_end: int, write_end: int) -> subprocess.Popen:
    """Start the browser with the ends of the pipes that it reads and writes. It inherits no other end."""
    start = _start_windows if sys.platform == "win32" else _start_posix
    return start(command, read_end, write_end)


def _start_windows(command: list[str], read_end: int, write_end: int) -> subprocess.Popen:
    """The browser finds the handles of its ends in a switch."""
    handles = [msvcrt.get_osfhandle(read_end), msvcrt.get_osfhandle(write_end)]
    for handle in handles:
        os.set_handle_inheritable(handle, True)
    switch = f"--remote-debugging-io-pipes={handles[0]},{handles[1]}"
    startup = subprocess.STARTUPINFO(lpAttributeList={"handle_list": handles})
    return subprocess.Popen([*command[:-1], switch, command[-1]], startupinfo=startup, **QUIET)


def _start_posix(command: list[str], read_end: int, write_end: int) -> subprocess.Popen:
    """Linux and macOS: the browser reads file descriptor 3 and writes 4."""
    copies = []
    try:
        # Copies above 4, so that no end is overwritten before it is moved, whatever its number is. It also keeps 3
        # and 4 in use here, so that subprocess does not take them for itself.
        while not copies or copies[-1] <= 4:
            copies.append(os.dup(read_end))
        copies.append(os.dup(write_end))
        source, target = copies[-2:]

        def move() -> None:
            os.dup2(source, 3)
            os.dup2(target, 4)

        return subprocess.Popen(command, pass_fds=(3, 4), preexec_fn=move, **QUIET)
    finally:
        for copy in copies:
            os.close(copy)


def _wait_for_token(client: DevTools, host: str, limit: float) -> str:
    page_seen = False
    while True:
        # The pages come first: a login that finishes just before the window closes still counts.
        try:
            targets = client.call("Target.getTargets", limit)["targetInfos"]
            cookies = client.call("Storage.getCookies", limit)["cookies"]
        except KeyError:
            raise BrowserError(UNREADABLE) from None
        for cookie in cookies:
            if cookie["name"] == COOKIE and cookie["domain"] == host and cookie["value"]:
                return cookie["value"]
        page_open = any(target["type"] == "page" for target in targets)
        if page_seen and not page_open:
            raise BrowserError(CLOSED)
        page_seen = page_open
        if time.monotonic() >= limit:
            raise BrowserError(TOO_LONG)
        time.sleep(POLL)


def _stop(process: subprocess.Popen | None, client: DevTools) -> None:
    """Close the browser. If it does not end, or after another Ctrl+C, kill this process."""
    try:
        if process:
            with contextlib.suppress(BrowserError):
                client.call("Browser.close", time.monotonic() + EXIT_TIMEOUT)
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(EXIT_TIMEOUT)
    finally:
        try:
            if process and process.poll() is None:
                process.kill()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(EXIT_TIMEOUT)
        finally:
            client.close()


def _delete(profile: Path, log: Callable[[str], None]) -> None:
    """Delete the profile, which holds the session. Windows can keep its files locked for a moment."""
    try:
        for _ in range(DELETE_ATTEMPTS):
            shutil.rmtree(profile, ignore_errors=True)
            if not profile.exists():
                return
            time.sleep(POLL)
    finally:
        if profile.exists():
            log(f"Could not delete the temporary browser profile. It holds the session. Delete it yourself: {profile}")
