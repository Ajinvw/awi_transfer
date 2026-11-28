"""File-type registry and safe decoders. Preview never affects whether a file can be copied."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any


class Category(StrEnum):
    IMAGE = "image"
    VIDEO = "video"
    AUDIO = "audio"
    DOCUMENT = "document"
    OTHER = "other"


_CORE_IMAGES = {"jpg", "jpeg", "png", "gif", "bmp", "tif", "tiff", "webp"}
HEIF_EXTENSIONS = {"heic", "heif"}
RAW_EXTENSIONS = {"dng", "cr2", "cr3", "nef", "arw", "orf", "rw2", "raf"}
IMAGE_EXTENSIONS = _CORE_IMAGES | HEIF_EXTENSIONS | RAW_EXTENSIONS | {"svg", "avif"}
VIDEO_EXTENSIONS = {"mp4", "mov", "m4v", "avi", "mkv", "webm", "wmv", "3gp", "mpg", "mpeg", "ts", "mts", "m2ts"}
AUDIO_EXTENSIONS = {"mp3", "m4a", "aac", "wav", "flac", "ogg", "opus", "amr", "wma"}
DOCUMENT_EXTENSIONS = {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "csv", "md", "rtf", "odt"}

MAX_IMAGE_PIXELS = 120_000_000
MAX_SVG_BYTES = 5 * 1024 * 1024


def category_of(extension: str) -> Category:
    extension = extension.lower().lstrip(".")
    for category, group in (
        (Category.IMAGE, IMAGE_EXTENSIONS),
        (Category.VIDEO, VIDEO_EXTENSIONS),
        (Category.AUDIO, AUDIO_EXTENSIONS),
        (Category.DOCUMENT, DOCUMENT_EXTENSIONS),
    ):
        if extension in group:
            return category
    return Category.OTHER


class PreviewError(Exception):
    """``reason`` is one of: missing_heif, missing_raw, unsupported, corrupt, too_large, unsafe."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason, self.detail = reason, detail


@dataclass
class DecodedImage:
    rgba: bytes
    width: int
    height: int
    source_width: int
    source_height: int
    info: dict[str, str]


def _register_heif() -> bool:
    try:
        from pillow_heif import register_heif_opener
    except ImportError:
        return False
    register_heif_opener()
    return True


def decode_image(path: Path, max_edge: int = 1600) -> DecodedImage:
    """Decode a raster image with EXIF orientation applied. The source file is only read."""
    extension = path.suffix.lower().lstrip(".")
    if extension in RAW_EXTENSIONS:
        raise PreviewError("missing_raw")
    try:
        from PIL import ExifTags, Image, ImageOps
    except ImportError as exc:
        raise PreviewError("unsupported", "Pillow is not installed") from exc
    if extension in HEIF_EXTENSIONS and not _register_heif():
        raise PreviewError("missing_heif")
    try:
        with Image.open(path) as image:
            width, height = image.size
            if width * height > MAX_IMAGE_PIXELS:
                raise PreviewError("too_large", f"{width} x {height}")
            info = {"Format": image.format or extension.upper()}
            exif: Any = image.getexif()
            for tag, value in exif.items():
                name = ExifTags.TAGS.get(tag)
                if name in ("DateTime", "Make", "Model"):
                    info[name] = str(value)[:100]
            image.draft("RGB", (max_edge, max_edge))
            image = ImageOps.exif_transpose(image)
            if exif.get(0x0112) in (5, 6, 7, 8):  # orientation swaps the axes
                width, height = height, width
            image.thumbnail((max_edge, max_edge))
            rgba = image.convert("RGBA")
            return DecodedImage(rgba.tobytes(), rgba.width, rgba.height, width, height, info)
    except PreviewError:
        raise
    except Image.DecompressionBombError as exc:
        raise PreviewError("too_large", str(exc)) from exc
    except Exception as exc:
        raise PreviewError("corrupt", f"{type(exc).__name__}: {exc}") from exc


_SVG_NS = "http://www.w3.org/2000/svg"
_BLOCKED_TAGS = {"script", "foreignobject", "iframe", "audio", "video", "handler", "set", "animate"}
_EXTERNAL_CSS = re.compile(r"url\s*\(\s*(?!['\"]?#)|@import|expression\s*\(|javascript:", re.IGNORECASE)


def sanitize_svg(data: bytes) -> bytes:
    """Remove scripts, event handlers and anything that could fetch external content."""
    if len(data) > MAX_SVG_BYTES:
        raise PreviewError("too_large")
    probe = data.replace(b"\x00", b"").upper()
    if b"<!DOCTYPE" in probe or b"<!ENTITY" in probe:
        raise PreviewError("unsafe", "SVG with a DTD or entities is not rendered")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise PreviewError("corrupt", str(exc)) from exc
    if root.tag.rpartition("}")[2].lower() != "svg":
        raise PreviewError("corrupt", "not an SVG document")

    def clean(element: ET.Element) -> None:
        for name, value in list(element.attrib.items()):
            local = name.rpartition("}")[2].lower()
            allowed = ("#", "data:image/png", "data:image/jpeg")
            external_link = local in ("href", "src") and not value.strip().startswith(allowed)
            escaped_css = local == "style" and "\\" in value  # CSS escapes could hide url()
            if local.startswith("on") or external_link or escaped_css or _EXTERNAL_CSS.search(value):
                del element.attrib[name]
        for child in list(element):
            tag = child.tag.rpartition("}")[2].lower()
            css = "".join(child.itertext()) if tag == "style" else ""
            if tag in _BLOCKED_TAGS or (css and (_EXTERNAL_CSS.search(css) or "\\" in css)):
                element.remove(child)
            else:
                clean(child)

    clean(root)
    ET.register_namespace("", _SVG_NS)
    return ET.tostring(root, encoding="utf-8")
