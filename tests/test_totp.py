import pyotp
import pytest
from cryptography.fernet import InvalidToken

from acksec import create_app
from acksec.totp import (check_code, current_step, decrypt_secret, encrypt_secret, grouped,
                         provisioning_uri, qr_svg)

SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
NOW = 1_800_000_000

def code_at(seconds):
    return pyotp.TOTP(SECRET).at(seconds)

def test_current_code_is_accepted():
    assert check_code(SECRET, code_at(NOW), now=NOW) == current_step(NOW)

def test_one_step_of_clock_drift_is_fine():
    assert check_code(SECRET, code_at(NOW - 30), now=NOW) == current_step(NOW) - 1
    assert check_code(SECRET, code_at(NOW + 30), now=NOW) == current_step(NOW) + 1

def test_older_code_is_refused():
    assert check_code(SECRET, code_at(NOW - 90), now=NOW) is None

def test_used_code_is_refused_the_second_time():
    step = check_code(SECRET, code_at(NOW), now=NOW)
    assert check_code(SECRET, code_at(NOW), last_step=step, now=NOW) is None
    assert check_code(SECRET, code_at(NOW + 30), last_step=step, now=NOW) == step + 1

@pytest.mark.parametrize("typed", ["", "12345", "1234567", "abcdef", "12 34 5"])
def test_malformed_codes_are_refused(typed):
    assert check_code(SECRET, typed, now=NOW) is None

def test_spaces_in_the_code_are_ignored():
    code = code_at(NOW)
    assert check_code(SECRET, f" {code[:3]} {code[3:]} ", now=NOW) == current_step(NOW)

def test_secret_is_encrypted_and_tamper_proof():
    app = create_app("testing")
    with app.app_context():
        token = encrypt_secret(SECRET)
        assert SECRET.encode() not in token
        assert decrypt_secret(token) == SECRET
        changed = token[:-5] + (b"A" if token[-5:-4] != b"A" else b"B") + token[-4:]
        with pytest.raises(InvalidToken):
            decrypt_secret(changed)

def test_other_key_cannot_decrypt():
    with create_app("testing").app_context():
        token = encrypt_secret(SECRET)
    with create_app("testing").app_context():
        with pytest.raises(InvalidToken):
            decrypt_secret(token)

def test_provisioning_uri_and_qr_code():
    uri = provisioning_uri(SECRET, "laura.meier@example.ch")
    assert uri.startswith("otpauth://totp/AckSec:laura.meier%40example.ch?")
    assert "issuer=AckSec" in uri
    svg = str(qr_svg(uri))
    assert svg.startswith("<svg")
    assert "<script" not in svg

def test_grouped_secret():
    assert grouped("ABCDEFGHIJKLMNOP") == "ABCD EFGH IJKL MNOP"
