"""Command line."""

import argparse
import getpass
import os
import sys
import time
from pathlib import Path

from .archive import Archive, write_atomic
from .book import BookError, make_books
from .branding import BrandingError, branding_path, fetch_branding, save_branding
from .browser import BrowserError, find_browser, login_window
from .config import (
    ConfigError,
    Provider,
    config_text,
    default_provider,
    load_browser,
    load_config,
    load_provider,
    portal_provider,
)
from .portal import LoginRequired, Portal, PortalError, TokenStore, clean_token, token_expiry

CONFIG_FOLDER = Path.home() / ".config" / "ouderportaal-archive"


def log(message: str) -> None:
    print(message, flush=True)


def ask(question: str) -> str:
    try:
        return input(question).strip()
    except EOFError:
        raise KeyboardInterrupt from None


def ask_archive() -> Path:
    while True:
        answer = ask("Folder for the archive: ")
        if len(answer) > 1 and answer[0] == answer[-1] and answer[0] in "\"'":
            answer = answer[1:-1]  # a pasted path
        if not answer:
            log("Enter a folder.")
            continue
        folder = None if "\0" in answer else Path(os.path.abspath(os.path.expanduser(answer)))
        if folder is None or any(0xD800 <= ord(character) <= 0xDFFF for character in str(folder)):
            log("The folder name has a character that cannot be used. Enter another folder.")
            continue
        if any(path.is_file() for path in (folder, *folder.parents)):
            log("That is a file or a place inside a file. Enter a folder.")
            continue
        return folder


def ask_providers() -> list[Provider]:
    providers: dict[str, Provider] = {}
    log("Enter the address of each portal, such as https://<name>.ouderportaal.nl. End with an empty line.")
    while True:
        answer = ask("Portal address: ")
        if not answer:
            if providers:
                return list(providers.values())
            log("Enter at least one portal.")
            continue
        try:
            provider = portal_provider(answer)
        except ConfigError as error:
            log(str(error))
            continue
        if provider.key in providers:
            log(f"{provider.key} is in the list already. Each portal needs a different first part of its address.")
            continue
        providers[provider.key] = provider


def init() -> None:
    """Write a first configuration file when there is none, and fetch the branding that is missing."""
    path = CONFIG_FOLDER / "config.toml"
    first = not path.exists()
    if first:
        archive = ask_archive()
        providers = ask_providers()
        archive.mkdir(parents=True, exist_ok=True)  # first, so that a failure leaves no configuration file
        write_atomic(path, config_text(archive, providers).encode())
        log(f"Wrote {path}")
    else:
        config = load_config(CONFIG_FOLDER)
        archive, providers = config.archive, list(config.providers.values())
        log(f"Kept {path} as it is")
    for provider in providers:
        if branding_path(archive, provider.key).exists():
            log(f"{provider.key}: branding is stored already")
            continue
        log(f"{provider.key}: reading the logo and colour from {provider.url}")
        try:
            found = fetch_branding(provider.url)
        except BrandingError as error:
            log(f"{provider.key}: no branding saved: {error}")
            continue
        save_branding(archive, provider.key, found)
        parts = (("logo", found.logo), ("colour", found.color))
        saved = " and ".join(part for part, value in parts if value)
        missing = "".join(f", no usable {part} found" for part, value in parts if not value)
        log(f"{provider.key}: saved the {saved}{missing}")
    log("Next, log in to each portal and then download:")
    for provider in providers:
        log(f"  ouderportaal-archive login {provider.key}")
    log("  ouderportaal-archive fetch")


def ask_token() -> str:
    return getpass.getpass("Refresh token (not shown): ")


def window_token(provider: Provider) -> str:
    """The token from a login window, or a pasted one when there is no browser for that window."""
    try:
        browser = find_browser(load_browser(CONFIG_FOLDER))
    except BrowserError as error:
        log(str(error))
        return ask_token()
    log("Log in to the portal in the browser window. It closes by itself.")
    return login_window(browser, provider.url, log)


def login(store: TokenStore, provider: Provider, source: Path | None, paste: bool) -> None:
    """Store a refresh token and prove that the portal accepts it."""
    if source:
        value = source.read_text(encoding="utf-8-sig")
    elif paste:
        value = ask_token()
    else:
        value = window_token(provider)
    portal = Portal(provider.key, provider.url, store)
    store.save(provider.key, clean_token(value))
    portal.refresh()
    log(f"{provider.key}: logged in{session_note(store, provider.key)}")


def session_note(store: TokenStore, provider: str) -> str:
    expiry = token_expiry(store.load(provider))
    return f", session valid until {time.strftime('%H:%M', time.localtime(expiry))}" if expiry else ""


def fetch(archive: Archive, store: TokenStore, providers: list[Provider], limit: int | None) -> bool:
    ok = True
    for provider in providers:
        try:
            summary = archive.fetch(Portal(provider.key, provider.url, store), limit)
        except PortalError as error:  # this portal only; an OSError of the disk stops the run
            name = "" if isinstance(error, LoginRequired) else f"{provider.key}: "  # that message names it already
            print(f"Error: {name}{error}", file=sys.stderr)
            ok = False
            continue
        log(f"{provider.key}: {summary.downloaded} downloaded, {len(summary.failed)} failed, {summary.reports} reports")
        for line in summary.failed:
            log(f"  failed: {line}")
        ok = ok and not summary.failed
    return ok


def parser() -> argparse.ArgumentParser:
    main_parser = argparse.ArgumentParser(prog="ouderportaal-archive", description=__doc__)
    commands = main_parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="make the first configuration file and fetch missing logos and colours")
    command = commands.add_parser("login", help="log in to a portal in a browser window")
    command.add_argument("provider")
    source = command.add_mutually_exclusive_group()
    source.add_argument("--paste", action="store_true", help="paste the token instead of using a browser window")
    source.add_argument("--from-file", type=Path, help="read the token from a file")
    command = commands.add_parser("fetch", help="download new photos and reports")
    command.add_argument("providers", nargs="*", help="default: all configured providers")
    command.add_argument("--limit", type=int, help="download at most this many photos per provider")
    commands.add_parser("verify", help="check the archive for missing or changed files")
    command = commands.add_parser("book", help="make the PDF books")
    command.add_argument("--year", type=int)
    return main_parser


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    store = TokenStore(CONFIG_FOLDER)
    try:
        if args.command == "init":
            init()
            return 0
        if args.command == "login":
            login(store, load_provider(CONFIG_FOLDER, args.provider), args.from_file, args.paste)
            return 0
        config = load_config(CONFIG_FOLDER)
        archive = Archive(config.archive, log)
        log(f"Archive: {archive.root}")
        if args.command == "fetch":
            keys = args.providers or config.providers
            providers = [config.providers.get(key) or default_provider(key) for key in keys]
            return 0 if fetch(archive, store, providers, args.limit) else 1
        if args.command == "verify":
            problems = archive.verify()
            for problem in problems:
                log(problem)
            log(f"{len(problems)} problems")
            return 1 if problems else 0
        make_books(archive, find_browser(config.browser), config.providers, config.style, args.year)
        return 0
    except (ConfigError, PortalError, BookError, BrowserError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Stopped", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
