import re
from datetime import date

import pytest
from sqlalchemy import text

from acksec.passwords import verify_password
from acksec.validation import age_on, birth_date_problem, normalize_phone

PASSWORD = "ein langer satz als passwort"


def form_token(client):
    page = client.get("/registrieren").text
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', page).group(1)


def valid_form(token, **changes):
    data = {
        "csrf_token": token,
        "first_name": "Laura",
        "last_name": "Meier",
        "birth_date": "1990-04-12",
        "street": "Rämistrasse 56",
        "zip_code": "8001",
        "city": "Zürich",
        "phone": "079 123 45 67",
        "email": "  Laura.Meier@Example.CH ",
        "password": PASSWORD,
        "password_repeat": PASSWORD,
    }
    data.update(changes)
    return data


@pytest.fixture
def client(app, db):
    return app.test_client()


def stored_customers(migrate_engine):
    with migrate_engine.connect() as conn:
        return conn.execute(text("SELECT * FROM customer")).all()


def test_form_page(client):
    page = client.get("/registrieren")
    assert page.status_code == 200
    assert 'name="csrf_token"' in page.text
    assert 'autocomplete="new-password"' in page.text


def test_successful_registration(client, migrate_engine):
    response = client.post("/registrieren", data=valid_form(form_token(client)))
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/2fa/einrichten")

    [customer] = stored_customers(migrate_engine)
    assert customer.email == "laura.meier@example.ch"
    assert customer.phone == "+41791234567"
    assert customer.street == "Rämistrasse 56"
    assert customer.password_hash.startswith("$argon2id$")
    assert verify_password(customer.password_hash, PASSWORD)
    assert customer.totp_secret is None

    with migrate_engine.connect() as conn:
        audit = conn.execute(text("SELECT action, actor_customer_id FROM audit_log ORDER BY id")).all()
    assert [(row.action, row.actor_customer_id) for row in audit] == [
        ("customer_registered", customer.id),
        ("account_opened", customer.id),
    ]


def test_registration_rotates_the_session_but_does_not_log_in(client, migrate_engine):
    token = form_token(client)
    before = client.get_cookie("__Host-acksec_session").value
    client.post("/registrieren", data=valid_form(token))
    after = client.get_cookie("__Host-acksec_session").value
    assert after != before

    [customer] = stored_customers(migrate_engine)
    with migrate_engine.connect() as conn:
        session_row = conn.execute(text("SELECT customer_id, data FROM session")).one()
    assert session_row.customer_id is None
    assert f'"pending_2fa_customer_id": {customer.id}' in session_row.data
    assert client.get("/2fa/einrichten").status_code == 200


def test_duplicate_email_is_refused(client, migrate_engine):
    client.post("/registrieren", data=valid_form(form_token(client)))
    other = client.application.test_client()
    response = other.post("/registrieren", data=valid_form(form_token(other), email="LAURA.MEIER@example.ch"))
    assert response.status_code == 200
    assert "schon einen Zugang" in response.text
    assert len(stored_customers(migrate_engine)) == 1


@pytest.mark.parametrize("changes, message", [
    ({"first_name": "   "}, "Bitte ausfüllen."),
    ({"city": " "}, "Bitte ausfüllen."),
    ({"birth_date": ""}, "gültiges Datum"),
    ({"birth_date": "12.04.1990"}, "gültiges Datum"),
    ({"birth_date": "2015-01-01"}, "mindestens 18"),
    ({"birth_date": "2099-01-01"}, "Zukunft"),
    ({"zip_code": "0800"}, "vier Ziffern"),
    ({"zip_code": "D-80331"}, "vier Ziffern"),
    ({"phone": "+49 30 1234567"}, "Schweizer Telefonnummer"),
    ({"phone": "123"}, "Schweizer Telefonnummer"),
    ({"email": "laura.example.ch"}, "gültige E-Mail"),
    ({"password": "kurz", "password_repeat": "kurz"}, "mindestens 12"),
    ({"password": "qwerty123456", "password_repeat": "qwerty123456"}, "zu verbreitet"),
    ({"password_repeat": PASSWORD + "x"}, "stimmen nicht überein"),
])
def test_invalid_input_is_shown_and_nothing_stored(client, migrate_engine, changes, message):
    response = client.post("/registrieren", data=valid_form(form_token(client), **changes))
    assert response.status_code == 200
    assert message in response.text
    assert stored_customers(migrate_engine) == []


def test_password_is_never_sent_back(client):
    response = client.post("/registrieren", data=valid_form(form_token(client), zip_code="0800"))
    assert PASSWORD not in response.text
    assert 'value="Rämistrasse 56"' in response.text


def test_post_without_csrf_token_is_refused(client, migrate_engine):
    data = valid_form("")
    del data["csrf_token"]
    response = client.post("/registrieren", data=data)
    assert response.status_code == 400
    assert stored_customers(migrate_engine) == []


def test_2fa_setup_needs_a_registration(client):
    response = client.get("/2fa/einrichten")
    assert response.status_code == 302


@pytest.mark.parametrize("changes", [
    {"first_name": "a" * 101},
    {"last_name": "a" * 101},
    {"street": "a" * 151},
    {"city": "a" * 101},
    {"email": "a" * 250 + "@x.ch"},
])
def test_too_long_input_is_refused_before_the_db(client, migrate_engine, changes):
    response = client.post("/registrieren", data=valid_form(form_token(client), **changes))
    assert response.status_code == 200
    assert stored_customers(migrate_engine) == []


def test_longest_allowed_input_fits_into_the_db(client, migrate_engine):
    long_email = "a" * 240 + "@example.ch"
    response = client.post("/registrieren", data=valid_form(
        form_token(client), first_name="a" * 100, last_name="b" * 100,
        street="c" * 150, city="d" * 100, email=long_email))
    assert response.status_code == 302
    [customer] = stored_customers(migrate_engine)
    assert customer.email == long_email and len(customer.street) == 150


def test_names_with_umlauts_hyphens_and_apostrophes(client, migrate_engine):
    response = client.post("/registrieren", data=valid_form(
        form_token(client), first_name="Zoë-Anne", last_name="D'Agostino-Müller", city="Genève"))
    assert response.status_code == 302
    [customer] = stored_customers(migrate_engine)
    assert (customer.first_name, customer.last_name, customer.city) == ("Zoë-Anne", "D'Agostino-Müller", "Genève")


def test_birth_date_before_1900_is_refused(client, migrate_engine):
    response = client.post("/registrieren", data=valid_form(form_token(client), birth_date="1899-12-31"))
    assert "Bitte prüfen Sie das Geburtsdatum" in response.text
    assert stored_customers(migrate_engine) == []


def test_password_same_as_email_is_refused(client, migrate_engine):
    email = "laura.meier@example.ch"
    response = client.post("/registrieren", data=valid_form(
        form_token(client), email=email, password=email, password_repeat=email))
    assert response.status_code == 200
    assert stored_customers(migrate_engine) == []


def test_html_in_a_field_is_shown_as_text(client):
    response = client.post("/registrieren", data=valid_form(
        form_token(client), first_name='<script>alert(1)</script>', zip_code="0800"))
    assert "<script>alert(1)</script>" not in response.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in response.text


def test_empty_form_shows_every_missing_field(client, migrate_engine):
    response = client.post("/registrieren", data={"csrf_token": form_token(client)})
    assert response.status_code == 200
    assert response.text.count("Bitte ausfüllen.") >= 8
    assert stored_customers(migrate_engine) == []


def test_huge_request_is_refused_cleanly(client, migrate_engine):
    response = client.post("/registrieren", data=valid_form(form_token(client), street="a" * 100_000))
    assert response.status_code == 413
    assert "Anfrage zu gross" in response.text
    assert stored_customers(migrate_engine) == []


def test_closed_browser_after_registration(client, migrate_engine):
    client.post("/registrieren", data=valid_form(form_token(client)))
    new_browser = client.application.test_client()
    assert new_browser.get("/2fa/einrichten").status_code == 302
    [customer] = stored_customers(migrate_engine)
    assert customer.totp_secret is None


@pytest.mark.parametrize("typed, stored", [
    ("079 123 45 67", "+41791234567"),
    ("0791234567", "+41791234567"),
    ("+41 79 123 45 67", "+41791234567"),
    ("0041 79 123 45 67", "+41791234567"),
    ("079-123-45-67", "+41791234567"),
    ("(079) 123.45.67", "+41791234567"),
    ("+49 30 1234567", None),
    ("079 123 45 6", None),
    ("", None),
])
def test_phone_normalization(typed, stored):
    assert normalize_phone(typed) == stored


def test_eighteenth_birthday_counts():
    today = date(2026, 11, 23)
    assert age_on(date(2008, 11, 23), today) == 18
    assert age_on(date(2008, 11, 24), today) == 17
    assert birth_date_problem(date(2008, 11, 23), today) is None
    assert "mindestens 18" in birth_date_problem(date(2008, 11, 24), today)


def test_leap_day_birthday():
    assert age_on(date(2008, 2, 29), date(2026, 2, 28)) == 17
    assert age_on(date(2008, 2, 29), date(2026, 3, 1)) == 18
