"""Tesseract OCR for scanned pages and screenshots, graceful when absent."""

import time
from functools import lru_cache

from PIL import Image

from . import intake_limits
from .intake_limits import check_deadline


@lru_cache(maxsize=1)
def ocr_available() -> bool:
    try:
        import pytesseract

        pytesseract.get_tesseract_version()
    except Exception:  # noqa: BLE001 - any tesseract failure means unavailable
        return False
    return True


def ocr_text(image: Image.Image, deadline: float) -> str | None:
    """OCR a grayscale image. Returns None when tesseract is unavailable."""
    check_deadline(deadline)
    try:
        import pytesseract
    except ImportError:
        return None
    remaining = max(deadline - time.monotonic(), 0.5)
    for langs in intake_limits.OCR_LANGS:
        try:
            text = pytesseract.image_to_string(image, lang=langs, timeout=remaining)
            break
        except pytesseract.TesseractError as exc:
            if "language" not in str(exc).lower():
                return None
        except (pytesseract.TesseractNotFoundError, OSError):
            return None
        except RuntimeError:
            raise ValueError("parser_timeout") from None
    else:
        return None
    check_deadline(deadline)
    return text.strip()[: intake_limits.MAX_OCR_TEXT_CHARS]
