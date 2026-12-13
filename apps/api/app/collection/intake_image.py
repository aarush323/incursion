"""Strict image decoding for intake uploads."""

from io import BytesIO

from PIL import Image, UnidentifiedImageError

from . import intake_limits
from .intake_limits import check_deadline


def decode_image(data: bytes, deadline: float) -> Image.Image:
    check_deadline(deadline)
    try:
        with Image.open(BytesIO(data)) as opened:
            try:
                opened.load()
            except Image.DecompressionBombError:
                raise ValueError("image_too_large") from None
            if (opened.format or "").upper() not in ("PNG", "JPEG"):
                raise ValueError("decode_failed") from None
            width, height = opened.size
            image = opened.convert("L")
    except UnidentifiedImageError:
        raise ValueError("decode_failed") from None
    except ValueError:
        raise
    except Exception:  # noqa: BLE001 - hostile input boundary
        raise ValueError("decode_failed") from None
    check_deadline(deadline)
    if width * height > intake_limits.MAX_IMAGE_MEGAPIXELS * 1_000_000:
        raise ValueError("image_too_large")
    return image
