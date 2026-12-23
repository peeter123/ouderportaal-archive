"""Read-only client for one parent portal (by default https://<provider>.ouderportaal.nl)."""

import base64
import http.client
import json
import re
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlparse

COOKIE = "__Host-refresh_token"
MEDIA_DOMAIN = ".kidskonnect.cloud"
ALBUM_PAGE = 50
PAUSE = 0.4
RETRIES = 3


class PortalError(Exception):
    """The portal gave an answer the tool cannot use."""


class LoginRequired(PortalError):
    """The stored session is missing or no longer accepted."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def parse(body: bytes):
    """The JSON of an answer. An answer that is not JSON is an error of the portal."""
    try:
        return json.loads(body)
    except ValueError:
        raise PortalError("The answer is not JSON") from None


def unexpected(what: str) -> PortalError:
    return PortalError(f"The answer has an unexpected shape: {what}")


def as_object(value, what: str) -> dict:
    if not isinstance(value, dict):
        raise unexpected(what)
    return value


def as_objects(value, what: str) -> list[dict]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise unexpected(what)
    return value


def check_photos(photos, what: str) -> None:
    """Photos are a list of objects or nothing, and so are the child tags of each."""
    if photos is None:
        return
    for photo in as_objects(photos, what):
        if photo.get("childTags") is not None:
            as_objects(photo["childTags"], "childTags")


def check_card(card: dict) -> None:
    """The parts of a timeline card that the archive goes through."""
    if "children" in card:
        as_objects(card["children"], "children")
    journal = card.get("journal")
    if journal is not None or card.get("type") == "journal":
        check_photos(as_object(journal, "journal").get("photos"), "photos")
    check_photos(card.get("photos"), "photos")


def new_opener() -> urllib.request.OpenerDirector:
    """Sends requests without following redirects. It adds no token and keeps no cookie."""
    return urllib.request.build_opener(_NoRedirect)


def send(
    opener: urllib.request.OpenerDirector, request: urllib.request.Request, pause: float, limit: int | None = None
) -> tuple[bytes, list[str]]:
    """Send one request, retrying on network trouble and temporary server errors.

    With a limit, no more than that many bytes are read, and a longer answer is an error.
    """
    for attempt in range(1, RETRIES + 1):
        time.sleep(pause)
        try:
            with opener.open(request, timeout=60) as response:
                body = response.read() if limit is None else response.read(limit + 1)
                if limit is not None:
                    if len(body) > limit:
                        raise PortalError(f"The answer is longer than {limit} bytes")
                    if getattr(response, "length", None):  # a read with a size does not report this itself
                        raise ConnectionError("The answer was cut off")
                return body, response.headers.get_all("Set-Cookie") or []
        except urllib.error.HTTPError as error:
            if (error.code != 429 and error.code < 500) or attempt == RETRIES:
                raise
        except OSError:
            if attempt == RETRIES:
                raise
        time.sleep(pause * 5 * attempt)
    raise AssertionError("unreachable")


class TokenStore:
    """Keeps the newest refresh token of each provider in a private folder."""

    def __init__(self, folder: Path):
        self.folder = folder

    def path(self, provider: str) -> Path:
        return self.folder / f"{provider}.token"

    def load(self, provider: str) -> str:
        try:
            return self.path(provider).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            raise LoginRequired(f"No session for {provider}. Run: ouderportaal-archive login {provider}") from None

    def save(self, provider: str, token: str) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        target = self.path(provider)
        temp = target.with_suffix(".tmp")
        temp.touch(mode=0o600)
        temp.write_text(token, encoding="utf-8")
        temp.replace(target)


def clean_token(value: str) -> str:
    """Accept the bare cookie value or a copied 'name=value;' pair."""
    value = value.strip().strip('"')
    if "refresh_token=" in value:
        value = value.split("refresh_token=", 1)[1]
    value = value.split(";", 1)[0].strip()
    if not re.fullmatch(r"[\w-]+\.[\w-]+\.[\w-]+", value):
        raise PortalError("That does not look like a refresh token")
    return value


def token_expiry(token: str) -> float | None:
    """Expiry time of a JWT in seconds since the epoch, without checking its signature."""
    try:
        part = token.split(".")[1]
        return float(json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))["exp"])
    except (IndexError, KeyError, ValueError):
        return None


class Portal:
    def __init__(self, provider: str, url: str, store: TokenStore, pause: float = PAUSE):
        """The url is where the token goes: pass one from config.py, which accepts portal addresses only."""
        if not re.fullmatch(r"[a-z0-9-]+", provider):
            raise PortalError(f"Invalid provider name: {provider!r}")
        self.provider = provider
        self.base = url
        self.store = store
        self.pause = pause
        self._access: str | None = None
        self._opener = new_opener()

    # --- HTTP ---------------------------------------------------------------------------------------------------

    def _send(self, request: urllib.request.Request) -> tuple[bytes, list[str]]:
        try:
            return send(self._opener, request, self.pause)
        except urllib.error.HTTPError:
            raise
        except http.client.HTTPException as error:  # its text can hold a signed link
            raise PortalError(f"Network error: {type(error).__name__}") from None
        except OSError as error:  # apart from an OSError of the local disk
            raise PortalError(f"Network error: {error}") from None

    def refresh(self) -> None:
        """Exchange the refresh token for an access token. The portal replaces the refresh token each time."""
        token = self.store.load(self.provider)
        request = urllib.request.Request(
            self.base + "/auth-api/token",
            data=b"{}",
            method="PUT",
            headers={"Content-Type": "application/json", "Accept": "application/json", "Cookie": f"{COOKIE}={token}"},
        )
        try:
            body, cookies = self._send(request)
        except urllib.error.HTTPError as error:
            if error.code in (400, 401, 403):
                raise LoginRequired(
                    f"The session for {self.provider} has ended. Run: ouderportaal-archive login {self.provider}"
                ) from None
            raise PortalError(f"Token refresh failed: HTTP {error.code}") from None
        for header in cookies:
            cookie = SimpleCookie()
            cookie.load(header)
            if COOKIE in cookie and cookie[COOKIE].value:
                self.store.save(self.provider, cookie[COOKIE].value)
        data = as_object(parse(body or b"{}"), "token")
        self._access = as_object(data.get("payload") or data, "token").get("authToken")
        if not self._access:
            raise PortalError("Token refresh returned no access token")

    def _get(self, path: str):
        for renewed in (False, True):
            if self._access is None:
                self.refresh()
                renewed = True
            request = urllib.request.Request(
                f"{self.base}/restservices-parent{path}",
                headers={"Authorization": f"Bearer {self._access}", "Accept": "application/json"},
            )
            try:
                return parse(self._send(request)[0])
            except urllib.error.HTTPError as error:
                if error.code != 401 or renewed:
                    raise PortalError(f"GET {path.split('?')[0]} failed: HTTP {error.code}") from None
                self._access = None
        raise PortalError(f"GET {path.split('?')[0]} failed: not authorized")

    # --- Content ------------------------------------------------------------------------------------------------

    def timeline(self) -> Iterator[dict]:
        """Every timeline card, newest first. The number in the path is a card offset, not a page number."""
        offset = 0
        while cards := as_objects(self._get(f"/timeline/cards/v2/{offset}"), "timeline"):
            for card in cards:
                check_card(card)
            yield from cards
            offset += len(cards)

    def album(self) -> Iterator[dict]:
        """Every photo and video in the "all" album. The index is an item offset."""
        index = 0
        while True:
            answer = self._get(f"/v2/albums/?nrOfPhotos={ALBUM_PAGE}&index={index}&type=ALL")
            photos = as_object(answer, "album").get("photos")
            check_photos(photos, "photos")
            if not photos:
                return
            yield from photos
            index += len(photos)

    def media(self, url: str) -> bytes:
        """Download a photo or video. The link is signed, so no token is sent."""
        parts = urlparse(url)
        if parts.scheme != "https" or not (parts.hostname or "").endswith(MEDIA_DOMAIN):
            raise PortalError(f"Unexpected media host: {parts.hostname}")
        try:
            return self._send(urllib.request.Request(url))[0]
        except urllib.error.HTTPError as error:
            raise PortalError(f"Media download failed: HTTP {error.code}") from None
