from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from awi_transfer.diagnostics import redact
from awi_transfer.preview import PreviewError, decode_image, sanitize_svg
from awi_transfer.settings import AppSettings, apply_folder_template


def test_svg_scripts_and_external_references_are_removed():
    hostile = (
        b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" onload="x()">'
        b"<script>alert(1)</script><foreignObject><div/></foreignObject>"
        b'<image xlink:href="http://evil.example/p.png"/><image href="file:///c:/secret"/>'
        b"<style>@import url(http://evil.example/a.css);</style>"
        b'<rect fill="url(http://evil.example/f)" onclick="y()" width="1" height="1"/><use href="#ok"/></svg>'
    )
    cleaned = sanitize_svg(hostile)
    for fragment in (b"script", b"evil", b"onload", b"onclick", b"foreignObject", b"file:", b"@import"):
        assert fragment not in cleaned
    assert b'href="#ok"' in cleaned


def test_svg_with_entities_is_refused():
    with pytest.raises(PreviewError):
        sanitize_svg(b'<!DOCTYPE svg [<!ENTITY a "aaaa">]><svg xmlns="http://www.w3.org/2000/svg">&a;</svg>')


def test_exif_orientation_applied_without_rewriting_source(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    path = tmp_path / "rotated.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (200, 100), "red").save(path, exif=exif)
    before = path.read_bytes()
    decoded = decode_image(path)
    assert (decoded.width, decoded.height) == (100, 200)
    assert (decoded.source_width, decoded.source_height) == (100, 200)
    assert path.read_bytes() == before


@pytest.mark.parametrize("suffix", ["png", "gif", "bmp", "tiff", "webp"])
def test_core_raster_formats(tmp_path, suffix):
    Image = pytest.importorskip("PIL.Image")
    path = tmp_path / f"x.{suffix}"
    Image.new("RGB", (30, 20), "blue").save(path)
    assert decode_image(path).width == 30


def test_heic_decodes_when_plugin_present(tmp_path):
    pillow_heif = pytest.importorskip("pillow_heif")
    Image = pytest.importorskip("PIL.Image")
    pillow_heif.register_heif_opener()
    path = tmp_path / "x.heic"
    Image.new("RGB", (64, 48), "green").save(path)
    assert decode_image(path).height == 48


@pytest.mark.parametrize(("name", "reason"), [("bad.jpg", "corrupt"), ("shot.dng", "missing_raw")])
def test_preview_failures_are_explained(tmp_path, name, reason):
    path = tmp_path / name
    path.write_bytes(b"not an image")
    with pytest.raises(PreviewError) as caught:
        decode_image(path)
    assert caught.value.reason == reason


def test_redaction():
    text = redact(
        "failed C:\\Users\\someone\\Pictures\\holiday.jpg\nserial R58M12ABCDE\n"
        "\\\\?\\usb#vid_04e8&pid_6860#abc123#{guid}\nDCIM/Camera/secret-name.heic: bad"
    )
    for secret in ("someone", "holiday", "R58M12ABCDE", "vid_04e8", "secret-name"):
        assert secret not in text


def test_folder_template_is_safe(tmp_path):
    result = apply_folder_template(
        tmp_path, "A/{device}/{date}_{time}/../{root}", device="My: Phone/..", root="..",
        when=datetime(2026, 1, 2, 3, 4),
    )  # fmt: skip
    relative = Path(result).relative_to(tmp_path).parts
    assert relative[0] == "A" and ".." not in relative and "2026-01-02_0304" in relative


def test_settings_reject_wrong_types(rig):
    rig.manager.repository.set_settings({"retry_count": "many", "appearance": "dark"})
    settings = AppSettings.load(rig.manager.repository)
    assert settings.retry_count == 3 and settings.appearance == "dark"
