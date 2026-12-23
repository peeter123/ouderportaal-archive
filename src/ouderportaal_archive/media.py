"""File types and capture dates. Image data is never re-encoded."""

import io
import struct
from datetime import date, datetime, time

from PIL import ExifTags, Image

DATE_TIME = ExifTags.Base.DateTime
DATE_TIME_ORIGINAL = ExifTags.Base.DateTimeOriginal
EXIF_FORMAT = "%Y:%m:%d %H:%M:%S"
EXIF_HEADER = b"Exif\x00\x00"


def extension(data: bytes) -> str:
    """File extension from the content; raises ValueError for anything that is not a photo or video."""
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[4:8] == b"ftyp":
        return ".mov" if data[8:12] == b"qt  " else ".mp4"
    raise ValueError("not a known photo or video format")


def _strip_exif(data: bytes) -> bytes:
    """Remove existing Exif segments from the JPEG header."""
    out = bytearray(data[:2])
    pos = 2
    while data[pos] == 0xFF and data[pos + 1] not in (0xDA, 0xD9):
        end = pos + 2 + struct.unpack(">H", data[pos + 2 : pos + 4])[0]
        if not (data[pos + 1] == 0xE1 and data[pos + 4 : pos + 10] == EXIF_HEADER):
            out += data[pos:end]
        pos = end
    return bytes(out + data[pos:])


def _capture_time(existing: str | None, day: date) -> datetime:
    """The file's own time when it falls on the portal's day, otherwise noon on that day."""
    try:
        found = datetime.strptime(str(existing), EXIF_FORMAT)
    except ValueError:
        found = None
    return found if found and found.date() == day else datetime.combine(day, time(12))


def with_capture_date(data: bytes, day: date) -> bytes:
    """Add DateTimeOriginal to a JPEG that has none. The image data stays identical."""
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        exif = image.getexif()
        details = exif.get_ifd(ExifTags.IFD.Exif)
        if details.get(DATE_TIME_ORIGINAL):
            return data
        stamp = _capture_time(exif.get(DATE_TIME), day).strftime(EXIF_FORMAT)
        gps = dict(exif.get_ifd(ExifTags.IFD.GPSInfo))
        new = Image.Exif()
        for tag, value in exif.items():
            if tag not in (ExifTags.IFD.Exif, ExifTags.IFD.GPSInfo):
                new[tag] = value
        new.get_ifd(ExifTags.IFD.Exif)
        new[ExifTags.IFD.Exif] = {**details, DATE_TIME_ORIGINAL: stamp}
        if gps:
            new[ExifTags.IFD.GPSInfo] = gps
        block = new.tobytes()
    if not block.startswith(EXIF_HEADER):
        block = EXIF_HEADER + block
    if len(block) + 2 > 0xFFFF:
        return data
    return data[:2] + b"\xff\xe1" + struct.pack(">H", len(block) + 2) + block + _strip_exif(data)[2:]
