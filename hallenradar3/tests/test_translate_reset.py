import time

from fastapi.testclient import TestClient
import pytest

from conftest import HEADERS, invite_and_login

from app.config import Settings
from app.main import create_app
from app.search.merge import upsert


def wait_for_jobs(app):
    for _ in range(100):
        if "läuft" not in app.state.hr.jobs.values():
            return
        time.sleep(0.02)
    raise AssertionError(app.state.hr.jobs)


@pytest.fixture
def tapp(tmp_path, fake):
    return create_app(Settings(data_dir=tmp_path, scheduler=False, origin="https://test.example", auto_contacts=False, auto_sort=False), ai_client=fake)


def test_project_data_is_shown_in_the_readers_language(tapp, fake):
    owner = TestClient(tapp, headers=HEADERS)
    owner.post("/api/setup", json={"email": "chef@example.test", "name": "Chef", "password": "ein-langes-passwort", "code": owner.app.state.hr.setup_code or ""})
    owner.put("/api/me/language", json={"language": "da"})
    db = tapp.state.hr.db
    pid, _ = upsert(db, "DE", {"title": "Neubau Dreifeldhalle Ulm", "summary": "Die Stadt plant eine Halle.", "relevance": 80},
                    ["https://ulm.de/halle"], "websuche")
    owner.post(f"/api/projects/{pid}/notes", json={"text": "Bürgermeister ist offen."})

    fake.messages.parsed = [{"items": [
        {"id": "0", "text": "Borgmesteren er åben."}, {"id": "1", "text": "Byen planlægger en hal."},
        {"id": "2", "text": "Nybyggeri af trefeltshal i Ulm"}]}]
    detail = owner.get(f"/api/projects/{pid}").json()
    assert detail["title"] == "Neubau Dreifeldhalle Ulm" and detail["translating"] is True
    wait_for_jobs(tapp)
    call = fake.messages.calls[-1][1]
    assert call["model"] == "claude-haiku-5-5" and "betas" not in call and "Dänisch" in call["messages"][0]["content"]

    detail = owner.get(f"/api/projects/{pid}").json()
    assert detail["title"] == "Nybyggeri af trefeltshal i Ulm"
    assert detail["summary"] == "Byen planlægger en hal."
    assert detail["notes"][0]["text"] == "Borgmesteren er åben."
    assert detail["translating"] is False
    listed = owner.get("/api/projects").json()[0]
    assert listed["title"] == "Nybyggeri af trefeltshal i Ulm" and "translating" not in listed
    # the original stays available, and other languages are translated separately
    assert owner.get(f"/api/projects/{pid}?original=1").json()["title"] == "Neubau Dreifeldhalle Ulm"
    owner.put("/api/me/language", json={"language": "en"})
    assert owner.get("/api/projects").json()[0]["translating"] is True
    wait_for_jobs(tapp)  # nothing queued for this call: the job fails and the original is shown meanwhile
    assert owner.get("/api/projects").json()[0]["title"] == "Neubau Dreifeldhalle Ulm"


def outbox(app):
    return app.state.hr.db.all("SELECT * FROM outbox")


def test_forgotten_password_by_mail(app, owner):
    colleague = invite_and_login(app, owner, "kollege", "k@example.test")
    anon = TestClient(app, headers=HEADERS)
    r = anon.post("/api/password/forgot", json={"email": "niemand@example.test"})
    same = r.json()["message"]
    assert r.status_code == 200 and outbox(app) == []

    assert anon.post("/api/password/forgot", json={"email": "K@example.test"}).json()["message"] == same
    mail = outbox(app)[0]
    assert mail["recipient"] == "k@example.test" and "https://test.example/#passwort=" in mail["body"]
    token = mail["body"].split("#passwort=")[1].split()[0]
    assert anon.post("/api/invite/accept", json={"token": token, "password": "ganz-neues-passwort"}).status_code == 200
    assert colleague.get("/api/me").json()["user"] is None  # old sessions end
    assert anon.post("/api/login", json={"email": "k@example.test", "password": "noch-ein-langes-pw"}).status_code == 401
    assert anon.post("/api/login", json={"email": "k@example.test", "password": "ganz-neues-passwort"}).status_code == 200
    assert anon.post("/api/invite/accept", json={"token": token, "password": "noch-ganz-anders"}).status_code == 400

    for _ in range(2):
        anon.post("/api/password/forgot", json={"email": "k@example.test"})
    assert anon.post("/api/password/forgot", json={"email": "k@example.test"}).status_code == 429


def test_owner_reset_link_and_own_password_change(app, owner):
    colleague = invite_and_login(app, owner, "kollege", "k@example.test")
    uid = colleague.get("/api/me").json()["user"]["id"]
    link = owner.post(f"/api/users/{uid}/invite?reset=1").json()["link"]
    assert "#passwort=" in link

    assert colleague.put("/api/me/password", json={"current": "falsch-falsch-falsch", "new": "neues-langes-pw-1"}).status_code == 400
    assert colleague.put("/api/me/password", json={"current": "noch-ein-langes-pw", "new": "kurz"}).status_code == 400
    assert colleague.put("/api/me/password", json={"current": "noch-ein-langes-pw", "new": "neues-langes-pw-1"}).status_code == 200
    anon = TestClient(app, headers=HEADERS)
    assert anon.post("/api/login", json={"email": "k@example.test", "password": "neues-langes-pw-1"}).status_code == 200
