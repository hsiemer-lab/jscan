"""Invitations and password links are premium mails sent by the server (team: main box, court: Court Buddy box)."""
import pytest
from fastapi.testclient import TestClient

from conftest import HEADERS

from app.config import Settings
from app.main import create_app


@pytest.fixture
def mailapp(tmp_path, fake):
    settings = Settings(data_dir=tmp_path, scheduler=False, origin="https://test.example", translate=False, auto_contacts=False, auto_sort=False,
                        smtp_host="smtp.example", smtp_user="jscan@x.test", smtp_password="p", smtp_from="jscan@x.test",
                        court_smtp_host="smtp.example", court_smtp_user="courtbuddy@x.test", court_smtp_password="q",
                        court_smtp_from="courtbuddy@x.test")
    app = create_app(settings, ai_client=fake)
    app.state.hr.background = lambda *a, **k: None  # keep mails in the outbox
    return app


@pytest.fixture
def mailowner(mailapp):
    c = TestClient(mailapp, headers=HEADERS)
    c.post("/api/setup", json={"email": "chef@example.test", "name": "Chef", "password": "ein-langes-passwort",
                               "code": mailapp.state.hr.setup_code})
    return c


def test_team_invitation_is_mailed_with_design_and_reply_to(mailapp, mailowner):
    app, owner = mailapp, mailowner
    r = owner.post("/api/users", json={"email": "neu@example.test", "name": "Nora Neu", "role": "kollege", "regions": ["dach"], "language": "en"}).json()
    assert r["sent"] is True and r["to"] == "neu@example.test" and "#einladung=" in r["link"]
    mail = app.state.hr.db.one("SELECT * FROM outbox WHERE recipient='neu@example.test'")
    assert mail["subject"] == "Your invitation to JSCAN" and mail["account"] == "" and mail["reply_to"] == "chef@example.test"
    assert "Welcome to JSCAN, Nora" in mail["html"] and r["link"] in mail["html"] and "Set password" in mail["html"]
    assert "DACH" in mail["html"] or "Deutschland" in mail["html"]
    # the link in the mail works
    c = TestClient(app, headers=HEADERS)
    token = r["link"].split("#einladung=")[1]
    assert c.post("/api/invite/accept", json={"token": token, "password": "ein-langes-passwort"}).status_code == 200
    # later the owner sends a password link the same way
    uid = next(u["id"] for u in owner.get("/api/users").json() if u["email"] == "neu@example.test")
    reset = owner.post(f"/api/users/{uid}/invite?reset=1").json()
    assert reset["sent"] and "#passwort=" in reset["link"]


def test_court_invitation_comes_from_the_court_buddy_box(mailapp, mailowner):
    app, owner = mailapp, mailowner
    r = owner.post("/api/court/members", json={"name": "SV Nord", "email": "nord@example.test", "company": "SV Nord"}).json()
    assert r["sent"] and "#einladung=" in r["link"]
    mail = app.state.hr.db.one("SELECT * FROM outbox WHERE recipient='nord@example.test'")
    assert mail["account"] == "court" and mail["subject"] == "Willkommen im Junckers Owners Club"
    assert "JUNCKERS · OWNERS CLUB" in mail["html"] and "Dein Court Buddy" in mail["html"] and "COURT-MEMBER" in mail["html"]


def test_without_mailbox_the_link_is_returned_for_copying(app, owner):
    r = owner.post("/api/users", json={"email": "ohne@example.test", "name": "Ohne Mail", "role": "kollege", "regions": ["dach"]}).json()
    assert r["sent"] is False and "#einladung=" in r["link"]
    assert app.state.hr.db.all("SELECT * FROM outbox WHERE recipient='ohne@example.test'") == []
