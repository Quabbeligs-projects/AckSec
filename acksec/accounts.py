import secrets

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

BANK_NUMBER = "99999"
ACCOUNT_NUMBER_DIGITS = 12
MAX_IBAN_TRIES = 5


def make_iban(account_number):
    bban = BANK_NUMBER + f"{account_number:0{ACCOUNT_NUMBER_DIGITS}d}"
    check = 98 - int(bban + "121700") % 97
    return f"CH{check:02d}{bban}"


def normalize_iban(value):
    return "".join(value.split()).upper()


def iban_is_valid(iban):
    if len(iban) != 21 or not iban.startswith("CH") or not iban[2:].isalnum():
        return False
    rearranged = iban[4:] + iban[:4]
    return int("".join(str(int(char, 36)) for char in rearranged)) % 97 == 1


def open_account(conn, customer_id, account_type, name=None):
    for _ in range(MAX_IBAN_TRIES):
        iban = make_iban(secrets.randbelow(10 ** ACCOUNT_NUMBER_DIGITS))
        try:
            account_id = conn.execute(text("""
                INSERT INTO account (customer_id, iban, type, name)
                VALUES (:customer_id, :iban, :type, :name)
            """), {"customer_id": customer_id, "iban": iban, "type": account_type, "name": name}).lastrowid
            return account_id, iban
        except IntegrityError as error:
            if "uq_account_iban" not in str(error.orig):
                raise
    raise RuntimeError("could not find a free iban")
