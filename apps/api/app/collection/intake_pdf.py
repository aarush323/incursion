"""PDF text, URI annotation and page rendering helpers for intake."""

from io import BytesIO

import pypdfium2 as pdfium
from PIL import Image
from pypdf import PdfReader

from . import intake_limits
from .intake_limits import check_deadline


def read_pdf_text_and_links(
    data: bytes, deadline: float
) -> tuple[list[str], list[str]]:
    try:
        reader = PdfReader(BytesIO(data))
    except Exception:  # noqa: BLE001 - hostile input boundary
        raise ValueError("malformed_file") from None
    if reader.is_encrypted:
        raise ValueError("encrypted_pdf")
    pages = list(reader.pages)
    if not pages:
        raise ValueError("malformed_file")
    if len(pages) > intake_limits.MAX_PDF_PAGES:
        raise ValueError("page_limit_exceeded")
    texts: list[str] = []
    uris: list[str] = []
    for page in pages:
        check_deadline(deadline)
        try:
            texts.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - one bad page must not kill intake
            texts.append("")
        for annot in page.get("/Annots") or ():
            try:
                obj = annot.get_object()
                if str(obj.get("/Subtype")) != "/Link":
                    continue
                action = obj.get("/A")
                if action is None or str(action.get("/S")) != "/URI":
                    continue
                uri = action.get("/URI")
                if uri:
                    uris.append(str(uri))
            except Exception:  # noqa: S112, BLE001 - skip hostile annotations
                continue
    return texts, uris


def render_pdf_pages(data: bytes, deadline: float) -> list[Image.Image]:
    try:
        doc = pdfium.PdfDocument(data)
    except Exception:  # noqa: BLE001 - hostile input boundary
        raise ValueError("malformed_file") from None
    try:
        if len(doc) > intake_limits.MAX_PDF_PAGES:
            raise ValueError("page_limit_exceeded")
        max_pixels = intake_limits.MAX_IMAGE_MEGAPIXELS * 1_000_000
        images: list[Image.Image] = []
        for index in range(len(doc)):
            check_deadline(deadline)
            try:
                page = doc[index]
                width, height = page.get_size()
                area = width * height
                scale = min(3.0, (max_pixels / area) ** 0.5) if area > 0 else 1.0
                scale = max(scale, 0.5)
                images.append(page.render(scale=scale).to_pil().convert("L"))
            except Exception:  # noqa: BLE001 - unrenderable page becomes blank
                images.append(Image.new("L", (1, 1)))
        return images
    finally:
        doc.close()
