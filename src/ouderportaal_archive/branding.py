"""The logo and main colour of a provider, as the login page of its portal uses them."""

import http.client
import io
import json
import re
import urllib.error
import urllib.request
import warnings
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from .archive import read_json, write_atomic, write_json
from .config import ConfigError, Provider
from .portal import PAUSE, PortalError, new_opener, send

MAX_LOGO = 1_000_000
MAX_PIXELS = 20_000_000
MAX_STYLE = 1_000_000
MAX_JSON = 100_000
SUFFIXES = ("svg", "png", "jpg")
# What can stand before the root element of an SVG file. Atomic, so that no file makes the match slow.
SVG = rb"(?:\xef\xbb\xbf)?(?>\s+|<\?.*?\?>|<!--.*?-->|<!DOCTYPE[^>\[]*>)*+<svg[\s/>]"


class BrandingError(Exception):
    """The portal gave no usable branding."""


@dataclass(frozen=True)
class Found:
    """What the portal gave. Every part is optional."""

    color: str | None = None
    logo: bytes | None = None
    logo_background: str | None = None  # only with a logo


@dataclass(frozen=True)
class Branding:
    """What a book shows for one provider."""

    name: str
    color: str | None = None
    logo: Path | None = None
    logo_background: str | None = None


# --- Checks -----------------------------------------------------------------------------------------------------


def check_name(value: object) -> str | None:
    """A theme or file name that stays one segment of a path: no path, host, query or encoded character."""
    if isinstance(value, str) and value not in (".", "..") and re.fullmatch(r"[A-Za-z0-9._-]+", value):
        return value
    return None


def check_color(value: object) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"#(?:[0-9A-Fa-f]{3}){1,2}", value):
        return value
    return None


def _readable(data: bytes, image_format: str) -> bool:
    """Whether Pillow reads the whole image. The size is checked before the image is decoded."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=[image_format]) as image:
                if image.width * image.height > MAX_PIXELS:
                    return False
                image.load()
    except Exception:  # Pillow raises many kinds of errors for a broken file
        return False
    return True


def logo_suffix(data: bytes) -> str | None:
    """The file type of a logo from its content, or None when it cannot be used."""
    if len(data) > MAX_LOGO:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png" if _readable(data, "PNG") else None
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg" if _readable(data, "JPEG") else None
    if b"<!entity" in data.lower():  # definitions that can expand without limit
        return None
    return "svg" if re.match(SVG, data, re.DOTALL) else None


def _css_value(style: str, name: str) -> str | None:
    """The first value of a CSS variable."""
    values = re.findall(rf"(?<![\w-]){name}\s*:([^;{{}}]*)", re.sub(r"(?s)/\*.*?(?:\*/|\Z)", "", style))
    return values[0].strip() if values else None


def _json(body: bytes | None) -> dict:
    try:
        value = json.loads(body or b"{}")
    except (ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


# --- Fetching ---------------------------------------------------------------------------------------------------


def _get(opener: urllib.request.OpenerDirector, url: str, limit: int) -> bytes | None:
    """One file of the portal, or None when the portal does not have it or it is too long."""
    try:
        return send(opener, urllib.request.Request(url), PAUSE, limit)[0]
    except urllib.error.HTTPError as error:
        if error.code == 429 or error.code >= 500:
            raise
        return None
    except PortalError:
        return None


def _fetch(url: str) -> Found:
    opener = new_opener()
    answer = _json(_get(opener, f"{url}/auth-api/theme", MAX_JSON))
    theme = check_name(answer.get("theme"))
    if not theme:
        raise BrandingError("the portal names no usable theme")
    folder = f"{url}/themes/{theme}"
    resources = _json(_get(opener, f"{folder}/manifest.json", MAX_JSON)).get("resources")
    logo_name = next(
        (
            check_name(item.get("filename"))
            for item in (resources if isinstance(resources, list) else [])
            if isinstance(item, dict) and item.get("type") == "logo"
        ),
        None,
    )
    style = (_get(opener, f"{folder}/main.css", MAX_STYLE) or b"").decode("utf-8", errors="replace")
    logo = _get(opener, f"{folder}/{logo_name}", MAX_LOGO) if logo_name else None
    if logo is not None and not logo_suffix(logo):
        logo = None
    color = check_color(_css_value(style, "--primary-color"))
    if not color and not logo:
        raise BrandingError("the theme has no usable logo or colour")
    background = check_color(_css_value(style, "--header-logo-background-color")) if logo else None
    return Found(color, logo, background)


def fetch_branding(url: str) -> Found:
    """Read the theme of a portal without a token or cookie. The url is one that config.py accepts.

    Network trouble raises BrandingError, so that no part of the branding is stored then.
    """
    try:
        return _fetch(url)
    except (OSError, http.client.HTTPException) as error:
        raise BrandingError(" ".join(str(error).split())) from None


# --- Storage ----------------------------------------------------------------------------------------------------


def branding_path(root: Path, key: str) -> Path:
    return root / "_data" / "branding" / f"{key}.json"


def save_branding(root: Path, key: str, found: Found) -> None:
    """The JSON file is written last: when it exists, the branding is complete."""
    path = branding_path(root, key)
    stored = {"color": found.color, "logo_background": found.logo_background}
    if found.logo:
        stored["logo"] = f"{key}.{logo_suffix(found.logo)}"
        write_atomic(path.with_name(stored["logo"]), found.logo)
    write_json(path, {name: value for name, value in stored.items() if value})


def _usable_logo(path: Path) -> bool:
    try:
        with path.open("rb") as stream:
            return logo_suffix(stream.read(MAX_LOGO + 1)) is not None
    except OSError:
        return False


def load_branding(root: Path, provider: Provider) -> Branding:
    """The stored branding of a provider. A setting in config.toml takes the place of the stored value."""
    prefix = f"providers.{provider.key}"
    if provider.color is not None and not check_color(provider.color):
        raise ConfigError(f"Set '{prefix}.color' to # with 3 or 6 hexadecimal digits")
    if provider.logo and not _usable_logo(provider.logo):
        limits = "at most 1 MB and 20 million pixels"
        raise ConfigError(f"Set '{prefix}.logo' to an SVG, PNG or JPEG file of {limits}: {provider.logo}")
    path = branding_path(root, provider.key)
    try:
        stored = read_json(path, {})
    except ValueError:
        stored = {}
    if not isinstance(stored, dict):
        stored = {}
    color = provider.color or check_color(stored.get("color"))
    if provider.logo:
        return Branding(provider.name, color, provider.logo)
    name = stored.get("logo")
    if name in [f"{provider.key}.{suffix}" for suffix in SUFFIXES] and _usable_logo(path.with_name(name)):
        return Branding(provider.name, color, path.with_name(name), check_color(stored.get("logo_background")))
    return Branding(provider.name, color)
