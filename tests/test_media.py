import io
from datetime import date

import pytest
from PIL import ExifTags, Image

from ouderportaal_archive.media import extension, with_capture_date

DAY = date(2026, 3, 4)


def jpeg(exif=None):
    buffer = io.BytesIO()
    image = Image.effect_noise((64, 48), 60).convert("RGB")
    image.save(buffer, "JPEG", **({"exif": exif} if exif else {}))
    return buffer.getvalue()


def read(data):
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        exif = image.getexif()
        return image.tobytes(), exif, exif.get_ifd(ExifTags.IFD.Exif), exif.get_ifd(ExifTags.IFD.GPSInfo)


def test_adds_noon_without_changing_the_image():
    source = jpeg()
    result = with_capture_date(source, DAY)
    assert read(result)[2][ExifTags.Base.DateTimeOriginal] == "2026:03:04 12:00:00"
    assert read(result)[0] == read(source)[0]
    assert result[result.index(b"\xff\xdb") :] == source[source.index(b"\xff\xdb") :]


@pytest.mark.parametrize(
    ("taken", "expected"),
    [("2026:03:04 09:10:11", "2026:03:04 09:10:11"), ("2026:03:09 09:10:11", "2026:03:04 12:00:00")],
)
def test_uses_file_time_only_on_the_same_day_and_keeps_gps(taken, expected):
    exif = Image.Exif()
    exif[ExifTags.Base.DateTime] = taken
    exif[ExifTags.Base.Orientation] = 6
    exif[ExifTags.IFD.GPSInfo] = {1: "N", 2: (52.0, 15.0, 0.0)}
    _, base, details, gps = read(with_capture_date(jpeg(exif), DAY))
    assert details[ExifTags.Base.DateTimeOriginal] == expected
    assert base[ExifTags.Base.DateTime] == taken
    assert base[ExifTags.Base.Orientation] == 6
    assert gps[1] == "N"


def test_existing_capture_date_leaves_the_file_identical():
    exif = Image.Exif()
    exif[ExifTags.IFD.Exif] = {ExifTags.Base.DateTimeOriginal: "2020:01:01 01:01:01"}
    source = jpeg(exif)
    assert with_capture_date(source, DAY) == source


def test_extension_from_content():
    assert extension(jpeg()) == ".jpg"
    assert extension(b"\x00\x00\x00\x1cftypM4V ") == ".mp4"
    with pytest.raises(ValueError):
        extension(b"<html>")
