import unicodedata
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_LENGTH = 12
MAX_LENGTH = 128

_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=4, hash_len=32, salt_len=16)

_COMMON_FILE = Path(__file__).parent / "data" / "common_passwords.txt"
_common_passwords = None


def _normalize(password):
    return unicodedata.normalize("NFKC", password)


def hash_password(password):
    return _hasher.hash(_normalize(password))

_DUMMY_HASH = hash_password("no account has this password, it only burns time")


def verify_password(stored_hash, password):
    try:
        _hasher.verify(stored_hash or _DUMMY_HASH, _normalize(password))
    except (VerificationError, InvalidHashError):
        return False
    return stored_hash is not None


def needs_rehash(stored_hash):
    return _hasher.check_needs_rehash(stored_hash)


def _common():
    global _common_passwords
    if _common_passwords is None:
        with open(_COMMON_FILE, encoding="utf-8") as f:
            _common_passwords = frozenset(line.strip().lower() for line in f if line.strip())
    return _common_passwords


def password_problems(password, email=None):
    password = _normalize(password)
    problems = []
    if password and not password.strip():
        problems.append("Das Passwort darf nicht nur aus Leerzeichen bestehen.")
    if len(password) < MIN_LENGTH:
        problems.append(f"Das Passwort muss mindestens {MIN_LENGTH} Zeichen lang sein.")
    if len(password) > MAX_LENGTH:
        problems.append(f"Das Passwort darf höchstens {MAX_LENGTH} Zeichen lang sein.")
    if password.lower() in _common():
        problems.append("Dieses Passwort ist zu verbreitet und wird oft erraten. Bitte wählen Sie ein anderes.")
    if email and password.lower() == email.strip().lower():
        problems.append("Das Passwort darf nicht Ihre E-Mail-Adresse sein.")
    return problems
