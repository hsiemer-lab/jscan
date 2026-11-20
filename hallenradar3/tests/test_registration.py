from fastapi.testclient import TestClient

from app import notify


def register(app, email="neu@example.test", name="Neue Kollegin"):
    c = TestClient(app, headers={"x-hallenradar": "1"})
    r = c.post("/api/register", json={"name": name, "email": email, "password": "ein-langes-passwort", "region": "latam"})
    return c, r


def test_registration_waits_for_owner_approval(app, owner):
    db = app.state.hr.db
    c, r = register(app)
    assert r.status_code == 200 and "Freigabe" not in r.json().get("detail", "")
    # owner gets an approval request in the outbox
    (mail,) = db.all("SELECT * FROM outbox")
    assert mail["recipient"] == "chef@example.test" and "Neue Kollegin" in mail["subject"]
    assert "https://test.example/#team" in mail["body"]
    # cannot log in before approval
    login = c.post("/api/login", json={"email": "neu@example.test", "password": "ein-langes-passwort"})
    assert login.status_code == 403 and "Freigabe" in login.json()["detail"]
    assert owner.get("/api/me").json()["pending"] == 1

    user_id = next(u["id"] for u in owner.get("/api/users").json() if not u["approved"])
    assert c.post(f"/api/users/{user_id}/approve").status_code == 401  # only the owner approves
    assert owner.post(f"/api/users/{user_id}/approve").json() == {"ok": True}
    confirmation = db.all("SELECT * FROM outbox WHERE recipient='neu@example.test'")
    assert confirmation and "freigegeben" in confirmation[0]["subject"]
    assert c.post("/api/login", json={"email": "neu@example.test", "password": "ein-langes-passwort"}).status_code == 200
    assert c.get("/api/me").json()["user"]["role"] == "kollege"
    assert c.get("/api/projects").status_code == 200


def test_reject_deletes_registration_and_known_addresses_are_not_revealed(app, owner):
    db = app.state.hr.db
    _, first = register(app, "x@example.test")
    _, again = register(app, "x@example.test")
    _, existing = register(app, "chef@example.test")
    assert first.json() == again.json() == existing.json()
    assert len(db.all("SELECT * FROM outbox")) == 1
    user_id = next(u["id"] for u in owner.get("/api/users").json() if not u["approved"])
    assert owner.post(f"/api/users/{user_id}/reject").json() == {"ok": True}
    assert db.one("SELECT 1 AS x FROM users WHERE email='x@example.test'") is None


def test_registration_needs_setup_and_strong_password(app, client):
    assert client.post("/api/register", json={"name": "A", "email": "a@example.test", "password": "ein-langes-passwort"}).status_code == 409
    client.post("/api/setup", json={"email": "chef@example.test", "name": "Chef", "password": "ein-langes-passwort", "code": client.app.state.hr.setup_code or ""})
    assert client.post("/api/register", json={"name": "A", "email": "a@example.test", "password": "kurz", "region": "dach"}).status_code == 400


def test_names_cannot_inject_mail_headers(app, owner):
    register(app, "h@example.test", "Eve\r\nBcc: alle@example.test")
    (mail,) = app.state.hr.db.all("SELECT subject FROM outbox")
    assert "\n" not in mail["subject"] and "\r" not in mail["subject"]


def test_outbox_retries_and_sends(app, owner):
    db = app.state.hr.db
    register(app)
    calls = []

    def failing(settings, to, subject, body):
        raise OSError("down")

    assert notify.deliver(db, app.state.hr.settings, sender=failing) == 0
    row = db.one("SELECT attempts, next_attempt FROM outbox")
    assert row["attempts"] == 1 and row["next_attempt"] > 0
    with db.tx() as conn:
        conn.execute("UPDATE outbox SET next_attempt=0")
    assert notify.deliver(db, app.state.hr.settings, sender=lambda *a: calls.append(a)) == 1
    assert calls[0][1] == "chef@example.test" and db.all("SELECT * FROM outbox") == []
