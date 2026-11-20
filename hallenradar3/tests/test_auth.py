from fastapi.testclient import TestClient

from conftest import invite_and_login


def test_setup_only_once(owner):
    r = owner.post("/api/setup", json={"email": "x@example.test", "name": "X", "password": "ein-langes-passwort", "code": owner.app.state.hr.setup_code or ""})
    assert r.status_code == 409
    me = owner.get("/api/me").json()
    assert me["user"]["role"] == "inhaber" and me["ai"] is True


def test_requests_without_csrf_header_are_refused(app, owner):
    raw = TestClient(app)
    raw.cookies = owner.cookies
    assert raw.post("/api/logout").status_code == 403


def test_wrong_password_and_rate_limit(client, owner):
    owner.post("/api/logout")
    for _ in range(5):
        assert client.post("/api/login", json={"email": "chef@example.test", "password": "falsch"}).status_code == 401
    assert client.post("/api/login", json={"email": "chef@example.test", "password": "ein-langes-passwort"}).status_code == 429


def test_roles(app, owner):
    colleague = invite_and_login(app, owner, "kollege", "kollege@example.test")
    customer = invite_and_login(app, owner, "kunde", "kunde@example.test")
    assert colleague.get("/api/projects").status_code == 200
    assert colleague.get("/api/assistant/inbox").status_code == 403
    assert colleague.post("/api/search/run", json={}).status_code == 403
    assert colleague.get("/api/users").status_code == 403
    assert customer.get("/api/projects").status_code == 403
    assert customer.get("/api/me").json()["user"]["role"] == "kunde"


def test_invite_is_single_use_and_blocked_users_lose_access(app, owner):
    link = owner.post("/api/users", json={"email": "k2@example.test", "name": "K", "role": "kollege", "regions": ["dach"]}).json()["link"]
    token = link.split("#einladung=")[1]
    other = TestClient(app, headers={"x-hallenradar": "1"})
    assert other.post("/api/invite/accept", json={"token": token, "password": "noch-ein-langes-pw"}).status_code == 200
    assert other.post("/api/invite/accept", json={"token": token, "password": "noch-ein-langes-pw"}).status_code == 400
    other.post("/api/login", json={"email": "k2@example.test", "password": "noch-ein-langes-pw"})
    user_id = next(u["id"] for u in owner.get("/api/users").json() if u["email"] == "k2@example.test")
    owner.post(f"/api/users/{user_id}/active", json={"active": False})
    assert other.get("/api/projects").status_code == 401


def test_owner_cannot_be_invited(owner):
    assert owner.post("/api/users", json={"email": "z@example.test", "name": "Z", "role": "inhaber", "regions": ["dach"]}).status_code == 400


def test_owner_setup_needs_the_server_code(app, client):
    code = app.state.hr.setup_code
    assert code and (app.state.hr.settings.data_dir / ".setup-code").read_text().strip() == code
    body = {"email": "x@example.test", "name": "X", "password": "ein-langes-passwort"}
    assert client.post("/api/setup", json={**body, "code": "FALSCH"}).status_code == 403
    assert client.post("/api/setup", json=body).status_code == 403
    assert client.post("/api/setup", json={**body, "code": code.lower().replace("-", " ")}).status_code == 200
    assert app.state.hr.setup_code is None and not (app.state.hr.settings.data_dir / ".setup-code").exists()
