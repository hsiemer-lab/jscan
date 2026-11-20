from conftest import invite_and_login, search_result, text

from app.assistant import pipeline
from app.search.merge import upsert


def projects(app):
    db = app.state.hr.db
    de, _ = upsert(db, "DE", {"title": "Dreifeldhalle Ulm", "city": "Ulm", "relevance": 80}, ["https://ulm.de/halle"], "websuche")
    br, _ = upsert(db, "BR", {"title": "Ginásio Curitiba", "city": "Curitiba", "relevance": 80}, ["https://pr.gov.br/g"], "websuche")
    return de, br


def test_colleagues_only_see_their_region(app, owner):
    de, br = projects(app)
    dach = invite_and_login(app, owner, "kollege", "dach@example.test", regions=["dach"])
    latam = invite_and_login(app, owner, "kollege", "latam@example.test", regions=["latam"])
    assert [p["id"] for p in dach.get("/api/projects").json()] == [de]
    assert [p["id"] for p in latam.get("/api/projects").json()] == [br]
    assert dach.get(f"/api/projects/{br}").status_code == 404
    assert set(dach.get("/api/regions").json()["countries"]) == {"DE", "AT", "CH"}
    assert dach.post("/api/projects", json={"title": "X", "country": "MX"}).status_code == 400
    assert len(owner.get("/api/projects").json()) == 2


def test_assistant_only_for_chosen_colleagues_and_their_projects(app, owner, fake):
    de, _ = projects(app)
    plain = invite_and_login(app, owner, "kollege", "plain@example.test")
    helper = invite_and_login(app, owner, "kollege", "helper@example.test", assistant=True)
    assert plain.get("/api/assistant/inbox").status_code == 403
    assert plain.get("/api/me").json()["user"]["assistant"] is False

    # the colleague with assistant must take the project over first
    assert helper.post(f"/api/projects/{de}/assistant/pruefen").status_code == 403
    assert helper.get(f"/api/projects/{de}").json()["can_claim"] is True
    assert helper.post(f"/api/projects/{de}/claim").json() == {"ok": True}
    assert plain.post(f"/api/projects/{de}/claim").status_code == 409  # already in someone's CRM
    detail = helper.get(f"/api/projects/{de}").json()
    assert detail["can_work"] and detail["assignee"] == "Kollege"
    # someone else sees who works on it, but not the assistant data
    other = plain.get(f"/api/projects/{de}").json()
    assert other["assignee"] == "Kollege" and "dossier" not in other

    # the assistant writes with the colleague's own sender profile and language
    helper.put("/api/me/language", json={"language": "en"})
    helper.put("/api/profile", json={"name": "Helper", "company": "Junckers DK"})
    from test_assistant import dossier
    fake.messages.created = [([search_result("https://stadt-a.de/hochbau"), text("Research")], "end_turn")]
    fake.messages.parsed = [dossier()]
    pipeline.verify_and_plan(app.state.hr.db, app.state.hr.ai, de)
    prompt = fake.messages.calls[-1][1]["messages"][0]["content"]
    assert "Junckers DK" in prompt and "Englisch" in prompt, prompt[:600]
    assert helper.get("/api/assistant/inbox").json()["drafts"]
    assert owner.get("/api/assistant/inbox").json()["drafts"] == []  # the owner's inbox holds only his own


def test_owner_sets_regions_assistant_and_assignment(app, owner):
    de, br = projects(app)
    colleague = invite_and_login(app, owner, "kollege", "k@example.test")
    user_id = next(u["id"] for u in owner.get("/api/users").json() if u["email"] == "k@example.test")
    assert owner.post(f"/api/projects/{br}/assign", json={"user_id": user_id}).status_code == 400  # not their region
    owner.patch(f"/api/users/{user_id}", json={"regions": ["dach", "latam"], "assistant": True})
    assert len(colleague.get("/api/projects").json()) == 2
    assert owner.post(f"/api/projects/{br}/assign", json={"user_id": user_id}).json() == {"ok": True}
    assert colleague.get(f"/api/projects/{br}").json()["can_work"] is True
    # taking the assistant away keeps the projects in the colleague's CRM, only the assistant goes
    owner.patch(f"/api/users/{user_id}", json={"assistant": False})
    detail = colleague.get(f"/api/projects/{br}").json()
    assert detail["in_crm"] and detail["can_work"] is False and detail["can_edit"]
    assert owner.patch(f"/api/users/{user_id}", json={"regions": []}).status_code == 400


def test_registration_needs_a_region_and_mail_names_it(app, owner):
    from fastapi.testclient import TestClient
    c = TestClient(app, headers={"x-hallenradar": "1"})
    body = {"name": "Ana", "email": "ana@example.test", "password": "ein-langes-passwort", "language": "da"}
    assert c.post("/api/register", json=body).status_code == 400
    assert c.post("/api/register", json={**body, "region": "latam"}).status_code == 200
    (mail,) = app.state.hr.db.all("SELECT * FROM outbox")
    assert "Zentralamerika, Karibik & Südamerika" in mail["body"]
    user_id = next(u["id"] for u in owner.get("/api/users").json() if not u["approved"])
    owner.post(f"/api/users/{user_id}/approve", json={"assistant": True})
    confirmation = app.state.hr.db.one("SELECT subject FROM outbox WHERE recipient='ana@example.test'")
    assert confirmation["subject"] == "Din adgang til JSCAN er godkendt"  # in the registrant's language
