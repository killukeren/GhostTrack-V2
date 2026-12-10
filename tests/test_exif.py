import pytest
from PIL import Image

from ghosttrack.modules import exif_gps


def make_photo(path, gps=None):
    img = Image.new("RGB", (4, 4), "red")
    exif = Image.Exif()
    exif[271] = "TestCam"
    if gps:
        exif[0x8825] = gps
    img.save(path, exif=exif)


def test_extracts_signed_coordinates(tmp_path):
    p = tmp_path / "a.jpg"
    # 6deg 12' 30" S, 106deg 49' 12" E  (Jakarta)
    make_photo(p, {1: "S", 2: (6.0, 12.0, 30.0), 3: "E", 4: (106.0, 49.0, 12.0)})
    r = exif_gps.extract(p)
    assert r.has_gps
    assert r.lat == pytest.approx(-6.208333, abs=1e-5)
    assert r.lon == pytest.approx(106.82, abs=1e-5)
    assert r.meta["Camera make"] == "TestCam"


def test_photo_without_gps(tmp_path):
    p = tmp_path / "b.jpg"
    make_photo(p)
    assert not exif_gps.extract(p).has_gps


def test_errors(tmp_path):
    with pytest.raises(exif_gps.ExifError):
        exif_gps.extract(tmp_path / "missing.jpg")
    bad = tmp_path / "c.jpg"
    bad.write_text("not an image")
    with pytest.raises(exif_gps.ExifError):
        exif_gps.extract(bad)
