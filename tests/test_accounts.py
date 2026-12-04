import re

import pytest
from sqlalchemy import text

from acksec import accounts
from acksec.accounts import iban_is_valid, make_iban, normalize_iban, open_account


def test_cash_account_iban_matches_the_migration():
    assert make_iban(1) == "CH4299999000000000001"


@pytest.mark.parametrize("number", [0, 1, 101, 999_999_999_999, 123_456_789_012])
def test_generated_ibans_are_valid(number):
    iban = make_iban(number)
    assert len(iban) == 21
    assert iban.startswith("CH") and iban[4:9] == "99999"
    assert iban_is_valid(iban)


def test_official_swiss_example_iban():
    assert iban_is_valid("CH9300762011623852957")


@pytest.mark.parametrize("iban", [
    "CH9300762011623852958",
    "CH3900762011623852957",
    "DE89370400440532013000",
    "CH93007620116238529",
    "",
    "CH93 0076 2011 6238 5295 7",
])
def test_invalid_ibans(iban):
    assert not iban_is_valid(iban)


def test_normalize_iban():
    assert normalize_iban(" ch93 0076 2011 6238 5295 7 ") == "CH9300762011623852957"
    assert iban_is_valid(normalize_iban("ch93 0076 2011 6238 5295 7"))


def test_open_account(db, customer_id):
    with db.begin() as conn:
        account_id, iban = open_account(conn, customer_id, "savings", "Ferien")
        row = conn.execute(text("SELECT * FROM account WHERE id = :id"), {"id": account_id}).one()
    assert row.iban == iban and iban_is_valid(iban)
    assert (row.type, row.name, row.status, row.balance) == ("savings", "Ferien", "open", 0)


def test_taken_iban_gets_a_new_number(db, customer_id, monkeypatch):
    numbers = iter([555, 555, 777])
    monkeypatch.setattr(accounts.secrets, "randbelow", lambda _: next(numbers))
    with db.begin() as conn:
        _, first = open_account(conn, customer_id, "private")
        _, second = open_account(conn, customer_id, "savings")
    assert first == make_iban(555)
    assert second == make_iban(777)


def test_gives_up_when_no_free_iban_is_found(db, customer_id, monkeypatch):
    monkeypatch.setattr(accounts.secrets, "randbelow", lambda _: 1)
    with pytest.raises(RuntimeError, match="free iban"):
        with db.begin() as conn:
            open_account(conn, customer_id, "private")


# registration (UC1, step 4)

PASSWORD = "ein langer satz als passwort"


def register(client, email="laura.meier@example.ch"):
    page = client.get("/registrieren").text
    token = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', page).group(1)
    return client.post("/registrieren", data={
        "csrf_token": token, "first_name": "Laura", "last_name": "Meier", "birth_date": "1990-04-12",
        "street": "Rämistrasse 56", "zip_code": "8001", "city": "Zürich", "phone": "079 123 45 67",
        "email": email, "password": PASSWORD, "password_repeat": PASSWORD,
    })


def test_registration_opens_one_private_account(app, db, migrate_engine):
    assert register(app.test_client()).status_code == 302
    with migrate_engine.connect() as conn:
        accounts_of_customer = conn.execute(text("""
            SELECT a.type, a.status, a.balance, a.iban, a.name FROM account a
            JOIN customer c ON c.id = a.customer_id
        """)).all()
        actions = [row.action for row in conn.execute(text("SELECT action FROM audit_log ORDER BY id"))]
    assert len(accounts_of_customer) == 1
    account = accounts_of_customer[0]
    assert (account.type, account.status, account.balance, account.name) == ("private", "open", 0, None)
    assert iban_is_valid(account.iban)
    assert actions == ["customer_registered", "account_opened"]


def test_no_customer_without_account(app, db, migrate_engine, monkeypatch):
    def broken_open_account(*args, **kwargs):
        raise RuntimeError("could not find a free iban")
    monkeypatch.setattr("acksec.registration.open_account", broken_open_account)

    response = register(app.test_client())
    assert response.status_code == 500
    with migrate_engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM customer")).scalar() == 0
        assert conn.execute(text("SELECT COUNT(*) FROM audit_log")).scalar() == 0
