"""Trust module tests: issuance, blind verification, presentations, negatives."""

import base64
import json
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from app.trust import (
    ClaimError,
    KeyConfigError,
    ProfileError,
    SignatureError,
    issue,
    public_jwk,
    verify,
    verify_presentation,
)
from app.trust.profile import ISSUER_ID
from jwcrypto import jwk, jws

VECTORS = Path(__file__).parent / "vectors"

AUDIENCE = "https://employer-a.example/application/alias-123"
NONCE = "one-time-nonce-0123456789abcdef"


def _now() -> int:
    return int(time.time())


def _payload(**overrides):
    now = _now()
    payload = {
        "iss": ISSUER_ID,
        "iat": now,
        "exp": now + 3600,
        "jti": "jti-test-001",
        "card_id": "card-test-001",
        "projection": {"skills": [{"name": "debugging", "score": 7}]},
    }
    payload.update(overrides)
    return payload


@pytest.fixture()
def issuer_key_file(tmp_path, monkeypatch):
    key_file = tmp_path / "issuer_ed25519.pem"
    monkeypatch.setenv("FIELD_MARK_KEY_FILE", str(key_file))
    return key_file


@pytest.fixture()
def holder():
    key = jwk.JWK.generate(kty="EC", crv="P-256")
    return key


@pytest.fixture()
def card(issuer_key_file, holder):
    issued = issue(
        payload=_payload(),
        identity={"name": "Ravi Kumar", "college": "IIT Delhi"},
        holder_jwk=json.loads(holder.export_public()),
    )
    return {
        "token": issued["token"],
        "disclosures": issued["disclosures"],
        "holder": holder,
        "holder_jwk": json.loads(holder.export_public()),
    }


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _recode(token: str, mutate) -> str:
    header, payload, signature = token.split(".")
    payload_json = json.loads(base64.urlsafe_b64decode(payload + "=="))
    mutate(payload_json)
    new_payload = _b64url(json.dumps(payload_json).encode())
    return f"{header}.{new_payload}.{signature}"


def _resign(payload: dict, key_file: Path, header: dict) -> str:
    """Sign crafted payloads with the real issuer key for precise negatives."""
    key = jwk.JWK.from_pem(key_file.read_bytes())
    protected = dict(header)
    token = jws.JWS(payload=json.dumps(payload).encode())
    token.add_signature(key, alg=protected["alg"], protected=json.dumps(protected))
    return token.serialize(compact=True)


def _holder_jwk_public(holder) -> dict:
    return {k: v for k, v in json.loads(holder.export_public()).items() if k in ("kty", "crv", "x", "y")}


def _kb_jwt(holder, aud: str, nonce: str, sd_hash: str, iat=None, alg="ES256", typ="kb+jwt", extra=None):
    payload = {"aud": aud, "nonce": nonce, "iat": iat if iat is not None else _now(), "sd_hash": sd_hash}
    if extra:
        payload.update(extra)
    token = jws.JWS(payload=json.dumps(payload).encode())
    token.add_signature(holder, alg=alg, protected=json.dumps({"alg": alg, "typ": typ}))
    return token.serialize(compact=True)


def _present(card, fields, aud=AUDIENCE, nonce=NONCE, signer=None, **kb_kwargs):
    token = card["token"]
    disclosures = [card["disclosures"][f] for f in fields]
    hash_input = "~".join([token, *disclosures, ""])
    sd_hash = _b64url(__import__("hashlib").sha256(hash_input.encode()).digest())
    kb = _kb_jwt(signer or card["holder"], aud, nonce, sd_hash, **kb_kwargs)
    return f"{token}~{'~'.join(disclosures)}~{kb}"


class TestIssuerKey:
    def test_public_jwk_shape(self, issuer_key_file):
        key = public_jwk()
        assert key["kty"] == "OKP"
        assert key["crv"] == "Ed25519"
        assert len(key["x"]) == 43
        assert key["kid"]
        assert issuer_key_file.exists()

    def test_key_is_persistent(self, issuer_key_file):
        first = public_jwk()
        second = public_jwk()
        assert first == second

    def test_key_file_permissions(self, issuer_key_file):
        public_jwk()
        assert issuer_key_file.stat().st_mode & 0o777 == 0o600

    def test_missing_env_var(self, monkeypatch):
        monkeypatch.delenv("FIELD_MARK_KEY_FILE", raising=False)
        with pytest.raises(KeyConfigError):
            public_jwk()

    def test_wrong_key_type_rejected(self, tmp_path, monkeypatch):
        bad = tmp_path / "bad.pem"
        bad.write_bytes(jwk.JWK.generate(kty="EC", crv="P-256").export_to_pem(private_key=True, password=None))
        monkeypatch.setenv("FIELD_MARK_KEY_FILE", str(bad))
        with pytest.raises(KeyConfigError):
            public_jwk()


class TestIssue:
    def test_issue_shape(self, card):
        token = card["token"]
        assert len(token.split(".")) == 3
        assert set(card["disclosures"]) == {"name", "college"}
        header = json.loads(base64.urlsafe_b64decode(token.split(".")[0] + "=="))
        assert header["alg"] == "EdDSA"
        assert header["typ"] == "sd-jwt"
        assert header["kid"]
        payload = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
        assert payload["iss"] == "fieldmark"
        assert payload["cnf"]["jwk"]["x"] == card["holder_jwk"]["x"]
        assert "_sd" in payload and len(payload["_sd"]) == 2
        assert payload["_sd_alg"] == "sha-256"
        assert "name" not in payload and "college" not in payload

    def test_identity_never_in_plaintext(self, card):
        token = card["token"]
        assert "Ravi" not in token
        assert "Delhi" not in token
        assert b"Ravi" not in base64.urlsafe_b64decode(token.split(".")[1] + "==")

    def test_disclosures_decode_to_private_fields(self, card):
        name_disclosure = json.loads(base64.urlsafe_b64decode(card["disclosures"]["name"] + "=="))
        assert name_disclosure[1] == "name"
        assert name_disclosure[2] == "Ravi Kumar"

    def test_rejects_expired_payload(self, issuer_key_file, holder):
        with pytest.raises(ClaimError):
            issue(_payload(exp=_now() - 1), {"name": "Ravi"}, _holder_jwk_public(holder))

    def test_rejects_future_iat(self, issuer_key_file, holder):
        with pytest.raises(ClaimError):
            issue(_payload(iat=_now() + 3600), {"name": "Ravi"}, _holder_jwk_public(holder))

    def test_rejects_wrong_iss(self, issuer_key_file, holder):
        with pytest.raises(ClaimError):
            issue(_payload(iss="someone-else"), {"name": "Ravi"}, _holder_jwk_public(holder))

    def test_rejects_private_holder_jwk(self, issuer_key_file, holder):
        with pytest.raises(ClaimError):
            issue(_payload(), {"name": "Ravi"}, json.loads(holder.export_private()))

    def test_rejects_empty_identity(self, issuer_key_file, holder):
        with pytest.raises(ClaimError):
            issue(_payload(), {}, _holder_jwk_public(holder))

    def test_rejects_reserved_identity_field(self, issuer_key_file, holder):
        with pytest.raises(ClaimError):
            issue(_payload(), {"_sd": "x"}, _holder_jwk_public(holder))


class TestVerify:
    def test_roundtrip(self, card):
        payload = verify(card["token"])
        assert payload["card_id"] == "card-test-001"
        assert payload["jti"] == "jti-test-001"
        assert payload["projection"]["skills"][0]["score"] == 7

    def test_rejects_tampered_payload(self, card):
        bad = _recode(card["token"], lambda p: p["projection"]["skills"][0].update(score=1))
        with pytest.raises(SignatureError):
            verify(bad)

    def test_rejects_tampered_header(self, card):
        header, payload, signature = card["token"].split(".")
        header_json = json.loads(base64.urlsafe_b64decode(header + "=="))
        header_json["kid"] = "other-kid"
        bad = f"{_b64url(json.dumps(header_json).encode())}.{payload}.{signature}"
        with pytest.raises(SignatureError):
            verify(bad)

    def test_rejects_unknown_kid(self, card, tmp_path, monkeypatch):
        other = tmp_path / "other.pem"
        monkeypatch.setenv("FIELD_MARK_KEY_FILE", str(other))
        with pytest.raises(SignatureError):
            verify(card["token"])

    def test_rejects_wrong_alg(self, card):
        header, payload, signature = card["token"].split(".")
        header_json = json.loads(base64.urlsafe_b64decode(header + "=="))
        header_json["alg"] = "ES256"
        bad = f"{_b64url(json.dumps(header_json).encode())}.{payload}.{signature}"
        with pytest.raises(ProfileError):
            verify(bad)

    def test_rejects_alg_none(self, card):
        header, payload, _ = card["token"].split(".")
        header_json = json.loads(base64.urlsafe_b64decode(header + "=="))
        header_json["alg"] = "none"
        bad = f"{_b64url(json.dumps(header_json).encode())}.{payload}."
        with pytest.raises((ProfileError, ClaimError)):
            verify(bad)

    def test_rejects_expired(self, issuer_key_file, card):
        with (
            patch("app.trust.verifier.time.time", return_value=_now() + 7200),
            pytest.raises(ClaimError),
        ):
            verify(card["token"])

    def test_rejects_future_dated(self, issuer_key_file, card):
        with (
            patch("app.trust.verifier.time.time", return_value=_now() - 7200),
            pytest.raises(ClaimError),
        ):
            verify(card["token"])

    def test_rejects_duplicate_claims(self, issuer_key_file, card):
        header = json.loads(base64.urlsafe_b64decode(card["token"].split(".")[0] + "=="))
        raw_payload = base64.urlsafe_b64decode(card["token"].split(".")[1] + "==").decode()
        payload_bytes = raw_payload.replace(
            '"jti": "jti-test-001"', '"jti": "jti-test-001", "jti": "jti-test-002"'
        ).encode()
        key = jwk.JWK.from_pem(issuer_key_file.read_bytes())
        token = jws.JWS(payload=payload_bytes)
        token.add_signature(key, alg=header["alg"], protected=json.dumps(header))
        with pytest.raises(ClaimError):
            verify(token.serialize(compact=True))

    def test_rejects_missing_member(self, issuer_key_file, card):
        header = json.loads(base64.urlsafe_b64decode(card["token"].split(".")[0] + "=="))
        payload = json.loads(base64.urlsafe_b64decode(card["token"].split(".")[1] + "=="))
        del payload["card_id"]
        bad = _resign(payload, issuer_key_file, header)
        with pytest.raises(ClaimError):
            verify(bad)

    def test_rejects_wrong_sd_alg(self, issuer_key_file, card):
        header = json.loads(base64.urlsafe_b64decode(card["token"].split(".")[0] + "=="))
        payload = json.loads(base64.urlsafe_b64decode(card["token"].split(".")[1] + "=="))
        payload["_sd_alg"] = "sha-512"
        bad = _resign(payload, issuer_key_file, header)
        with pytest.raises(ProfileError):
            verify(bad)

    def test_rejects_crit_header(self, card):
        header, payload, signature = card["token"].split(".")
        header_json = json.loads(base64.urlsafe_b64decode(header + "=="))
        header_json["crit"] = ["exp"]
        bad = f"{_b64url(json.dumps(header_json).encode())}.{payload}.{signature}"
        with pytest.raises(ProfileError):
            verify(bad)

    def test_rejects_presentation_as_token(self, card):
        presentation = _present(card, ["name"])
        with pytest.raises(ClaimError):
            verify(presentation)

    def test_rejects_duplicate_sd_digest(self, issuer_key_file, card):
        header = json.loads(base64.urlsafe_b64decode(card["token"].split(".")[0] + "=="))
        payload = json.loads(base64.urlsafe_b64decode(card["token"].split(".")[1] + "=="))
        payload["_sd"].append(payload["_sd"][0])
        bad = _resign(payload, issuer_key_file, header)
        with pytest.raises(ClaimError):
            verify(bad)


class TestVerifyPresentation:
    def test_happy_path_discloses_only_selected(self, card):
        presentation = _present(card, ["name"])
        fields = verify_presentation(presentation, card["token"], AUDIENCE, NONCE)
        assert fields == {"name": "Ravi Kumar"}

    def test_multiple_fields(self, card):
        presentation = _present(card, ["name", "college"])
        fields = verify_presentation(presentation, card["token"], AUDIENCE, NONCE)
        assert fields == {"name": "Ravi Kumar", "college": "IIT Delhi"}

    def test_wrong_audience(self, card):
        presentation = _present(card, ["name"])
        with pytest.raises(ClaimError):
            verify_presentation(presentation, card["token"], "https://employer-b.example/x", NONCE)

    def test_wrong_nonce(self, card):
        presentation = _present(card, ["name"])
        with pytest.raises(ClaimError):
            verify_presentation(presentation, card["token"], AUDIENCE, "different-nonce")

    def test_stale_kb_iat(self, card):
        presentation = _present(card, ["name"], iat=_now() - 600)
        with pytest.raises(ClaimError):
            verify_presentation(presentation, card["token"], AUDIENCE, NONCE)

    def test_future_kb_iat(self, card):
        presentation = _present(card, ["name"], iat=_now() + 600)
        with pytest.raises(ClaimError):
            verify_presentation(presentation, card["token"], AUDIENCE, NONCE)

    def test_unbound_holder_rejected(self, card):
        other = jwk.JWK.generate(kty="EC", crv="P-256")
        presentation = _present(card, ["name"], signer=other)
        with pytest.raises(SignatureError):
            verify_presentation(presentation, card["token"], AUDIENCE, NONCE)

    def test_foreign_disclosure_rejected(self, card):
        foreign = _b64url(json.dumps(["saltsaltsalt", "email", "x@y.example"]).encode())
        token = card["token"]
        hash_input = f"{token}~{foreign}~"
        sd_hash = _b64url(__import__("hashlib").sha256(hash_input.encode()).digest())
        kb = _kb_jwt(card["holder"], AUDIENCE, NONCE, sd_hash)
        presentation = f"{token}~{foreign}~{kb}"
        with pytest.raises(ClaimError):
            verify_presentation(presentation, token, AUDIENCE, NONCE)

    def test_duplicate_disclosure_rejected(self, card):
        disclosure = card["disclosures"]["name"]
        token = card["token"]
        hash_input = f"{token}~{disclosure}~{disclosure}~"
        sd_hash = _b64url(__import__("hashlib").sha256(hash_input.encode()).digest())
        kb = _kb_jwt(card["holder"], AUDIENCE, NONCE, sd_hash)
        presentation = f"{token}~{disclosure}~{disclosure}~{kb}"
        with pytest.raises(ClaimError):
            verify_presentation(presentation, token, AUDIENCE, NONCE)

    def test_tampered_disclosure_rejected(self, card):
        presentation = _present(card, ["name"])
        parts = presentation.split("~")
        disclosure = bytearray(base64.urlsafe_b64decode(parts[1] + "=="))
        disclosure[8] ^= 1
        parts[1] = _b64url(bytes(disclosure))
        with pytest.raises(ClaimError):
            verify_presentation("~".join(parts), card["token"], AUDIENCE, NONCE)

    def test_altered_sd_hash_rejected(self, card):
        presentation = _present(card, ["name"])
        parts = presentation.split("~")
        kb = json.loads(base64.urlsafe_b64decode(parts[-1].split(".")[1] + "=="))
        kb["sd_hash"] = _b64url(b"0" * 32)
        new_payload = _b64url(json.dumps(kb).encode())
        parts[-1] = f"{parts[-1].split('.')[0]}.{new_payload}.{parts[-1].split('.')[2]}"
        with pytest.raises(ClaimError):
            verify_presentation("~".join(parts), card["token"], AUDIENCE, NONCE)

    def test_token_mismatch_rejected(self, card, issuer_key_file, holder):
        other = issue(
            _payload(card_id="card-test-002", jti="jti-test-002"),
            {"name": "Someone Else"},
            _holder_jwk_public(holder),
        )
        presentation = _present(card, ["name"])
        with pytest.raises(ClaimError):
            verify_presentation(presentation, other["token"], AUDIENCE, NONCE)

    def test_wrong_kb_alg_rejected(self, card):
        signer = jwk.JWK.generate(kty="EC", crv="P-384")
        presentation = _present(card, ["name"], signer=signer, alg="ES384")
        with pytest.raises(ProfileError):
            verify_presentation(presentation, card["token"], AUDIENCE, NONCE)

    def test_wrong_kb_typ_rejected(self, card):
        presentation = _present(card, ["name"], typ="jwt")
        with pytest.raises(ProfileError):
            verify_presentation(presentation, card["token"], AUDIENCE, NONCE)

    def test_missing_kb_rejected(self, card):
        with pytest.raises(ClaimError):
            verify_presentation(f'{card["token"]}~{card["disclosures"]["name"]}', card["token"], AUDIENCE, NONCE)

    def test_missing_disclosures_rejected(self, card):
        hash_input = f"{card['token']}~"
        sd_hash = _b64url(__import__("hashlib").sha256(hash_input.encode()).digest())
        kb = _kb_jwt(card["holder"], AUDIENCE, NONCE, sd_hash)
        with pytest.raises(ClaimError):
            verify_presentation(f"{card['token']}~{kb}", card["token"], AUDIENCE, NONCE)


class TestStaticVector:
    """Cross-implementation proof: a presentation built by jose/WebCrypto verifies here."""

    @pytest.fixture()
    def vector(self):
        return json.loads((VECTORS / "trust_v1.json").read_text())

    def test_vector_token_verifies(self, tmp_path, monkeypatch, vector):
        key_file = tmp_path / "vector_issuer.pem"
        key_file.write_text(vector["issuer_private_pem"])
        monkeypatch.setenv("FIELD_MARK_KEY_FILE", str(key_file))
        with patch("app.trust.verifier.time.time", return_value=vector["iat"] + 60):
            payload = verify(vector["token"])
        assert payload["card_id"] == "card-vector-001"
        assert payload["projection"]["synthetic"] is True
        assert "name" not in payload and "college" not in payload

    def test_vector_presentation_verifies(self, tmp_path, monkeypatch, vector):
        key_file = tmp_path / "vector_issuer.pem"
        key_file.write_text(vector["issuer_private_pem"])
        monkeypatch.setenv("FIELD_MARK_KEY_FILE", str(key_file))
        with patch("app.trust.verifier.time.time", return_value=vector["iat"] + 60):
            fields = verify_presentation(
                vector["presentation"], vector["token"], vector["audience"], vector["nonce"]
            )
        assert fields == {"name": "Ravi Kumar"}

    def test_vector_presentation_rejects_wrong_audience(self, tmp_path, monkeypatch, vector):
        key_file = tmp_path / "vector_issuer.pem"
        key_file.write_text(vector["issuer_private_pem"])
        monkeypatch.setenv("FIELD_MARK_KEY_FILE", str(key_file))
        with (
            patch("app.trust.verifier.time.time", return_value=vector["iat"] + 60),
            pytest.raises(ClaimError),
        ):
            verify_presentation(vector["presentation"], vector["token"], "https://evil.example", vector["nonce"])

    def test_vector_presentation_rejects_tampered_token(self, tmp_path, monkeypatch, vector):
        key_file = tmp_path / "vector_issuer.pem"
        key_file.write_text(vector["issuer_private_pem"])
        monkeypatch.setenv("FIELD_MARK_KEY_FILE", str(key_file))
        header, payload, signature = vector["token"].split(".")
        payload_bytes = bytearray(base64.urlsafe_b64decode(payload + "=="))
        payload_bytes[10] ^= 1
        tampered = f"{header}.{_b64url(bytes(payload_bytes))}.{signature}"
        with (
            patch("app.trust.verifier.time.time", return_value=vector["iat"] + 60),
            pytest.raises(SignatureError),
        ):
            verify(tampered)

    def test_vector_shape(self, vector):
        parts = vector["presentation"].split("~")
        assert parts[0] == vector["token"]
        assert len(parts) == 3
        kb_header = json.loads(base64.urlsafe_b64decode(parts[2].split(".")[0] + "=="))
        assert kb_header["alg"] == "ES256"
        assert kb_header["typ"] == "kb+jwt"
        assert vector["issuer_jwk"]["kty"] == "OKP"
        assert vector["issuer_jwk"]["crv"] == "Ed25519"


def test_fixture_blind_card_without_identity(issuer_key_file, holder):
    payload = _payload(iss="fieldmark-demo", fields=[])
    issued = issue(payload, {}, holder.export_public(as_dict=True), issuer="fieldmark-demo")
    assert issued["disclosures"] == {}
    assert verify(issued["token"], issuer="fieldmark-demo")["projection"] == payload["projection"]
    with pytest.raises(ClaimError):
        verify(issued["token"])
