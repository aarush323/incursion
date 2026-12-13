"""End-to-end parse tests for document intake with generated documents."""

import json

import pytest

from app.collection import intake_limits
from app.collection.intake import extract

from . import support


def parse(data: bytes, kind: str, filename: str, content_type: str) -> dict:
    return extract(data, kind, filename, content_type)


def assert_error(data: bytes, kind: str, filename: str, content_type: str, code: str):
    with pytest.raises(ValueError) as exc:
        parse(data, kind, filename, content_type)
    assert str(exc.value) == code


class TestValidation:
    def test_invalid_kind(self):
        assert_error(b"x", "essay", "a.pdf", "application/pdf", "invalid_kind")

    def test_empty_file(self):
        assert_error(b"", "resume", "a.pdf", "application/pdf", "empty_file")

    def test_file_too_large(self, monkeypatch):
        monkeypatch.setattr(intake_limits, "MAX_FILE_BYTES", 8)
        assert_error(
            b"%PDF-1.4 " + b"x" * 64, "resume", "a.pdf", "application/pdf",
            "file_too_large",
        )

    def test_magic_bytes_mismatch(self):
        assert_error(
            b"not a document at all", "resume", "a.pdf", "application/pdf",
            "magic_bytes_mismatch",
        )

    def test_content_type_mismatch(self):
        pdf = support.build_text_pdf([["hello world hello world"]])
        assert_error(pdf, "resume", "a.pdf", "image/png", "content_type_mismatch")

    def test_extension_mismatch(self):
        pdf = support.build_text_pdf([["hello world hello world"]])
        assert_error(pdf, "resume", "a.txt", "application/pdf", "extension_mismatch")

    def test_kind_format_mismatch(self):
        png = support.png_bytes(support.text_image(["hello"]))
        assert_error(png, "resume", "a.png", "image/png", "kind_format_mismatch")

    def test_cp_image_rejects_pdf(self):
        pdf = support.build_text_pdf([["hello world hello world"]])
        assert_error(pdf, "cp_image", "a.pdf", "application/pdf", "kind_format_mismatch")

    def test_malformed_pdf(self):
        assert_error(
            b"%PDF-1.7\nthis is not a real pdf", "resume", "a.pdf",
            "application/pdf", "malformed_file",
        )

    def test_malformed_image(self):
        assert_error(
            b"\x89PNG\r\n\x1a\n" + b"garbage", "cp_image", "a.png", "image/png",
            "decode_failed",
        )

    def test_encrypted_pdf(self):
        assert_error(
            support.build_encrypted_pdf(), "resume", "a.pdf", "application/pdf",
            "encrypted_pdf",
        )

    def test_page_limit_exceeded(self, monkeypatch):
        monkeypatch.setattr(intake_limits, "MAX_PDF_PAGES", 2)
        assert_error(
            support.build_blank_pdf(3), "resume", "a.pdf", "application/pdf",
            "page_limit_exceeded",
        )

    def test_image_too_large(self, monkeypatch):
        monkeypatch.setattr(intake_limits, "MAX_IMAGE_MEGAPIXELS", 0.01)
        png = support.png_bytes(support.text_image(["hello"], size=(200, 200)))
        assert_error(png, "cp_image", "a.png", "image/png", "image_too_large")

    def test_parser_timeout(self, monkeypatch):
        monkeypatch.setattr(intake_limits, "MAX_DECODE_SECONDS", -1.0)
        pdf = support.build_text_pdf([["hello world hello world"]])
        assert_error(pdf, "resume", "a.pdf", "application/pdf", "parser_timeout")


class TestResume:
    def test_skills_text_links_and_annotations(self):
        pdf = support.build_text_pdf(
            [
                [
                    "Senior engineer with Python, Redis and SQL skills",
                    "graphs and caching in production",
                    "my profile lives at https://codeforces.com/profile/alice-cp",
                ]
            ],
            links=["https://github.com/alice-dev", "https://pypi.org/user/alice"],
        )
        result = parse(pdf, "resume", "resume.pdf", "application/pdf")
        assert result["claim_tags"] == [
            "caching",
            "graphs",
            "python",
            "redis",
            "sql",
        ]
        assert result["suggestions"] == [
            {"source": "codeforces", "locator": "codeforces.com/profile/alice-cp"},
            {"source": "github", "locator": "github.com/alice-dev"},
            {"source": "pypi", "locator": "pypi.org/user/alice"},
        ]
        assert result["claim_drafts"] == []
        assert result["warnings"] == []
        assert "proposed_counts" not in result

    def test_skill_whole_tokens_only(self):
        pdf = support.build_text_pdf(
            [["python3 redis_client cache cached caching Testing SQL"]]
        )
        result = parse(pdf, "resume", "resume.pdf", "application/pdf")
        assert result["claim_tags"] == ["caching", "redis", "sql", "testing"]

    def test_query_and_fragment_never_leak(self):
        pdf = support.build_text_pdf(
            [
                [
                    "see https://example.com/evil?token=super-secret-123",
                    "portfolio https://github.com/alice?tab=repositories#frag",
                ]
            ],
            links=["https://github.com/alice?utm_source=mail&token=secret-456"],
        )
        result = parse(pdf, "resume", "resume.pdf", "application/pdf")
        assert result["suggestions"] == [
            {"source": "github", "locator": "github.com/alice"}
        ]
        blob = json.dumps(result)
        assert "super-secret" not in blob
        assert "secret-456" not in blob
        assert "example.com" not in blob
        assert "token" not in blob

    @pytest.mark.parametrize(
        "url",
        [
            "http://github.com/alice",
            "https://github.com:8080/alice",
            "https://user:pass@github.com/alice",
            "https://192.168.1.5/alice",
            "https://github.com/%61lice",
            "https://github.com/alice/../bob",
            "https://github.com/alice\\evil",
            "https://evil.github.com/alice",
            "https://linkedin.com/in/alice",
            "https://github.com/users/alice",
            "https://github.com/explore",
            "mailto:alice@example.com",
            "ftp://github.com/alice",
        ],
    )
    def test_unsafe_urls_are_ignored(self, url):
        pdf = support.build_text_pdf([["see " + url]], links=[url])
        result = parse(pdf, "resume", "resume.pdf", "application/pdf")
        assert result["suggestions"] == []

    def test_bidi_control_chars_rejected_and_stripped(self):
        pdf = support.build_text_pdf(
            [["Python Redis skills on my profile"]],
            links=["https://github.com/ali\u202ece"],
        )
        result = parse(pdf, "resume", "resume.pdf", "application/pdf")
        assert result["claim_tags"] == ["python", "redis"]
        assert result["suggestions"] == []

    def test_duplicate_suggestions_dedupe_and_sort(self):
        pdf = support.build_text_pdf(
            [
                [
                    "https://github.com/zoe https://github.com/zoe",
                    "https://GitHub.com/ZOE",
                ]
            ],
            links=["https://github.com/zoe"],
        )
        result = parse(pdf, "resume", "resume.pdf", "application/pdf")
        assert result["suggestions"] == [
            {"source": "github", "locator": "github.com/zoe"}
        ]

    def test_hackathon_drafts(self):
        pdf = support.build_text_pdf(
            [
                [
                    "Participated in HackXYZ Hackathon 2024",
                    "Won 1st place at AI Hackathon",
                    "Finalist at ML Hackathon, top 3",
                ]
            ]
        )
        result = parse(pdf, "resume", "resume.pdf", "application/pdf")
        assert result["claim_drafts"] == [
            {
                "predicate": "achieved_result",
                "source": "hackathon",
                "outcome": "submitted",
                "organizer_confirmed": False,
            },
            {
                "predicate": "achieved_result",
                "source": "hackathon",
                "outcome": "winner",
                "organizer_confirmed": False,
            },
            {
                "predicate": "achieved_result",
                "source": "hackathon",
                "outcome": "finalist",
                "organizer_confirmed": False,
            },
        ]

    def test_pii_canaries_never_returned(self):
        pdf = support.build_text_pdf(
            [
                [
                    "Priya Sharma, phone +91-98765-43210, email priya@example.com",
                    "studied at St. Xavier School, roll 42, aadhaar 1234-5678-9012",
                    "python redis sql at https://github.com/priya-sharma",
                ]
            ]
        )
        result = parse(pdf, "resume", "resume.pdf", "application/pdf")
        blob = json.dumps(result)
        for canary in (
            "Priya",
            "Sharma",
            "priya@example.com",
            "98765",
            "Xavier",
            "aadhaar",
            "1234-5678-9012",
            "roll 42",
        ):
            assert canary not in blob
        assert result["suggestions"] == [
            {"source": "github", "locator": "github.com/priya-sharma"}
        ]
        assert result["claim_tags"] == ["python", "redis", "sql"]

    def test_scanned_resume_ocr_or_warning(self):
        scanned = support.image_pdf(support.text_image(["Python Redis SQL engineer"]))
        result = parse(scanned, "resume", "resume.pdf", "application/pdf")
        if support.ocr_ready():
            assert set(result["claim_tags"]) == {"python", "redis", "sql"}
            assert "ocr_unavailable" not in result["warnings"]
        else:
            assert result["claim_tags"] == []
            assert "ocr_unavailable" in result["warnings"]


class TestCertificate:
    def test_credly_qr_creates_credential_suggestion_and_draft(self):
        png = support.qr_png("https://credly.com/users/alice/badges/abc-123")
        result = parse(png, "certificate", "badge.png", "image/png")
        assert result["suggestions"] == [
            {"source": "credential", "locator": "credly.com/users/alice/badges/abc-123"}
        ]
        assert result["claim_drafts"] == [
            {
                "predicate": "holds_credential",
                "source": "credential",
                "issuer": "credly",
                "record": "found",
                "holder": "unknown",
                "validity": "unknown",
                "proof": "unchecked",
            }
        ]
        assert result["claim_tags"] == []

    def test_unknown_qr_payload_is_inert(self):
        png = support.qr_png("https://example.com/verify/x")
        result = parse(png, "certificate", "badge.png", "image/png")
        assert result["suggestions"] == []
        assert result["claim_drafts"] == []
        assert {"qr_payload_ignored", "issuer_unrecognized"} <= set(result["warnings"])

    @pytest.mark.parametrize(
        ("text", "issuer"),
        [
            ("AWS Certified Solutions Architect certificate", "aws"),
            ("This Microsoft certification confirms completion", "microsoft"),
            ("NPTEL Online Certification course completed", "nptel"),
            ("An Open Badges compliant certificate of completion", "open_badges"),
            ("Course completion certificate for Python basics", "other"),
        ],
    )
    def test_text_issuer_keywords(self, text, issuer):
        pdf = support.build_text_pdf([[text]])
        result = parse(pdf, "certificate", "cert.pdf", "application/pdf")
        assert result["claim_drafts"] == [
            {
                "predicate": "holds_credential",
                "source": "credential",
                "issuer": issuer,
                "record": "found",
                "holder": "unknown",
                "validity": "unknown",
                "proof": "unchecked",
            }
        ]

    def test_expired_keyword_sets_validity(self):
        pdf = support.build_text_pdf([["AWS certificate of completion (expired)"]])
        result = parse(pdf, "certificate", "cert.pdf", "application/pdf")
        assert result["claim_drafts"][0]["validity"] == "expired"

    def test_acclaim_qr_badge(self):
        png = support.qr_png("https://credly.acclaim.com/badges/xyz-99")
        result = parse(png, "certificate", "badge.png", "image/png")
        assert result["suggestions"] == [
            {"source": "credential", "locator": "credly.acclaim.com/badges/xyz-99"}
        ]
        assert result["claim_drafts"][0]["issuer"] == "credly"

    def test_pdf_with_credly_annotation(self):
        pdf = support.build_text_pdf(
            [["Certificate of completion"]],
            links=["https://www.credly.com/users/bob/badges/q-7"],
        )
        result = parse(pdf, "certificate", "cert.pdf", "application/pdf")
        assert result["suggestions"] == [
            {"source": "credential", "locator": "credly.com/users/bob/badges/q-7"}
        ]
        assert result["claim_drafts"][0]["issuer"] == "credly"

    @support.requires_ocr
    def test_scanned_certificate_ocr_issuer(self):
        png = support.png_bytes(
            support.text_image(
                ["Certificate of Completion", "NPTEL Online Course", "Python"]
            )
        )
        result = parse(png, "certificate", "cert.png", "image/png")
        assert result["claim_drafts"][0]["issuer"] == "nptel"
        assert "ocr_unavailable" not in result["warnings"]

    def test_certificate_without_ocr_tooling(self):
        png = support.png_bytes(support.text_image(["Certificate of Completion"]))
        result = parse(png, "certificate", "cert.png", "image/png")
        if support.ocr_ready():
            assert result["claim_drafts"][0]["issuer"] == "other"
        else:
            assert result["claim_drafts"] == []
            assert set(result["warnings"]) == {"ocr_unavailable", "issuer_unrecognized"}


class TestCpImage:
    @support.requires_ocr
    def test_leetcode_counts_and_url(self):
        png = support.png_bytes(
            support.text_image(
                [
                    "LeetCode",
                    "https://leetcode.com/u/alice-cp",
                    "Solved 160",
                    "Easy 80",
                    "Medium 50",
                    "Hard 30",
                    "Contest Rating 1800",
                ]
            )
        )
        result = parse(png, "cp_image", "profile.png", "image/png")
        assert result["proposed_counts"] == {
            "easy": 80,
            "medium": 50,
            "hard": 30,
            "solved": 160,
            "rating": 1800,
        }
        assert result["suggestions"] == [
            {"source": "leetcode", "locator": "leetcode.com/u/alice-cp"}
        ]
        assert result["claim_tags"] == []
        assert result["claim_drafts"] == []

    @support.requires_ocr
    def test_codechef_counts(self):
        png = support.png_bytes(
            support.text_image(
                ["CodeChef", "Total Problems Solved: 250", "Rating: 1750"]
            )
        )
        result = parse(png, "cp_image", "profile.png", "image/png")
        assert result["proposed_counts"] == {"solved": 250, "rating": 1750}

    @support.requires_ocr
    def test_codeforces_has_no_counts_stream(self):
        png = support.png_bytes(
            support.text_image(
                ["Codeforces", "https://codeforces.com/profile/alice-cp", "Rating 1800"]
            )
        )
        result = parse(png, "cp_image", "profile.png", "image/png")
        assert "proposed_counts" not in result
        assert "counts_unsupported_source" in result["warnings"]
        assert result["suggestions"] == [
            {"source": "codeforces", "locator": "codeforces.com/profile/alice-cp"}
        ]

    @support.requires_ocr
    def test_inconsistent_breakdown_warns(self):
        png = support.png_bytes(
            support.text_image(
                ["LeetCode", "Solved 100", "Easy 80", "Medium 50", "Hard 30"]
            )
        )
        result = parse(png, "cp_image", "profile.png", "image/png")
        assert result["proposed_counts"] == {
            "easy": 80,
            "medium": 50,
            "hard": 30,
            "solved": 100,
        }
        assert "counts_inconsistent" in result["warnings"]

    @support.requires_ocr
    def test_unrecognized_platform_warns(self):
        png = support.png_bytes(support.text_image(["Some random screenshot"]))
        result = parse(png, "cp_image", "profile.png", "image/png")
        assert "proposed_counts" not in result
        assert "platform_unrecognized" in result["warnings"]

    @support.requires_ocr
    def test_platform_without_numbers_warns(self):
        png = support.png_bytes(support.text_image(["LeetCode profile page"]))
        result = parse(png, "cp_image", "profile.png", "image/png")
        assert "proposed_counts" not in result
        assert "counts_not_detected" in result["warnings"]

    def test_cp_without_ocr_tooling(self, monkeypatch):
        from app.collection import intake_ocr

        monkeypatch.setattr(intake_ocr, "ocr_available", lambda: False)
        monkeypatch.setattr(intake_ocr, "ocr_text", lambda *_: None)
        png = support.png_bytes(support.text_image(["LeetCode", "Solved 160"]))
        result = parse(png, "cp_image", "profile.png", "image/png")
        assert "proposed_counts" not in result
        assert "ocr_unavailable" in result["warnings"]

    @support.requires_ocr
    def test_cp_counts_do_not_turn_bare_domains_into_links(self):
        png = support.png_bytes(support.text_image(
            ["LeetCode", "leetcode.com/u/alice-cp", "Solved 160"]
        ))
        result = parse(png, "cp_image", "profile.png", "image/png")
        assert result["proposed_counts"] == {"solved": 160}
        assert not result["suggestions"]

    def test_cp_qr_suggestion(self):
        png = support.qr_png("https://leetcode.com/u/alice-cp")
        result = parse(png, "cp_image", "profile.png", "image/png")
        assert result["suggestions"] == [
            {"source": "leetcode", "locator": "leetcode.com/u/alice-cp"}
        ]
