import hashlib

import pytest
from flask import session
from sqlalchemy import text

from acksec.db import transaction
from acksec.sessions import end_all_sessions, end_session, rotate_session

COOKIE = "__Host-acksec_session"


@pytest.fixture
def client(app, db):
    @app.get("/t/store/<value>")
    def store(value):
        session["value"] = value
        return "ok"

    @app.get("/t/show")
    def show():
        return f"{session.get('value', '-')}|{session.customer_id}|{session.expired}"

    @app.get("/t/login/<int:customer_id>")
    def login(customer_id):
        rotate_session(customer_id=customer_id)
        return "ok"

    @app.get("/t/logout")
    def logout():
        end_session()
        return "ok"

    return app.test_client()


def cookie_value(client):
    cookie = client.get_cookie(COOKIE)
    return cookie.value if cookie else None


def rows(migrate_engine):
    with migrate_engine.connect() as conn:
        return conn.execute(text("SELECT * FROM session")).all()


def test_visitor_without_data_gets_no_session(client, migrate_engine):
    response = client.get("/")
    assert "Set-Cookie" not in response.headers
    assert rows(migrate_engine) == []


def test_cookie_has_all_security_attributes(client):
    header = client.get("/t/store/x").headers["Set-Cookie"]
    assert header.startswith(COOKIE + "=")
    for attribute in ("Secure", "HttpOnly", "SameSite=Strict", "Path=/"):
        assert attribute in header
    assert "Domain" not in header
    assert "Expires" not in header


def test_only_a_hash_of_the_token_is_stored(client, migrate_engine):
    client.get("/t/store/x")
    token = cookie_value(client)
    stored = rows(migrate_engine)
    assert len(stored) == 1
    assert stored[0].token_hash == hashlib.sha256(token.encode()).digest()
    assert token.encode() not in stored[0].token_hash


def test_data_survives_between_requests(client):
    client.get("/t/store/hello")
    assert client.get("/t/show").text == "hello|None|False"


def test_login_rotates_the_token(client, customer_id, migrate_engine):
    client.get("/t/store/before-login")
    before = cookie_value(client)

    client.get(f"/t/login/{customer_id}")
    after = cookie_value(client)

    assert after != before
    stored = rows(migrate_engine)
    assert len(stored) == 1
    assert stored[0].token_hash == hashlib.sha256(after.encode()).digest()
    assert stored[0].customer_id == customer_id
    assert client.get("/t/show").text == f"before-login|{customer_id}|False"


def test_old_token_does_not_work_after_rotation(client, customer_id):
    client.get("/t/store/x")
    old = cookie_value(client)
    client.get(f"/t/login/{customer_id}")

    client.set_cookie(COOKIE, old, domain="localhost")
    assert client.get("/t/show").text == "-|None|False"


def test_logout_deletes_row_and_cookie(client, customer_id, migrate_engine):
    client.get(f"/t/login/{customer_id}")
    response = client.get("/t/logout")
    assert rows(migrate_engine) == []
    assert cookie_value(client) is None
    assert "Max-Age=0" in response.headers["Set-Cookie"]


def test_idle_timeout_after_ten_minutes(client, migrate_engine):
    client.get("/t/store/x")
    with migrate_engine.begin() as conn:
        conn.execute(text("""
            UPDATE session SET created_at = created_at - INTERVAL 11 MINUTE,
                               last_seen_at = last_seen_at - INTERVAL 11 MINUTE
        """))
    assert client.get("/t/show").text == "-|None|True"
    assert rows(migrate_engine) == []
    assert cookie_value(client) is None


def test_absolute_timeout_after_two_hours_even_if_active(client, migrate_engine):
    client.get("/t/store/x")
    with migrate_engine.begin() as conn:
        conn.execute(text("UPDATE session SET created_at = created_at - INTERVAL 121 MINUTE"))
    assert client.get("/t/show").text == "-|None|True"
    assert rows(migrate_engine) == []


def test_activity_moves_last_seen(client, migrate_engine):
    client.get("/t/store/x")
    with migrate_engine.begin() as conn:
        conn.execute(text("""
            UPDATE session SET created_at = created_at - INTERVAL 5 MINUTE,
                               last_seen_at = last_seen_at - INTERVAL 5 MINUTE
        """))
    client.get("/t/show")
    stored = rows(migrate_engine)[0]
    assert stored.last_seen_at > stored.created_at


def test_unknown_token_starts_fresh(client):
    client.set_cookie(COOKIE, "made-up-token", domain="localhost")
    assert client.get("/t/show").text == "-|None|False"


def test_end_all_sessions_of_a_customer(app, client, customer_id, migrate_engine):
    for _ in range(3):
        other = app.test_client()
        other.get(f"/t/login/{customer_id}")
    assert len(rows(migrate_engine)) == 3

    with app.app_context():
        with transaction() as conn:
            end_all_sessions(conn, customer_id=customer_id)
    assert rows(migrate_engine) == []
