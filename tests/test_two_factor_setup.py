import json
import re
import time

import pyotp
from sqlalchemy import text

from acksec.customers import enable_totp
from acksec.db import transaction
from acksec.passwords import verify_password
from conftest import csrf_token_from


def secret_on_page(page):
    return re.search(r'<p class="secret">([A-Z2-7 ]+)</p>', page).group(1).replace(" ", "")

def post_code(client, code):
    token = csrf_token_from(client.get("/2fa/einrichten").text)
    return client.post("/2fa/einrichten", data={"csrf_token": token, "code": code})

def customer_row(migrate_engine):
    with migrate_engine.connect() as conn:
        return conn.execute(text("SELECT id, totp_secret, totp_last_step FROM customer")).one()

def session_rows(migrate_engine):
    with migrate_engine.connect() as conn:
        return conn.execute(text("SELECT customer_id, data FROM session")).all()

def test_setup_page_shows_qr_and_key_and_is_not_cached(registered_client):
    response = registered_client.get("/2fa/einrichten")
    assert response.status_code == 200
    assert "<svg" in response.text
    assert len(secret_on_page(response.text)) == 32
    assert response.headers["Cache-Control"] == "no-store"

def test_key_comes_before_the_code_field(registered_client):
    page = registered_client.get("/2fa/einrichten").text
    secret = secret_on_page(page)
    assert page.index('class="secret"') < page.index('name="code"')
    link = re.search(r'href="(otpauth://[^"]+)"', page).group(1)
    assert f"secret={secret}" in link.replace("&amp;", "&")

def test_same_secret_until_setup_is_done(registered_client):
    first = secret_on_page(registered_client.get("/2fa/einrichten").text)
    second = secret_on_page(registered_client.get("/2fa/einrichten").text)
    assert first == second

def test_pending_secret_is_not_readable_in_the_session_table(registered_client, migrate_engine):
    secret = secret_on_page(registered_client.get("/2fa/einrichten").text)
    [row] = session_rows(migrate_engine)
    assert secret not in row.data
    assert "pending_totp_secret" in json.loads(row.data)

def test_successful_setup(app, registered_client, migrate_engine):
    secret = secret_on_page(registered_client.get("/2fa/einrichten").text)
    response = post_code(registered_client, pyotp.TOTP(secret).now())

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    codes = re.findall(r"<li>([2-9A-Z]{5}-[2-9A-Z]{5})</li>", response.text)
    assert len(codes) == 10 and len(set(codes)) == 10

    customer = customer_row(migrate_engine)
    assert customer.totp_secret is not None
    assert secret.encode() not in customer.totp_secret
    with app.app_context():
        from acksec.totp import decrypt_secret
        assert decrypt_secret(customer.totp_secret) == secret
    assert customer.totp_last_step is not None

    with migrate_engine.connect() as conn:
        hashes = [row.code_hash for row in conn.execute(text("SELECT code_hash FROM recovery_code"))]
        actions = [row.action for row in conn.execute(text("SELECT action FROM audit_log ORDER BY id"))]
    assert len(hashes) == 10
    assert all(h.startswith("$argon2id$") for h in hashes)
    assert any(verify_password(h, codes[0]) for h in hashes)
    assert actions[-1] == "two_factor_enabled"

def test_successful_setup_logs_in_with_a_new_session(registered_client, migrate_engine):
    secret = secret_on_page(registered_client.get("/2fa/einrichten").text)
    before = registered_client.get_cookie("__Host-acksec_session").value
    post_code(registered_client, pyotp.TOTP(secret).now())
    after = registered_client.get_cookie("__Host-acksec_session").value

    assert after != before
    [row] = session_rows(migrate_engine)
    assert row.customer_id == customer_row(migrate_engine).id
    data = json.loads(row.data)
    for leftover in ("pending_2fa_customer_id", "pending_totp_secret", "totp_setup_attempts"):
        assert leftover not in data

def test_codes_are_shown_only_once(registered_client):
    secret = secret_on_page(registered_client.get("/2fa/einrichten").text)
    post_code(registered_client, pyotp.TOTP(secret).now())
    # setup is done, the page doesn't exist for this customer anymore
    assert registered_client.get("/2fa/einrichten").status_code == 302

def test_wrong_code_keeps_the_same_qr_code(registered_client, migrate_engine):
    secret = secret_on_page(registered_client.get("/2fa/einrichten").text)
    wrong = "000000" if pyotp.TOTP(secret).now() != "000000" else "111111"
    response = post_code(registered_client, wrong)
    assert "Der Code stimmt nicht" in response.text
    assert secret_on_page(response.text) == secret
    assert customer_row(migrate_engine).totp_secret is None

def test_expired_code_is_refused(registered_client, migrate_engine):
    secret = secret_on_page(registered_client.get("/2fa/einrichten").text)
    old = pyotp.TOTP(secret).at(time.time() - 90)
    if old in {pyotp.TOTP(secret).at(time.time() + d) for d in (-30, 0, 30)}:
        return
    response = post_code(registered_client, old)
    assert "Der Code stimmt nicht" in response.text
    assert customer_row(migrate_engine).totp_secret is None

def test_code_typed_with_a_space_works(registered_client, migrate_engine):
    secret = secret_on_page(registered_client.get("/2fa/einrichten").text)
    code = pyotp.TOTP(secret).now()
    response = post_code(registered_client, f"{code[:3]} {code[3:]}")
    assert "Recovery-Codes" in response.text
    assert customer_row(migrate_engine).totp_secret is not None

def test_empty_code_is_not_counted_as_attempt(registered_client):
    response = post_code(registered_client, "   ")
    assert "Bitte den Code aus der App eingeben." in response.text
    assert "Der Code stimmt nicht" not in response.text

def test_five_wrong_codes_end_the_setup(registered_client, migrate_engine):
    secret = secret_on_page(registered_client.get("/2fa/einrichten").text)
    wrong = "000000" if pyotp.TOTP(secret).now() != "000000" else "111111"
    for _ in range(4):
        assert "Der Code stimmt nicht" in post_code(registered_client, wrong).text
    response = post_code(registered_client, wrong)
    assert "Einrichtung abgebrochen" in response.text
    assert session_rows(migrate_engine) == []
    assert customer_row(migrate_engine).totp_secret is None

def test_setup_cannot_overwrite_existing_2fa(registered_client, migrate_engine):
    page = registered_client.get("/2fa/einrichten").text
    secret, token = secret_on_page(page), csrf_token_from(page)
    with migrate_engine.begin() as conn:
        conn.execute(text("UPDATE customer SET totp_secret = 'already-set'"))
    response = registered_client.post("/2fa/einrichten",
                                      data={"csrf_token": token, "code": pyotp.TOTP(secret).now()})
    assert response.status_code == 302
    assert customer_row(migrate_engine).totp_secret == b"already-set"

def test_enable_totp_only_works_once(app, customer_id):
    with app.app_context():
        with transaction() as conn:
            assert enable_totp(conn, customer_id, b"first", 1) is True
            assert enable_totp(conn, customer_id, b"second", 2) is False
            stored = conn.execute(text("SELECT totp_secret FROM customer WHERE id = :id"),
                                  {"id": customer_id}).scalar()
    assert stored == b"first"
