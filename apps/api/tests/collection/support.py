"""Builders for synthetic intake documents used by tests."""

from io import BytesIO

import pytest
import qrcode
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfWriter
from pypdf.annotations import Link
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    RectangleObject,
)

_FONT_CACHE: dict[int, ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}


def _font(size: int):
    if size not in _FONT_CACHE:
        _FONT_CACHE[size] = ImageFont.load_default(size=size)
    return _FONT_CACHE[size]


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def build_text_pdf(
    page_lines: list[list[str]], links: list[str] | None = None
) -> bytes:
    """One page per list of lines; URI link annotations go on the first page."""
    writer = PdfWriter()
    remaining_links = links
    for lines in page_lines:
        page = writer.add_blank_page(width=612, height=792)
        body = []
        y = 720
        for line in lines:
            body.append(f"BT /F1 12 Tf 72 {y} Td ({_escape_pdf_text(line)}) Tj ET")
            y -= 20
        content = DecodedStreamObject()
        content.set_data("\n".join(body).encode("latin-1"))
        content[NameObject("/Length")] = NumberObject(len(content.get_data()))
        page[NameObject("/Contents")] = writer._add_object(content)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        if remaining_links:
            annots = ArrayObject()
            for index, url in enumerate(remaining_links):
                annots.append(
                    Link(
                        rect=RectangleObject(
                            [72, 600 - index * 30, 400, 614 - index * 30]
                        ),
                        url=url,
                    )
                )
            page[NameObject("/Annots")] = annots
            remaining_links = None
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def build_blank_pdf(pages: int) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=100, height=100)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def build_encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.encrypt("password")
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def text_image(lines: list[str], size: tuple[int, int] = (1400, 700)) -> Image.Image:
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    font = _font(40)
    y = 30
    for line in lines:
        draw.text((40, y), line, fill="black", font=font)
        y += 64
    return image


def png_bytes(image: Image.Image) -> bytes:
    buf = BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def image_pdf(image: Image.Image) -> bytes:
    buf = BytesIO()
    image.save(buf, "PDF", resolution=150)
    return buf.getvalue()


def qr_png(payload: str, size: tuple[int, int] = (420, 420)) -> bytes:
    image = qrcode.make(payload).convert("RGB").resize(size, Image.NEAREST)
    return png_bytes(image)


def ocr_ready() -> bool:
    try:
        import pytesseract

        pytesseract.get_tesseract_version()
    except Exception:  # noqa: BLE001 - probing optional tooling
        return False
    return True


requires_ocr = pytest.mark.skipif(
    not ocr_ready(), reason="tesseract with eng+hin data unavailable"
)
