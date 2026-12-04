import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from acksec.passwords import hash_password

INSERT = text("INSERT INTO recovery_code (customer_id, code_hash) VALUES (:customer_id, :code_hash)")

def insert(engine, customer_id, code_hash):
    with engine.begin() as conn:
        return conn.execute(INSERT, {"customer_id": customer_id, "code_hash": code_hash}).lastrowid

def test_hashed_code_is_stored_unused(db, customer_id):
    code_id = insert(db, customer_id, hash_password("ABCDE-FGHJK"))
    with db.connect() as conn:
        row = conn.execute(text("SELECT used_at, created_at FROM recovery_code WHERE id = :id"), {"id": code_id}).one()
    assert row.used_at is None
    assert row.created_at is not None

@pytest.mark.parametrize("value", ["ABCDE-FGHJK", "", "$2b$12$bcrypt-is-not-argon2"])
def test_only_argon2_hashes_are_accepted(db, customer_id, value):
    with pytest.raises(DBAPIError, match="ck_recovery_code_hash"):
        insert(db, customer_id, value)

def test_unknown_customer_is_rejected(db):
    with pytest.raises(DBAPIError, match="fk_recovery_code_customer"):
        insert(db, 999999, hash_password("ABCDE-FGHJK"))

def test_app_can_mark_used_and_replace_codes(db, customer_id):
    code_id = insert(db, customer_id, hash_password("ABCDE-FGHJK"))
    with db.begin() as conn:
        conn.execute(text("UPDATE recovery_code SET used_at = NOW() WHERE id = :id"), {"id": code_id})
        conn.execute(text("DELETE FROM recovery_code WHERE customer_id = :id"), {"id": customer_id})

@pytest.mark.parametrize("column, value", [("code_hash", "$argon2id$other"), ("customer_id", 1)])
def test_app_cannot_change_a_code(db, customer_id, column, value):
    code_id = insert(db, customer_id, hash_password("ABCDE-FGHJK"))
    with pytest.raises(DBAPIError, match="UPDATE command denied"):
        with db.begin() as conn:
            conn.execute(text(f"UPDATE recovery_code SET {column} = :value WHERE id = :id"),
                         {"value": value, "id": code_id})
