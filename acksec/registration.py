import logging

from flask import Blueprint, redirect, render_template, session, url_for
from flask_wtf import FlaskForm
from wtforms import DateField, PasswordField, StringField
from wtforms.validators import DataRequired, InputRequired, Length

from acksec.accounts import open_account
from acksec.audit import log_event
from acksec.customers import EmailAlreadyRegistered, create_customer
from acksec.db import transaction
from acksec.passwords import hash_password, password_problems
from acksec.sessions import rotate_session
from acksec.validation import (birth_date_problem, is_valid_email, is_valid_zip,
                               normalize_email, normalize_phone)

log = logging.getLogger(__name__)

bp = Blueprint("registration", __name__)

REQUIRED = "Bitte ausfüllen."
INVALID_DATE = "Bitte ein gültiges Datum eingeben."


def _strip(value):
    return value.strip() if isinstance(value, str) else value

class RegistrationForm(FlaskForm):
    first_name = StringField("Vorname", filters=[_strip], validators=[DataRequired(REQUIRED), Length(max=100)])
    last_name = StringField("Nachname", filters=[_strip], validators=[DataRequired(REQUIRED), Length(max=100)])
    birth_date = DateField("Geburtsdatum", validators=[InputRequired(INVALID_DATE)])
    street = StringField("Strasse und Nummer", filters=[_strip], validators=[DataRequired(REQUIRED), Length(max=150)])
    zip_code = StringField("PLZ", filters=[_strip], validators=[DataRequired(REQUIRED)])
    city = StringField("Ort", filters=[_strip], validators=[DataRequired(REQUIRED), Length(max=100)])
    phone = StringField("Telefonnummer", filters=[_strip], validators=[DataRequired(REQUIRED)])
    email = StringField("E-Mail-Adresse", filters=[_strip], validators=[DataRequired(REQUIRED)])
    password = PasswordField("Passwort", validators=[InputRequired(REQUIRED)])
    password_repeat = PasswordField("Passwort wiederholen", validators=[InputRequired(REQUIRED)])

    def validate(self, extra_validators=None):
        valid = super().validate(extra_validators)

        if self.birth_date.errors and self.birth_date.data is None:
            self.birth_date.errors[:] = [INVALID_DATE]

        if self.birth_date.data:
            problem = birth_date_problem(self.birth_date.data)
            if problem:
                self.birth_date.errors.append(problem)
                valid = False

        if self.zip_code.data and not is_valid_zip(self.zip_code.data):
            self.zip_code.errors.append("Bitte eine Schweizer Postleitzahl mit vier Ziffern eingeben.")
            valid = False

        if self.phone.data:
            normalized = normalize_phone(self.phone.data)
            if normalized is None:
                self.phone.errors.append("Bitte eine Schweizer Telefonnummer eingeben, z.B. 079 123 45 67.")
                valid = False
            else:
                self.phone.data = normalized

        if self.email.data:
            self.email.data = normalize_email(self.email.data)
            if not is_valid_email(self.email.data):
                self.email.errors.append("Bitte eine gültige E-Mail-Adresse eingeben.")
                valid = False

        if self.password.data:
            problems = password_problems(self.password.data, email=self.email.data)
            if problems:
                self.password.errors.extend(problems)
                valid = False
            elif self.password.data != self.password_repeat.data:
                self.password_repeat.errors.append("Die beiden Passwörter stimmen nicht überein.")
                valid = False

        return valid


@bp.route("/registrieren", methods=["GET", "POST"])
def register():
    form = RegistrationForm()
    if not form.validate_on_submit():
        return render_template("registration/register.html", form=form)

    try:
        with transaction() as conn:
            customer_id = create_customer(
                conn,
                email=form.email.data,
                password_hash=hash_password(form.password.data),
                first_name=form.first_name.data,
                last_name=form.last_name.data,
                birth_date=form.birth_date.data,
                street=form.street.data,
                zip_code=form.zip_code.data,
                city=form.city.data,
                phone=form.phone.data,
            )
            account_id, _ = open_account(conn, customer_id, "private")
            log_event(conn, "customer_registered", "customer",
                      actor_customer_id=customer_id, subject_customer_id=customer_id)
            log_event(conn, "account_opened", "customer", actor_customer_id=customer_id,
                      subject_customer_id=customer_id, subject_account_id=account_id)
    except EmailAlreadyRegistered:
        form.email.errors.append("Für diese E-Mail-Adresse gibt es schon einen Zugang.")
        return render_template("registration/register.html", form=form, email_taken=True)

    log.info("new customer registered, customer_id=%s", customer_id)
    rotate_session()
    session["pending_2fa_customer_id"] = customer_id
    return redirect(url_for("two_factor.setup"))
