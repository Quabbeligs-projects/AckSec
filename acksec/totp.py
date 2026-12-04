import base64
import hmac
import secrets
import time

import pyotp
import segno
from cryptography.fernet import Fernet, InvalidToken
from flask import current_app
from markupsafe import Markup
from sqlalchemy import text

from acksec.passwords import hash_password

ISSUER = "AckSec"
STEP_SECONDS = 30
ALLOWED_DRIFT_STEPS = 1

RECOVERY_CODE_COUNT = 10
RECOVERY_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def _fernet():
    return Fernet(base64.urlsafe_b64encode(current_app.config["TOTP_ENCRYPTION_KEY"]))

def encrypt_secret(secret):
    return _fernet().encrypt(secret.encode())

def decrypt_secret(token):
    return _fernet().decrypt(bytes(token)).decode()

def new_secret():
    return pyotp.random_base32()

def current_step(now=None):
    return int((now if now is not None else time.time()) // STEP_SECONDS)

def check_code(secret, code, last_step=None, now=None):
    code = "".join(code.split())
    if len(code) != 6 or not code.isdigit():
        return None
    totp = pyotp.TOTP(secret)
    step = current_step(now)
    for candidate in range(step - ALLOWED_DRIFT_STEPS, step + ALLOWED_DRIFT_STEPS + 1):
        if last_step is not None and candidate <= last_step:
            continue
        if hmac.compare_digest(totp.at(candidate * STEP_SECONDS), code):
            return candidate
    return None

def provisioning_uri(secret, email):
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER)


def qr_svg(uri):
    svg = segno.make(uri, error="m").svg_inline(scale=5, dark="#1b222c", omitsize=False)
    return Markup(svg)


def grouped(secret):
    return " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))

def new_recovery_codes(conn, customer_id):
    codes = []
    for _ in range(RECOVERY_CODE_COUNT):
        raw = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    conn.execute(text("DELETE FROM recovery_code WHERE customer_id = :id"), {"id": customer_id})
    for code in codes:
        conn.execute(text("INSERT INTO recovery_code (customer_id, code_hash) VALUES (:id, :hash)"),
                     {"id": customer_id, "hash": hash_password(code)})
    return codes