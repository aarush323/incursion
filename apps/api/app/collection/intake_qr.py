"""QR code decoding for intake uploads. Payloads are parsed but never fetched."""

import zxingcpp
from PIL import Image

from . import intake_limits
from .intake_limits import check_deadline


def read_qr_texts(image: Image.Image, deadline: float) -> list[str]:
    check_deadline(deadline)
    try:
        results = zxingcpp.read_barcodes(image, formats=zxingcpp.BarcodeFormat.QRCode)
    except Exception:  # noqa: BLE001 - decoding failure means no QR payloads
        return []
    payloads: list[str] = []
    for result in results:
        try:
            text = result.text or ""
        except Exception:  # noqa: S112, BLE001 - skip unreadable payloads
            continue
        if (
            text
            and len(text) <= intake_limits.MAX_QR_PAYLOAD_CHARS
            and text.isprintable()
        ):
            payloads.append(text)
    return payloads
