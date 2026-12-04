import logging

from flask import Blueprint, make_response, redirect, render_template, session, url_for
from flask_wtf import FlaskForm
from sqlalchemy import text
from wtforms import StringField
from wtforms.validators import DataRequired

from acksec.audit import log_event
from acksec.customers import enable_totp
from acksec.db import transaction
from acksec.sessions import end_session, rotate_session
from acksec.totp import (check_code, decrypt_secret, encrypt_secret, grouped, new_recovery_codes,
                         new_secret, provisioning_uri, qr_svg)

log = logging.getLogger(__name__)

bp = Blueprint("two_factor", __name__)

MAX_SETUP_ATTEMPTS = 5


def _strip(value):
    return value.strip() if isinstance(value, str) else value


class CodeForm(FlaskForm):
    code = StringField("Code aus der App", filters=[_strip],
                       validators=[DataRequired("Bitte den Code aus der App eingeben.")])


def _no_store(html):
    response = make_response(html)
    response.headers["Cache-Control"] = "no-store"
    return response


def _pending_customer():
    customer_id = session.get("pending_2fa_customer_id")
    if customer_id is None:
        return None
    with transaction() as conn:
        customer = conn.execute(text("SELECT id, email, totp_secret FROM customer WHERE id = :id"),
                                {"id": customer_id}).first()
    if customer is None or customer.totp_secret is not None:
        return None
    return customer


@bp.route("/2fa/einrichten", methods=["GET", "POST"])
def setup():
    customer = _pending_customer()
    if customer is None:
        return redirect(url_for("public.index"))

    if "pending_totp_secret" not in session:
        session["pending_totp_secret"] = encrypt_secret(new_secret()).decode()
    secret = decrypt_secret(session["pending_totp_secret"].encode())

    form = CodeForm()
    if form.validate_on_submit():
        step = check_code(secret, form.code.data)
        if step is not None:
            return _finish_setup(customer, secret, step)

        attempts = session.get("totp_setup_attempts", 0) + 1
        session["totp_setup_attempts"] = attempts
        log.warning("wrong 2fa code during setup, customer_id=%s, attempt %s", customer.id, attempts)
        if attempts >= MAX_SETUP_ATTEMPTS:
            end_session()
            return render_template("two_factor/setup_failed.html")
        form.code.errors.append("Der Code stimmt nicht. Bitte nehmen Sie den aktuellen Code aus der App.")

    uri = provisioning_uri(secret, customer.email)
    return _no_store(render_template(
        "two_factor/setup.html", form=form, uri=uri, qr=qr_svg(uri), secret=grouped(secret),
    ))


def _finish_setup(customer, secret, step):
    with transaction() as conn:
        if not enable_totp(conn, customer.id, encrypt_secret(secret), step):
            return redirect(url_for("public.index"))
        codes = new_recovery_codes(conn, customer.id)
        log_event(conn, "two_factor_enabled", "customer",
                  actor_customer_id=customer.id, subject_customer_id=customer.id)

    for key in ("pending_2fa_customer_id", "pending_totp_secret", "totp_setup_attempts"):
        session.pop(key, None)
    rotate_session(customer_id=customer.id)
    log.info("2fa enabled, customer_id=%s", customer.id)

    return _no_store(render_template("two_factor/recovery_codes.html", codes=codes))
