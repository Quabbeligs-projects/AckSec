import os
import re

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from acksec import create_app

PROJECT_ROOT = os.path.dirname(os.path.dirname(__file__))


@pytest.fixture
def app():
    return create_app("testing")


@pytest.fixture
def client(app):
    return app.test_client()


def _test_db_url(name):
    url = os.environ.get(name, "").strip()
    if not url:
        pytest.skip(f"{name} not set, db tests only run in docker: docker compose run --rm --build test")
    if not make_url(url).database.endswith("_test"):
        pytest.exit(f"{name} must point to a database ending in _test, refusing to run", returncode=2)
    return url


@pytest.fixture(scope="session")
def migrated_db():
    migrate_url = _test_db_url("TEST_MIGRATION_DATABASE_URL")

    alembic_cfg = AlembicConfig(os.path.join(PROJECT_ROOT, "alembic.ini"))
    old_url = os.environ.get("MIGRATION_DATABASE_URL")
    os.environ["MIGRATION_DATABASE_URL"] = migrate_url
    try:
        command.downgrade(alembic_cfg, "base")
        command.upgrade(alembic_cfg, "head")
    finally:
        if old_url is None:
            os.environ.pop("MIGRATION_DATABASE_URL", None)
        else:
            os.environ["MIGRATION_DATABASE_URL"] = old_url


@pytest.fixture(scope="session")
def app_engine(migrated_db):
    engine = create_engine(_test_db_url("TEST_DATABASE_URL"))
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def migrate_engine(migrated_db):
    engine = create_engine(_test_db_url("TEST_MIGRATION_DATABASE_URL"))
    yield engine
    engine.dispose()

CLEANUP = [
    "DELETE FROM audit_log",
    "DELETE FROM standing_order_run",
    "DELETE FROM ledger_entry",
    "DELETE FROM booking",
    "DELETE FROM standing_order",
    "DELETE FROM account WHERE type <> 'cash'",
    "UPDATE account SET balance = 0 WHERE type = 'cash'",
    "DELETE FROM session",
    "DELETE FROM recovery_code",
    "DELETE FROM customer",
    "DELETE FROM employee",
]

@pytest.fixture
def db(app_engine, migrate_engine):
    yield app_engine
    with migrate_engine.begin() as conn:
        for statement in CLEANUP:
            conn.execute(text(statement))


@pytest.fixture
def customer_id(db):
    with db.begin() as conn:
        return conn.execute(text("""
            INSERT INTO customer
                (email, password_hash, first_name, last_name, birth_date, street, zip, city, phone)
            VALUES
                ('laura.meier@example.ch', 'hash', 'Laura', 'Meier', '1990-04-12',
                 'Rämistrasse 56', '8001', 'Zürich', '+41791234567')
        """)).lastrowid


@pytest.fixture
def employee_id(db, migrate_engine):
    with migrate_engine.begin() as conn:
        return conn.execute(text("""
            INSERT INTO employee (email, password_hash, first_name, last_name)
            VALUES ('m.huber@acksec.ch', 'hash', 'Martin', 'Huber')
        """)).lastrowid


@pytest.fixture
def two_accounts(db, customer_id):
    with db.begin() as conn:
        ids = []
        for iban in ("CH9300762011623852957", "CH4100762011623853012"):
            ids.append(conn.execute(text(
                "INSERT INTO account (customer_id, iban, type) VALUES (:customer_id, :iban, 'private')"
            ), {"customer_id": customer_id, "iban": iban}).lastrowid)
    return ids


REGISTRATION_PASSWORD = "ein langer satz als passwort"


def csrf_token_from(page):
    return re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', page).group(1)


@pytest.fixture
def registered_client(app, db):
    client = app.test_client()
    token = csrf_token_from(client.get("/registrieren").text)
    response = client.post("/registrieren", data={
        "csrf_token": token, "first_name": "Laura", "last_name": "Meier", "birth_date": "1990-04-12",
        "street": "Rämistrasse 56", "zip_code": "8001", "city": "Zürich", "phone": "079 123 45 67",
        "email": "laura.meier@example.ch", "password": REGISTRATION_PASSWORD,
        "password_repeat": REGISTRATION_PASSWORD,
    })
    assert response.status_code == 302
    return client
