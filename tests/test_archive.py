import json
from datetime import date
from pathlib import Path

import pytest
from test_media import jpeg

from ouderportaal_archive.archive import Archive, portal_day
from ouderportaal_archive.book import html
from ouderportaal_archive.branding import Branding
from ouderportaal_archive.portal import PortalError

WINTER = 1772578800000  # 2026-03-04 00:00 in the Netherlands (UTC+1)
SUMMER = 1783029600000  # 2026-07-03 00:00 in the Netherlands (UTC+2)
KIDS = [{"id": "k1", "firstName": "Een"}, {"id": "k2", "firstName": "Twee"}]


def photo(name, when=WINTER, child="k1", kind="photo"):
    return {
        "id": name,
        "date": when,
        "mediaType": kind,
        "fullSizeUrl": f"https://resource.kidskonnect.cloud/{name}?Signature=secret",
        "childTags": [{"personId": child, "ownChild": True}],
    }


def journal(name, photos, when=WINTER, text="<p>Dag</p>"):
    body = {"journalId": name, "photos": photos, "journalContent": text, "dayRythmContent": "", "writtenByName": "Juf"}
    return {"type": "journal", "date": when, "children": KIDS[:1], "journal": body}


class FakePortal:
    provider = "demo"

    def __init__(self, cards, album):
        self.cards, self.photos, self.broken, self.asked = cards, album, set(), []

    def timeline(self):
        return iter(json.loads(json.dumps(self.cards)))

    def album(self):
        return iter(json.loads(json.dumps(self.photos)))

    def media(self, url):
        name = url.split("/")[-1].split("?")[0]
        self.asked.append(name)
        if name in self.broken:
            raise PortalError("HTTP 403")
        return b"\x00\x00\x00\x1cftypM4V " if name.startswith("v") else jpeg()


@pytest.fixture
def portal():
    shared = {"type": "photo", "date": WINTER, "children": KIDS, "photos": [photo("p1"), photo("p2")]}
    return FakePortal([journal("j1", [photo("p1"), photo("v1", kind="video")]), shared], [photo("p1"), photo("p3")])


def test_portal_day_in_winter_and_summer():
    assert portal_day(WINTER) == date(2026, 3, 4)
    assert portal_day(SUMMER) == date(2026, 7, 3)


def test_fetch_stores_each_photo_once_and_repeats_safely(tmp_path, portal):
    archive = Archive(tmp_path, lambda message: None)
    summary = archive.fetch(portal)
    folder = tmp_path / "2026" / "2026-03"
    assert (summary.photos, summary.downloaded, summary.failed) == (4, 4, [])
    assert sorted(p.name for p in folder.iterdir()) == [
        "2026-03-04_Een.md",
        "2026-03-04_Twee.md",
        "2026-03-04_demo_01.jpg",
        "2026-03-04_demo_02.jpg",
        "2026-03-04_demo_03.jpg",
        "2026-03-04_demo_04.mp4",
    ]
    assert "secret" not in (tmp_path / "_data" / "demo.json").read_text(encoding="utf-8")
    assert archive.verify() == []
    portal.asked.clear()
    again = Archive(tmp_path, lambda message: None).fetch(portal)
    assert (again.downloaded, again.reports, portal.asked) == (0, 0, [])


def test_failed_photo_is_reported_and_retried(tmp_path, portal):
    portal.broken = {"p2"}
    archive = Archive(tmp_path, lambda message: None)
    assert len(archive.fetch(portal).failed) == 1
    assert archive.verify() == ["not downloaded: demo p2"]
    portal.broken = set()
    assert archive.fetch(portal).downloaded == 1
    assert archive.verify() == []


@pytest.mark.parametrize("data", [b"<html>", b"\xff\xd8\xffbroken", jpeg()[:200]])
def test_unusable_media_is_a_failed_photo(tmp_path, portal, data):
    media = portal.media
    portal.media = lambda url: data if "/p2?" in url else media(url)
    archive = Archive(tmp_path, lambda message: None)
    summary = archive.fetch(portal)
    assert (summary.downloaded, len(summary.failed)) == (3, 1)
    assert archive.verify() == ["not downloaded: demo p2"]


def test_write_error_stops_and_the_next_run_completes_without_duplicates(tmp_path, portal, monkeypatch):
    write_bytes = Path.write_bytes
    partial = []

    def full_disk(path, data):
        """Fails at the third photo, and after that for as long as its partial file takes up the space."""
        if (not partial and path.name.endswith("_demo_03.jpg.tmp")) or any(p.exists() for p in partial):
            write_bytes(path, data[:2])
            partial.append(path)
            raise OSError("No space left on device")
        return write_bytes(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", full_disk)
        with pytest.raises(OSError, match="No space"):
            Archive(tmp_path, lambda message: None).fetch(portal)
    assert portal.asked == ["p1", "p2", "p3"]
    assert not list(tmp_path.rglob("*.tmp"))
    portal.asked.clear()
    archive = Archive(tmp_path, lambda message: None)
    assert archive.fetch(portal).downloaded == 2
    assert portal.asked == ["p3", "v1"]
    assert sorted(p.name[-6:] for p in tmp_path.rglob("*_demo_*")) == ["01.jpg", "02.jpg", "03.jpg", "04.mp4"]
    assert archive.verify() == []


def test_photos_that_are_nothing_keep_the_known_photos():
    data = {"cards": {}, "album": {}}
    card = {"type": "photo", "date": WINTER, "children": KIDS}
    Archive.merge(data, [card | {"photos": None}, card | {"photos": [photo("p1")]}], [])
    Archive.merge(data, [card | {"photos": None}], [])
    [stored] = data["cards"].values()
    assert [p["id"] for p in stored["photos"]] == ["p1"]


def test_items_removed_from_the_portal_are_kept(tmp_path, portal):
    archive = Archive(tmp_path, lambda message: None)
    archive.fetch(portal)
    portal.cards, portal.photos = [journal("j2", [], SUMMER)], []
    archive.fetch(portal)
    assert {day for _, day in archive.days()} == {date(2026, 3, 4), date(2026, 7, 3)}
    assert archive.verify() == []


def test_verify_finds_changed_and_missing_files(tmp_path, portal):
    archive = Archive(tmp_path, lambda message: None)
    archive.fetch(portal)
    files = sorted((tmp_path / "2026" / "2026-03").glob("*_demo_*"))
    files[0].write_bytes(b"x")
    files[1].unlink()
    assert sorted(p.split(":")[0] for p in archive.verify()) == ["file changed", "file missing"]


def test_book_html(tmp_path, portal):
    portal.cards[0]["journal"]["journalContent"] = "<p>1 &lt; 2</p>"
    archive = Archive(tmp_path, lambda message: None)
    archive.fetch(portal)
    days = {day: entries for (child, day), entries in archive.days().items() if child == "Een"}
    page = html(
        "Een", 2026, days, lambda day, name: name if name.endswith(".jpg") else None, {"demo": Branding("Demo")}
    )
    assert "Woensdag 4 maart" in page and "1 &lt; 2" in page
    assert page.count("<img") == 3
