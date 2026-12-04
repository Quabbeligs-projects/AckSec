import re
from datetime import date

MIN_AGE = 18

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SWISS_ZIP = re.compile(r"^[1-9][0-9]{3}$")
_SWISS_PHONE = re.compile(r"^\+41[0-9]{9}$")


def normalize_email(value):
    return value.strip().lower()


def is_valid_email(value):
    return len(value) <= 254 and bool(_EMAIL.match(value))


def normalize_phone(value):
    digits = re.sub(r"[\s\-./()]", "", value)
    if digits.startswith("0041"):
        digits = "+41" + digits[4:]
    elif digits.startswith("0"):
        digits = "+41" + digits[1:]
    return digits if _SWISS_PHONE.match(digits) else None


def is_valid_zip(value):
    return bool(_SWISS_ZIP.match(value))


def age_on(birth_date, today):
    had_birthday = (today.month, today.day) >= (birth_date.month, birth_date.day)
    return today.year - birth_date.year - (0 if had_birthday else 1)


def birth_date_problem(birth_date, today=None):
    today = today or date.today()
    if birth_date > today:
        return "Das Geburtsdatum liegt in der Zukunft."
    if birth_date < date(1900, 1, 1):
        return "Bitte prüfen Sie das Geburtsdatum."
    if age_on(birth_date, today) < MIN_AGE:
        return f"Für ein Konto bei AckSec müssen Sie mindestens {MIN_AGE} Jahre alt sein."
    return None
