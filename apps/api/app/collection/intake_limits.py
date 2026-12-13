"""Safety limits and deadline helpers for untrusted document parsing."""

import time

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 20
MAX_IMAGE_MEGAPIXELS = 20
MAX_DECODE_SECONDS = 30.0
MIN_TEXT_CHARS = 10
MAX_QR_PAYLOAD_CHARS = 2048
OCR_LANGS = ("eng+hin", "eng")
MAX_OCR_TEXT_CHARS = 200_000


def parse_deadline() -> float:
    return time.monotonic() + MAX_DECODE_SECONDS


def check_deadline(deadline: float) -> None:
    if time.monotonic() > deadline:
        raise ValueError("parser_timeout")
