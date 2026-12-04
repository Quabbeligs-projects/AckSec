import pytest
from argon2 import PasswordHasher

from acksec import passwords
from acksec.passwords import hash_password, needs_rehash, password_problems, verify_password


def test_hash_is_argon2id_with_our_parameters():
    stored = hash_password("correct horse battery staple")
    assert stored.startswith("$argon2id$v=19$m=65536,t=3,p=4$")


def test_same_password_gets_a_different_hash_every_time():
    assert hash_password("same password twice") != hash_password("same password twice")


def test_verify_right_and_wrong_password():
    stored = hash_password("correct horse battery staple")
    assert verify_password(stored, "correct horse battery staple")
    assert not verify_password(stored, "correct horse battery stapl")
    assert not verify_password(stored, "Correct horse battery staple")


@pytest.mark.parametrize("broken", ["", "not a hash", "$argon2id$v=19$m=65536,t=3,p=4$broken"])
def test_broken_hash_never_crashes(broken):
    assert verify_password(broken, "whatever password") is False


class CountingHasher:
    def __init__(self, real):
        self.real = real
        self.checked = []

    def verify(self, stored_hash, password):
        self.checked.append(stored_hash)
        return self.real.verify(stored_hash, password)


def test_unknown_user_still_runs_a_full_check(monkeypatch):
    counting = CountingHasher(passwords._hasher)
    monkeypatch.setattr(passwords, "_hasher", counting)
    assert verify_password(None, "AckSec-Demo-2026!") is False
    assert counting.checked == [passwords._DUMMY_HASH]


def test_unicode_is_normalized():
    composed = "Café au lait am Morgen"
    decomposed = "Café au lait am Morgen"
    assert composed != decomposed
    assert verify_password(hash_password(composed), decomposed)


def test_weaker_old_hash_needs_rehash():
    old = PasswordHasher(time_cost=1, memory_cost=8 * 1024, parallelism=1).hash("some old password")
    assert needs_rehash(old)
    assert not needs_rehash(hash_password("some new password"))


@pytest.mark.parametrize("password", [
    "kfjrueowpqmz",
    "x" * 128,
    "ein langer satz als passwort",
    "Grüezi mitenand, wie gaht's?",
    "AckSec-Demo-2026!",
])
def test_acceptable_passwords(password):
    assert password_problems(password) == []


@pytest.mark.parametrize("password, part_of_message", [
    ("a" * 11, "mindestens 12"),
    ("a" * 12, "zu verbreitet"),
    ("", "mindestens 12"),
    ("x" * 129, "höchstens 128"),
    ("qwerty123456", "zu verbreitet"),
    ("QWERTY123456", "zu verbreitet"),
    ("1qaz2wsx3edc", "zu verbreitet"),
    (" " * 20, "nur aus Leerzeichen"),
])
def test_rejected_passwords(password, part_of_message):
    problems = password_problems(password)
    assert any(part_of_message in problem for problem in problems)


def test_password_must_not_be_the_email():
    problems = password_problems("Laura.Meier@Example.ch", email="laura.meier@example.ch")
    assert any("E-Mail-Adresse" in problem for problem in problems)


def test_no_composition_rules():
    assert password_problems("onlylowercaseletters") == []
