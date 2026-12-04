import logging

import pytest
from flask_wtf.csrf import generate_csrf


@pytest.fixture
def app_with_form(app, db):
    @app.get("/t/form")
    def form():
        return generate_csrf()

    @app.post("/t/submit")
    def submit():
        return "accepted"

    return app


def test_post_without_token_is_rejected(app_with_form, caplog):
    client = app_with_form.test_client()
    with caplog.at_level(logging.WARNING):
        response = client.post("/t/submit", data={"amount": "100"})
    assert response.status_code == 400
    assert "Formular ungültig" in response.text
    assert any("csrf check failed" in record.message for record in caplog.records)


def test_post_with_valid_token_is_accepted(app_with_form):
    client = app_with_form.test_client()
    token = client.get("/t/form").text
    response = client.post("/t/submit", data={"csrf_token": token, "amount": "100"})
    assert response.status_code == 200
    assert response.text == "accepted"


def test_token_of_another_session_is_rejected(app_with_form):
    attacker = app_with_form.test_client()
    victim = app_with_form.test_client()
    attacker_token = attacker.get("/t/form").text
    victim.get("/t/form")

    response = victim.post("/t/submit", data={"csrf_token": attacker_token})
    assert response.status_code == 400


def test_made_up_token_is_rejected(app_with_form):
    client = app_with_form.test_client()
    client.get("/t/form")
    response = client.post("/t/submit", data={"csrf_token": "not-a-real-token"})
    assert response.status_code == 400


def test_get_requests_need_no_token(app_with_form):
    assert app_with_form.test_client().get("/health").status_code == 200
