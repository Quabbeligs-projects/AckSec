import hashlib
import json
import secrets
from datetime import datetime, timezone

from flask import session
from flask.sessions import SessionInterface, SessionMixin
from sqlalchemy import text
from werkzeug.datastructures import CallbackDict

from acksec.db import transaction


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _hash(token):
    return hashlib.sha256(token.encode()).digest()

class DbSession(CallbackDict, SessionMixin):
    def __init__(self, data=None, token=None, customer_id=None, employee_id=None, expired=False):
        def mark_modified(_):
            self.modified = True

        super().__init__(data, mark_modified)
        self.token = token
        self.customer_id = customer_id
        self.employee_id = employee_id
        self.expired = expired
        self.modified = False
        self.rotate_to = None
        self.ended = False

    @property
    def new(self):
        return self.token is None


def rotate_session(customer_id=None, employee_id=None):
    session.rotate_to = (customer_id, employee_id)
    session.modified = True


def end_session():
    session.clear()
    session.ended = True


def end_all_sessions(conn, customer_id=None, employee_id=None):
    if customer_id is not None:
        conn.execute(text("DELETE FROM session WHERE customer_id = :id"), {"id": customer_id})
    if employee_id is not None:
        conn.execute(text("DELETE FROM session WHERE employee_id = :id"), {"id": employee_id})


class DbSessionInterface(SessionInterface):
    def open_session(self, app, request):
        token = request.cookies.get(app.config["SESSION_COOKIE_NAME"])
        if not token:
            return DbSession()

        with transaction() as conn:
            row = conn.execute(text("""
                SELECT id, customer_id, employee_id, data, created_at, last_seen_at
                FROM session WHERE token_hash = :token_hash
            """), {"token_hash": _hash(token)}).first()
            if row is None:
                return DbSession()

            now = _now()
            idle_too_long = now - row.last_seen_at > app.config["SESSION_IDLE_TIMEOUT"]
            too_old = now - row.created_at > app.config["SESSION_ABSOLUTE_TIMEOUT"]
            if idle_too_long or too_old:
                conn.execute(text("DELETE FROM session WHERE id = :id"), {"id": row.id})
                return DbSession(expired=True)

        return DbSession(json.loads(row.data), token=token,
                         customer_id=row.customer_id, employee_id=row.employee_id)

    def save_session(self, app, session, response):
        if session.ended:
            if not session.new:
                with transaction() as conn:
                    conn.execute(text("DELETE FROM session WHERE token_hash = :h"), {"h": _hash(session.token)})
            self._delete_cookie(app, response)
            return

        if session.rotate_to is not None:
            customer_id, employee_id = session.rotate_to
            with transaction() as conn:
                if not session.new:
                    conn.execute(text("DELETE FROM session WHERE token_hash = :h"), {"h": _hash(session.token)})
                token = self._insert(conn, session, customer_id, employee_id)
            self._set_cookie(app, response, token)
            return

        if session.new:
            if session.modified and session:
                with transaction() as conn:
                    token = self._insert(conn, session, None, None)
                self._set_cookie(app, response, token)
            elif session.expired:
                self._delete_cookie(app, response)
            return

        with transaction() as conn:
            conn.execute(text("""
                UPDATE session SET data = :data, last_seen_at = :now WHERE token_hash = :h
            """), {"data": json.dumps(dict(session)), "now": _now(), "h": _hash(session.token)})

    def _insert(self, conn, session, customer_id, employee_id):
        token = secrets.token_urlsafe(32)
        now = _now()
        conn.execute(text("""
            INSERT INTO session (token_hash, customer_id, employee_id, data, created_at, last_seen_at)
            VALUES (:h, :customer_id, :employee_id, :data, :now, :now)
        """), {"h": _hash(token), "customer_id": customer_id, "employee_id": employee_id,
               "data": json.dumps(dict(session)), "now": now})
        return token

    def _set_cookie(self, app, response, token):
        response.set_cookie(
            app.config["SESSION_COOKIE_NAME"], token,
            path="/",
            secure=app.config["SESSION_COOKIE_SECURE"],
            httponly=True,
            samesite="Strict",
        )

    def _delete_cookie(self, app, response):
        response.delete_cookie(
            app.config["SESSION_COOKIE_NAME"],
            path="/",
            secure=app.config["SESSION_COOKIE_SECURE"],
            httponly=True,
            samesite="Strict",
        )


def current_customer_id():
    return session.customer_id if isinstance(session, DbSession) else None


def current_employee_id():
    return session.employee_id if isinstance(session, DbSession) else None


def init_sessions(app):
    app.session_interface = DbSessionInterface()
