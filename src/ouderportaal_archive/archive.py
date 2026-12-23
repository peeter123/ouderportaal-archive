"""The archive on disk: portal data, photo files, manifest and day reports."""

import contextlib
import hashlib
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from .media import extension, with_capture_date
from .portal import Portal, PortalError
from .report import Entry, markdown, moments, text_lines

SAVE_EVERY = 25
URL_FIELDS = ("fullSizeUrl", "mediumUrl", "thumbUrl", "awsUrl")
Log = Callable[[str], None]


def portal_day(milliseconds: int) -> date:
    """The portal marks a day by its Dutch midnight, which is 22:00 or 23:00 UTC on the day before."""
    return (datetime.fromtimestamp(milliseconds / 1000, UTC) + timedelta(hours=12)).date()


def without_signatures(value):
    """Drop the signed part of links: it expires, and it changes on every request."""
    if isinstance(value, dict):
        return {
            k: v.split("?", 1)[0] if k in URL_FIELDS and isinstance(v, str) else without_signatures(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [without_signatures(item) for item in value]
    return value


def write_atomic(path: Path, data: bytes) -> bool:
    """Write a file in one step. Returns False when it already has this content."""
    if path.exists() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    try:
        temp.write_bytes(data)
        temp.replace(path)
    except BaseException:
        with contextlib.suppress(OSError):
            temp.unlink(missing_ok=True)  # frees the space of a full disk, so that the manifest still fits
        raise
    return True


def write_json(path: Path, value) -> None:
    write_atomic(path, json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True).encode())


def read_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def card_key(card: dict) -> str:
    if card["type"] == "journal":
        return f"journal:{card['journal']['journalId']}"
    children = ",".join(sorted(child["id"] for child in card["children"]))
    return f"{card['type']}:{portal_day(card['date'])}:{children}"


def card_photos(card: dict) -> list[dict]:
    return (card.get("photos") or []) + ((card.get("journal") or {}).get("photos") or [])


@dataclass
class Summary:
    cards: int = 0
    photos: int = 0
    downloaded: int = 0
    reports: int = 0
    failed: list[str] = field(default_factory=list)


class Archive:
    def __init__(self, root: Path, log: Log = print):
        self.root = root
        self.log = log
        self.manifest_path = root / "_data" / "manifest.json"
        self.manifest: dict[str, dict] = read_json(self.manifest_path, {})

    # --- Portal data --------------------------------------------------------------------------------------------

    def data_path(self, provider: str) -> Path:
        return self.root / "_data" / f"{provider}.json"

    def load(self, provider: str) -> dict:
        return read_json(self.data_path(provider), {"cards": {}, "album": {}})

    def providers(self) -> list[str]:
        return sorted(p.stem for p in (self.root / "_data").glob("*.json") if p != self.manifest_path)

    @staticmethod
    def merge(data: dict, cards: list[dict], album: list[dict]) -> None:
        """Add new items and update known ones. Items the portal no longer shows are kept."""
        fresh: dict[str, dict] = {}
        for card in cards:
            key = card_key(card)
            if key in fresh and "photos" in card:
                photos = fresh[key].get("photos") or []
                known = {photo["id"] for photo in photos}
                fresh[key]["photos"] = photos + [photo for photo in card["photos"] or [] if photo["id"] not in known]
            else:
                fresh[key] = without_signatures(card)
        for key, card in fresh.items():
            old = data["cards"].get(key)
            if old and "photos" in card:
                photos = card["photos"] or []
                known = {photo["id"] for photo in photos}
                card["photos"] = photos + [photo for photo in old.get("photos") or [] if photo["id"] not in known]
            data["cards"][key] = without_signatures(card)
        data["album"].update({photo["id"]: without_signatures(photo) for photo in album})

    # --- Photos -------------------------------------------------------------------------------------------------

    def _new_name(self, provider: str, day: date, suffix: str) -> str:
        stem = f"{day:%Y}/{day:%Y-%m}/{day}_{provider}_"
        used = [int(m[1]) for e in self.manifest.values() if (m := re.match(re.escape(stem) + r"(\d+)\.", e["file"]))]
        number = max(used, default=0) + 1
        while list((self.root / stem).parent.glob(f"{day}_{provider}_{number:02d}.*")):
            number += 1
        return f"{stem}{number:02d}{suffix}"

    def store_photo(self, provider: str, photo: dict, data: bytes) -> None:
        """Raises ValueError for data that is no usable photo or video, and OSError when it cannot be written."""
        key = f"{provider}:{photo['id']}"
        day = portal_day(photo["date"])
        try:
            suffix = extension(data)
            stored = with_capture_date(data, day) if suffix == ".jpg" else data
        except (OSError, SyntaxError) as error:  # Pillow reports a broken image with these
            raise ValueError(str(error)) from None
        name = self.manifest[key]["file"] if key in self.manifest else self._new_name(provider, day, suffix)
        path = self.root / name
        write_atomic(path, stored)
        self.manifest[key] = {
            "file": name,
            "sha256": hashlib.sha256(stored).hexdigest(),
            "source_sha256": hashlib.sha256(data).hexdigest(),
        }
        noon = datetime(day.year, day.month, day.day, 12).timestamp()
        os.utime(path, (noon, noon))

    def fetch(self, portal: Portal, limit: int | None = None) -> Summary:
        """Bring one provider up to date. Safe to repeat: only missing photos are downloaded."""
        provider = portal.provider
        cards = list(portal.timeline())
        album = list(portal.album())
        links = {photo["id"]: photo for card in cards for photo in card_photos(card)}
        links |= {photo["id"]: photo for photo in album}
        data = self.load(provider)
        self.merge(data, cards, album)
        write_json(self.data_path(provider), data)
        summary = Summary(cards=len(data["cards"]), photos=len(links))
        self.log(f"{provider}: {summary.cards} timeline items, {summary.photos} photos and videos")

        todo = [photo for photo in links.values() if not self.has(provider, photo["id"])]
        todo.sort(key=lambda photo: (photo["date"], photo["id"]))
        try:
            for photo in todo[:limit]:
                try:
                    self.store_photo(provider, photo, portal.media(photo["fullSizeUrl"]))
                    summary.downloaded += 1
                except (PortalError, ValueError) as error:  # an OSError is a write error and stops the run
                    summary.failed.append(f"{portal_day(photo['date'])} {photo['id']}: {error}")
                if summary.downloaded and summary.downloaded % SAVE_EVERY == 0:
                    write_json(self.manifest_path, self.manifest)
                    self.log(f"{provider}: {summary.downloaded} of {len(todo[:limit])} downloaded")
        finally:
            write_json(self.manifest_path, self.manifest)
        summary.reports = self.write_reports()
        return summary

    def has(self, provider: str, photo_id: str) -> bool:
        entry = self.manifest.get(f"{provider}:{photo_id}")
        return bool(entry) and (self.root / entry["file"]).exists()

    # --- Reports ------------------------------------------------------------------------------------------------

    def days(self) -> dict[tuple[str, date], list[Entry]]:
        """Everything recorded per child and day, from the stored portal data."""
        result: dict[tuple[str, date], dict[str, Entry]] = {}

        def entry(child: str, day: date, provider: str) -> Entry:
            return result.setdefault((child, day), {}).setdefault(provider, Entry(provider))

        def add_photo(target: Entry, provider: str, photo_id: str) -> None:
            stored = self.manifest.get(f"{provider}:{photo_id}")
            if stored and (name := Path(stored["file"]).name) not in target.photos:
                target.photos.append(name)

        for provider in self.providers():
            data = self.load(provider)
            names = {child["id"]: child["firstName"] for card in data["cards"].values() for child in card["children"]}
            for card in data["cards"].values():
                day = portal_day(card["date"])
                for child in card["children"]:
                    target = entry(child["firstName"], day, provider)
                    for photo in card_photos(card):
                        add_photo(target, provider, photo["id"])
                    if card["type"] == "journal":
                        journal = card["journal"]
                        target.author = journal.get("writtenByName") or ""
                        target.text += text_lines(journal.get("journalContent"))
                        target.moments += moments(journal.get("dayRythmContent"))
            for photo in data["album"].values():
                for tag in photo.get("childTags") or []:
                    if tag.get("ownChild") and tag["personId"] in names:
                        add_photo(
                            entry(names[tag["personId"]], portal_day(photo["date"]), provider), provider, photo["id"]
                        )
        for entries in result.values():
            for item in entries.values():
                item.photos.sort()
        return {key: [value[p] for p in sorted(value)] for key, value in sorted(result.items())}

    def write_reports(self) -> int:
        """Write one Markdown file per child per day. Returns how many files changed."""
        changed = 0
        for (child, day), entries in self.days().items():
            path = self.root / f"{day:%Y}" / f"{day:%Y-%m}" / f"{day}_{child}.md"
            changed += write_atomic(path, markdown(child, str(day), entries).encode())
        return changed

    # --- Checks -------------------------------------------------------------------------------------------------

    def verify(self) -> list[str]:
        """Compare the archive with the portal data and the checksums. Returns the problems found."""
        problems = []
        for provider in self.providers():
            data = self.load(provider)
            wanted = {photo["id"] for card in data["cards"].values() for photo in card_photos(card)} | set(
                data["album"]
            )
            missing = [i for i in sorted(wanted) if f"{provider}:{i}" not in self.manifest]
            problems += [f"not downloaded: {provider} {i}" for i in missing]
            self.log(f"{provider}: {len(wanted) - len(missing)} of {len(wanted)} photos and videos in the archive")
        for entry in self.manifest.values():
            path = self.root / entry["file"]
            if not path.exists():
                problems.append(f"file missing: {entry['file']}")
            elif hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
                problems.append(f"file changed: {entry['file']}")
        return problems
