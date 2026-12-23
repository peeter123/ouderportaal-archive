"""The configuration file, config.toml."""

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Provider:
    key: str
    url: str
    name: str
    color: str | None = None
    logo: Path | None = None


@dataclass(frozen=True)
class Config:
    archive: Path
    providers: dict[str, Provider]
    browser: str | None = None
    style: str | Path = "classic"  # or the path of a style sheet


def check_url(url: object, setting: str) -> str:
    """The portal address without a trailing slash. It decides where a token is sent, so only a portal is accepted."""
    pattern = r"https://((?:[a-z0-9-]+\.)+ouderportaal\.nl)/?"
    if isinstance(url, str) and (match := re.fullmatch(pattern, url, re.ASCII | re.IGNORECASE)):
        return f"https://{match[1].lower()}"
    raise ConfigError(f"Set '{setting}' to https://<name>.ouderportaal.nl, without user name, port or path")


def default_provider(key: str) -> Provider:
    if not re.fullmatch(r"[a-z0-9-]+", key):
        raise ConfigError(f"Invalid provider name {key!r}: use lowercase letters, digits and hyphens")
    if key == "manifest":  # _data/manifest.json is the list of files of the archive
        raise ConfigError("Invalid provider name 'manifest': the archive has its own file with that name")
    return Provider(key, f"https://{key}.ouderportaal.nl", key.capitalize())


def portal_provider(address: str) -> Provider:
    """The provider of a portal address or a provider name, as typed for init."""
    if re.fullmatch(r"[a-z0-9-]+", address):
        return default_provider(address)
    # A pasted address can lack https:// and can have a page behind the host.
    pattern = r"(?:https://)?((?:[a-z0-9-]+\.)+ouderportaal\.nl)(?:[/?#].*)?"
    if not (match := re.fullmatch(pattern, address, re.ASCII | re.IGNORECASE)):
        raise ConfigError("Enter https://<name>.ouderportaal.nl or only <name>, without user name or port")
    host = match[1].lower()
    default = default_provider(host.split(".")[0])
    return Provider(default.key, f"https://{host}", default.name)


def _string(value: str) -> str:
    """A TOML basic string. JSON escapes the same way, except that TOML also forbids a bare delete character."""
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def config_text(archive: Path, providers: list[Provider]) -> str:
    """A first configuration file: a list of names when every address is the default one, otherwise tables."""
    lines = [f"archive = {_string(str(archive))}"]
    if all(provider.url == default_provider(provider.key).url for provider in providers):
        lines.append(f"providers = [{', '.join(_string(provider.key) for provider in providers)}]")
    else:
        for provider in providers:
            lines += ["", f"[providers.{provider.key}]", f"url = {_string(provider.url)}"]
    return "\n".join(lines) + "\n"


def _text(table: dict, key: str, setting: str) -> str | None:
    value = table.get(key)
    if value is not None and not isinstance(value, str):
        raise ConfigError(f"Set '{setting}' to a text in quotes")
    return value


def _read(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f"Cannot read {path}: {error}") from None


def _providers(data: dict, folder: Path) -> dict[str, Provider]:
    entries = data.get("providers", [])
    if isinstance(entries, list) and all(isinstance(key, str) for key in entries):
        return {key: default_provider(key) for key in entries}
    if not isinstance(entries, dict) or not all(isinstance(table, dict) for table in entries.values()):
        raise ConfigError("Set 'providers' to a list of names or to one table per provider")
    result = {}
    for key, table in entries.items():
        default, prefix = default_provider(key), f"providers.{key}"
        if unknown := [setting for setting in table if setting not in ("url", "name", "color", "logo")]:
            raise ConfigError(f"Unknown setting '{prefix}.{unknown[0]}': use url, name, color or logo")
        logo = _text(table, "logo", f"{prefix}.logo")
        result[key] = Provider(
            key,
            check_url(table["url"], f"{prefix}.url") if "url" in table else default.url,
            _text(table, "name", f"{prefix}.name") or default.name,
            _text(table, "color", f"{prefix}.color"),
            folder / logo if logo else None,
        )
    return result


def load_config(folder: Path) -> Config:
    path = folder / "config.toml"
    try:
        data = _read(path)
    except FileNotFoundError:
        raise ConfigError(f"No configuration file: {path}") from None
    if not data.get("archive") or not data.get("providers"):
        raise ConfigError(f"Set 'archive' and 'providers' in {path}")
    book = data.get("book", {})
    if not isinstance(book, dict):
        raise ConfigError("Set 'book' to a table")
    if unknown := [setting for setting in book if setting != "style"]:
        raise ConfigError(f"Unknown setting 'book.{unknown[0]}': use style")
    style = _text(book, "style", "book.style") or "classic"
    return Config(
        Path(_text(data, "archive", "archive")),
        _providers(data, folder),
        _text(data, "browser", "browser"),
        style if style == "classic" else folder / style,
    )


def load_provider(folder: Path, key: str) -> Provider:
    """The settings of one provider. Needs no configuration file, so that a login can come first."""
    try:
        data = _read(folder / "config.toml")
    except FileNotFoundError:
        return default_provider(key)
    return _providers(data, folder).get(key) or default_provider(key)


def load_browser(folder: Path) -> str | None:
    """The configured browser. Needs no configuration file, so that a login can come first."""
    try:
        data = _read(folder / "config.toml")
    except FileNotFoundError:
        return None
    return _text(data, "browser", "browser")
