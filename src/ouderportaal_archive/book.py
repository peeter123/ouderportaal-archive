"""One PDF book per child per year, printed from HTML by an installed Chromium browser."""

import subprocess
import tempfile
from dataclasses import replace
from datetime import date
from html import escape
from pathlib import Path

from PIL import Image, ImageOps

from .archive import Archive, write_atomic
from .branding import Branding, load_branding, logo_suffix
from .config import ConfigError, Provider, default_provider
from .report import Entry

PHOTO_SIZE = (1000, 1000)
MONTHS = [
    "januari",
    "februari",
    "maart",
    "april",
    "mei",
    "juni",
    "juli",
    "augustus",
    "september",
    "oktober",
    "november",
    "december",
]
WEEKDAYS = ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"]
# The built-in style. docs/yearbook-style.md documents the names that a style sheet can use.
CLASSIC = """
@page { size: A4; margin: 16mm 15mm; }
body { font: 10.5pt/1.45 'Segoe UI', 'Noto Sans', sans-serif; color: #222; margin: 0; }
.cover { height: 250mm; display: flex; flex-direction: column; justify-content: center; text-align: center; }
.cover h1 { font-size: 44pt; margin: 0; } .cover p { font-size: 18pt; color: #666; }
.cover p::after { content: ''; display: block; width: 45mm; height: 2mm; margin: 5mm auto 0;
  background: var(--provider-color, transparent); }
.logos { display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: 12mm; margin-top: 12mm; }
.logos .logo { height: 28mm; max-width: 75mm; object-fit: contain; box-sizing: border-box; padding: 4mm;
  border-radius: 3mm; }
.cover-name { font-size: 18pt; font-weight: 600; }
h2 { font-size: 15pt; border-bottom: 1px solid #ccc; padding-bottom: 1mm; margin: 9mm 0 3mm; break-after: avoid; }
.report { margin-bottom: 5mm; }
h3 { font-size: 9pt; color: #666; font-weight: normal; margin: 0 0 2mm; break-after: avoid;
  border-left: 1mm solid var(--provider-color, #ccc); padding-left: 3mm; }
h3 .logo { height: 9mm; max-width: 45mm; object-fit: contain; box-sizing: border-box; padding: 1mm;
  border-radius: 1mm; vertical-align: middle; margin-right: 2mm; }
.provider-name { color: #222; font-weight: 600; }
p { margin: 0 0 2mm; } ul { margin: 2mm 0; padding-left: 5mm; font-size: 9.5pt; }
.photos { display: flex; flex-wrap: wrap; gap: 3mm; margin: 3mm 0; }
.photos img { height: 62mm; max-width: 100%; object-fit: contain; break-inside: avoid; }
"""


class BookError(Exception):
    pass


def date_title(day: date) -> str:
    return f"{WEEKDAYS[day.weekday()].capitalize()} {day.day} {MONTHS[day.month - 1]}"


def _logo(brand: Branding) -> str:
    """The logo as an image, so that nothing in an SVG file becomes part of the page."""
    if not brand.logo:
        return ""
    background = ""
    if brand.logo_background:
        # A part of the logo rather than of the style: a light logo needs it with every style sheet.
        color = escape(brand.logo_background)
        background = f" style='background-color: {color}'"
    return f"<img class='logo' src='{escape(brand.logo.name)}' alt='{escape(brand.name)}'{background}>"


def _provider(key: str, brand: Branding) -> str:
    """The attributes that a style sheet uses to tell providers apart."""
    color = f" style='--provider-color: {escape(brand.color)}'" if brand.color else ""
    return f" data-provider='{escape(key)}'{color}"


def _cover(child: str, year: int, keys: list[str], brands: dict[str, Branding]) -> str:
    """Branded for one provider. With more it is neutral and shows their logos, or the name of one without a logo."""
    if len(keys) == 1:
        attributes = f"class='cover single-provider'{_provider(keys[0], brands[keys[0]])}"
        logos = _logo(brands[keys[0]])
    else:
        attributes = "class='cover multiple-providers'"
        logos = ""
        if any(brands[key].logo for key in keys):
            names = {key: f"<span class='cover-name'>{escape(brands[key].name)}</span>" for key in keys}
            logos = "".join(_logo(brands[key]) or names[key] for key in keys)
    logos = f"<div class='logos'>{logos}</div>" if logos else ""
    return f"<div {attributes}><h1>{escape(child)}</h1><p>{year}</p>{logos}</div>"


def html(child: str, year: int, days: dict[date, list[Entry]], image, brands: dict[str, Branding]) -> str:
    """The book as HTML, styled by style.css next to it.

    image(day, name) returns the link of a photo, or None to leave it out. brands has every provider of the days, and
    the logo of a brand is a file next to the page.
    """
    keys = sorted({entry.provider for entries in days.values() for entry in entries})
    out = [f"<!doctype html><html lang='nl'><meta charset='utf-8'><title>{escape(child)} {year}</title>"]
    out.append("<link rel='stylesheet' href='style.css'>")
    out.append(_cover(child, year, keys, brands))
    for day, entries in sorted(days.items()):
        out.append(f"<h2>{date_title(day)}</h2>")
        for entry in entries:
            brand = brands[entry.provider]
            author = f"<span class='author'>, {escape(entry.author)}</span>" if entry.author else ""
            out.append(f"<section class='report'{_provider(entry.provider, brand)}>")
            out.append(f"<h3>{_logo(brand)}<span class='provider-name'>{escape(brand.name)}</span>{author}</h3>")
            out += [f"<p>{escape(line)}</p>" for line in entry.text]
            if entry.moments:
                items = (f"<li><b>{escape(m.title)}</b> {escape('; '.join(m.details))}</li>" for m in entry.moments)
                out.append(f"<ul>{''.join(items)}</ul>")
            links = [link for name in entry.photos if (link := image(day, name))]
            if links:
                out.append("<div class='photos'>" + "".join(f"<img src='{escape(x)}'>" for x in links) + "</div>")
            out.append("</section>")
    return "".join(out) + "</html>"


def print_pdf(browser: str, page: Path, target: Path, profile: Path) -> None:
    command = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        f"--user-data-dir={profile}",
        "--no-pdf-header-footer",
        f"--print-to-pdf={target}",
        page.as_uri(),
    ]
    try:
        result = subprocess.run(command, capture_output=True, timeout=600, check=False)
    except subprocess.TimeoutExpired:
        raise BookError(f"The browser did not print {target.name} within 10 minutes") from None
    if result.returncode or not target.exists() or target.read_bytes()[:5] != b"%PDF-":
        raise BookError(f"The browser could not print {target.name}")


def _style_sheet(style: str | Path) -> bytes:
    if style == "classic":
        return CLASSIC.encode()
    try:
        return Path(style).read_bytes()
    except OSError:
        raise ConfigError(f"Set 'book.style' to classic or to a style sheet that can be read: {style}") from None


def _brands(root: Path, providers: list[Provider]) -> tuple[dict[str, Branding], dict[str, bytes]]:
    """The branding per provider, and the logo files under the names that the books use."""
    brands, logos = {}, {}
    for provider in providers:
        brand = load_branding(root, provider)
        if brand.logo:
            data = brand.logo.read_bytes()
            name = f"logo-{provider.key}.{logo_suffix(data)}"
            logos[name] = data
            brand = replace(brand, logo=Path(name))
        brands[provider.key] = brand
    return brands, logos


def _configured(archive: Archive, providers: dict[str, Provider], key: str) -> Provider:
    """The settings of a provider of the configuration or the archive."""
    if key in providers:
        return providers[key]
    try:
        return default_provider(key)
    except ConfigError:
        path = archive.data_path(key)
        raise ConfigError(
            f"The name of {path} is not a provider name, which has only lowercase letters, digits and hyphens. "
            "Move the file out of _data if it is a copy"
        ) from None


def make_books(
    archive: Archive,
    browser: str,
    providers: dict[str, Provider],
    style: str | Path = "classic",
    year: int | None = None,
) -> list[Path]:
    books: dict[tuple[str, int], dict[date, list[Entry]]] = {}
    for (child, day), entries in archive.days().items():
        if year in (None, day.year):
            books.setdefault((child, day.year), {})[day] = entries
    # Everything from the configuration is read before the first book, so that an error in it changes no book.
    archived = {entry.provider for days in books.values() for entries in days.values() for entry in entries}
    keys = archived | set(providers)
    brands, logos = _brands(archive.root, [_configured(archive, providers, key) for key in keys])
    files = {"style.css": _style_sheet(style), **logos}
    made = []
    for (child, book_year), days in sorted(books.items()):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            folder = Path(temp)
            for name, data in files.items():
                (folder / name).write_bytes(data)

            def image(day: date, name: str, folder: Path = folder) -> str | None:
                source = archive.root / f"{day:%Y}" / f"{day:%Y-%m}" / name
                if source.suffix not in (".jpg", ".png") or not source.exists():
                    return None
                small = folder / f"{source.stem}.jpg"
                if not small.exists():
                    with Image.open(source) as picture:
                        picture.thumbnail(PHOTO_SIZE)
                        ImageOps.exif_transpose(picture).convert("RGB").save(small, quality=82)
                return small.name

            page = folder / "book.html"
            page.write_text(html(child, book_year, days, image, brands), encoding="utf-8")
            printed = folder / "book.pdf"
            print_pdf(browser, page, printed, folder / "profile")
            target = archive.root / "Jaaroverzicht" / f"{child} {book_year}.pdf"
            write_atomic(target, printed.read_bytes())
        archive.log(f"{target.name}: {len(days)} days")
        made.append(target)
    return made
