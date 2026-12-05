"""Upload hardening for screenshots before they reach a model or the disk.

* size limit before decoding;
* type detected from magic bytes, not from the file name or Content-Type;
* Pillow's decompression-bomb guard (pixel limit);
* full decode, then re-encode to PNG: drops EXIF/GPS and any appended payload;
* downscale to the size vision models actually use.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, UnidentifiedImageError

MAX_PIXELS = 40_000_000
MAX_SIDE = 2048

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class ImageRejected(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class CleanImage:
    data: bytes
    mime: str
    width: int
    height: int
    sha256: str


def sniff(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def clean_image(data: bytes, max_bytes: int) -> CleanImage:
    if not data:
        raise ImageRejected("The file is empty.")
    if len(data) > max_bytes:
        raise ImageRejected(f"Images must be under {max_bytes // 1_000_000} MB.")
    if sniff(data) is None:
        raise ImageRejected("Only PNG, JPEG or WebP screenshots are accepted.")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            rgb = img.convert("RGB")
    except Image.DecompressionBombError as exc:
        raise ImageRejected("The image is too large to process.") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise ImageRejected("The image could not be read.") from exc

    rgb.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    rgb.save(out, format="PNG", optimize=True)
    clean = out.getvalue()
    return CleanImage(clean, "image/png", rgb.width, rgb.height, hashlib.sha256(clean).hexdigest())
