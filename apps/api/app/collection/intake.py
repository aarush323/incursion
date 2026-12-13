"""Candidate document intake: secure local parsing of uploaded files.

extract() validates the upload, parses PDF and image bytes with pypdf,
pypdfium2, Pillow, zxing-cpp and Tesseract, and returns only typed
proposals: allowlisted source suggestions, fixed-dictionary skill tags,
predicate claim drafts, fixed warning codes and optional proposed CP
counts. Raw document text, links and secrets never leave this module and
no network access is used.

Every failure raises ValueError whose message is a fixed safe code; the
API layer maps codes to HTTP statuses (415 for file type mismatches, 413
for size/expansion, 422 for malformed or encrypted input).
"""

import os
from typing import TypedDict

from . import (
    intake_counts,
    intake_drafts,
    intake_image,
    intake_limits,
    intake_links,
    intake_ocr,
    intake_pdf,
    intake_qr,
    intake_skills,
)


class Suggestion(TypedDict):
    source: str
    locator: str


class ProposedCounts(TypedDict, total=False):
    easy: int
    medium: int
    hard: int
    solved: int
    rating: int


class IntakeResult(TypedDict, total=False):
    suggestions: list[Suggestion]
    claim_tags: list[str]
    claim_drafts: list[dict[str, object]]
    warnings: list[str]
    proposed_counts: ProposedCounts


KINDS = frozenset({"resume", "certificate", "cp_image"})
_KIND_FORMATS: dict[str, frozenset[str]] = {
    "resume": frozenset({"pdf"}),
    "certificate": frozenset({"pdf", "png", "jpeg"}),
    "cp_image": frozenset({"png", "jpeg"}),
}
_CONTENT_TYPES = {"pdf": "application/pdf", "png": "image/png", "jpeg": "image/jpeg"}
_MAGIC_BYTES = {
    "pdf": b"%PDF-",
    "png": b"\x89PNG\r\n\x1a\n",
    "jpeg": b"\xff\xd8\xff",
}
_EXTENSIONS = {".pdf": "pdf", ".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg"}


def extract(data: bytes, kind: str, filename: str, content_type: str) -> dict:
    """Parse an uploaded document into typed intake proposals.

    Never raises anything but ValueError with a fixed safe code.
    """
    if kind not in KINDS:
        raise ValueError("invalid_kind")
    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise ValueError("empty_file")
    if len(data) > intake_limits.MAX_FILE_BYTES:
        raise ValueError("file_too_large")
    file_format = _validate_format(data, filename, content_type)
    if file_format not in _KIND_FORMATS[kind]:
        raise ValueError("kind_format_mismatch")

    deadline = intake_limits.parse_deadline()
    suggestions: list[Suggestion] = []
    warnings: list[str] = []
    claim_tags: list[str] = []
    claim_drafts: list[dict[str, object]] = []
    proposed_counts: ProposedCounts | None = None

    annotation_urls: list[str] = []
    qr_payloads: list[str] = []
    if file_format == "pdf":
        texts, annotation_urls = intake_pdf.read_pdf_text_and_links(data, deadline)
        page_images = intake_pdf.render_pdf_pages(data, deadline)
        for image in page_images:
            qr_payloads.extend(intake_qr.read_qr_texts(image, deadline))
        ocr_pool: list[str] = []
        needed_ocr = False
        for index, page_text in enumerate(texts):
            if len(page_text.strip()) >= intake_limits.MIN_TEXT_CHARS:
                continue
            needed_ocr = True
            if index < len(page_images):
                ocr_text = intake_ocr.ocr_text(page_images[index], deadline)
                if ocr_text:
                    ocr_pool.append(ocr_text)
        if needed_ocr and not intake_ocr.ocr_available():
            warnings.append("ocr_unavailable")
        text = "\n".join(texts + ocr_pool)
    else:
        image = intake_image.decode_image(data, deadline)
        qr_payloads = intake_qr.read_qr_texts(image, deadline)
        text = intake_ocr.ocr_text(image, deadline) or ""
        if not intake_ocr.ocr_available():
            warnings.append("ocr_unavailable")

    suggestions.extend(intake_links.suggestions_from_urls(annotation_urls))
    suggestions.extend(
        intake_links.suggestions_from_urls(intake_links.extract_text_urls(text))
    )
    for payload in qr_payloads:
        qr_hits = (
            intake_links.suggestions_from_urls([payload])
            if payload.lower().startswith("https://")
            else []
        )
        if qr_hits:
            suggestions.extend(qr_hits)
        else:
            warnings.append("qr_payload_ignored")

    if kind == "resume":
        claim_tags = intake_skills.extract_skill_tags(text)
        claim_drafts.extend(intake_drafts.hackathon_drafts(text))
    elif kind == "certificate":
        qr_hosts = frozenset(
            suggestion["locator"].split("/", 1)[0]
            for suggestion in suggestions
            if suggestion["source"] == "credential"
        )
        draft, ambiguous = intake_drafts.credential_draft(text, qr_hosts)
        if draft is None:
            warnings.append("issuer_unrecognized")
        else:
            claim_drafts.append(draft)
            if ambiguous:
                warnings.append("issuer_ambiguous")
    else:
        platforms = intake_counts.detect_platforms(text)
        if len(platforms) > 1:
            warnings.append("platform_ambiguous")
            platform: str | None = None
        elif len(platforms) == 1:
            platform = platforms[0]
        else:
            platform = None
            if text.strip():
                warnings.append("platform_unrecognized")
        if platform in intake_counts.COUNT_PLATFORMS:
            counts = intake_counts.parse_proposed_counts(text, platform)
            if counts:
                if (
                    all(key in counts for key in ("easy", "medium", "hard", "solved"))
                    and counts["easy"] + counts["medium"] + counts["hard"]
                    > counts["solved"]
                ):
                    warnings.append("counts_inconsistent")
                proposed_counts = counts
            else:
                warnings.append("counts_not_detected")
        elif platform is not None:
            warnings.append("counts_unsupported_source")

    result: IntakeResult = {
        "suggestions": _dedupe_suggestions(suggestions),
        "claim_tags": sorted(set(claim_tags)),
        "claim_drafts": _dedupe_drafts(claim_drafts),
        "warnings": sorted(set(warnings)),
    }
    if proposed_counts is not None:
        result["proposed_counts"] = proposed_counts
    return result


def _validate_format(data: bytes, filename: str, content_type: str) -> str:
    declared = content_type.split(";", 1)[0].strip().lower()
    detected = next(
        (fmt for fmt, magic in _MAGIC_BYTES.items() if data.startswith(magic)), None
    )
    if detected is None:
        raise ValueError("magic_bytes_mismatch")
    if declared != _CONTENT_TYPES[detected]:
        raise ValueError("content_type_mismatch")
    if filename and _EXTENSIONS.get(os.path.splitext(filename)[1].lower()) != detected:
        raise ValueError("extension_mismatch")
    return detected


def _dedupe_suggestions(suggestions: list[Suggestion]) -> list[Suggestion]:
    found: dict[tuple[str, str], None] = {}
    for suggestion in suggestions:
        found[(suggestion["source"], suggestion["locator"])] = None
    return [
        {"source": source, "locator": locator} for source, locator in sorted(found)
    ]


def _dedupe_drafts(drafts: list[dict[str, object]]) -> list[dict[str, object]]:
    seen: set[tuple[object, ...]] = set()
    unique: list[dict[str, object]] = []
    for draft in drafts:
        key = tuple(sorted(draft.items()))
        if key not in seen:
            seen.add(key)
            unique.append(draft)
    return unique
