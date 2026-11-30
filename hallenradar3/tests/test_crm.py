"""CRM, contact suggestions, first-contact mails, removing projects and revoking rights."""
from conftest import invite_and_login, search_result, text

from app.assistant import pipeline
from app.search.merge import upsert


def project(app, title="Neubau Dreifeldhalle Ulm", city="Ulm", url="https://ulm.de/halle"):
    project_id, _ = upsert(app.state.hr.db, "DE", {"title": title, "city": city, "relevance": 80}, [url], "websuche")
    return project_id


def contacts_result(primary=1):
    return {"contacts": [
        {"name": "", "role": "Hochbauamt", "organisation": "Stadt Ulm", "email": "hochbau@ulm.de", "phone": "",
         "source_url": "https://ulm.de/hochbau", "why": "Bauherr"},
        {"name": "Anna Plan", "role": "Projektarchitektin", "organisation": "Büro Plan", "email": "a.plan@plan.de", "phone": "0731 1",
         "source_url": "https://plan.de/team", "why": "schreibt das Leistungsverzeichnis"},
        {"name": "Erfunden", "role": "Chef", "organisation": "X", "email": "x@x.de", "phone": "",
         "source_url": "https://erfunden.example", "why": "?"}],
        "primary_index": primary, "note": "Architektin plant die Halle."}


def test_contact_search_suggests_the_right_person(app, owner, fake):
    pid = project(app)
    colleague = invite_and_login(app, owner, "kollege", "k@example.test")
    fake.messages.created = [([search_result("https://ulm.de/hochbau", "https://plan.de/team"), text("Recherche")], "end_turn")]
    fake.messages.parsed = [contacts_result()]
    pipeline.find_contacts(app.state.hr.db, app.state.hr.ai, pid)
    p = colleague.get(f"/api/projects/{pid}").json()  # every team member sees the contacts, no assistant needed
    assert [c["name"] or c["role"] for c in p["contacts"]] == ["Anna Plan", "Hochbauamt"]  # invented one dropped
    assert p["contacts"][0]["is_primary"] and p["contacts"][0]["why"] == "schreibt das Leistungsverzeichnis"
    assert p["contacts_checked"] > 0
    assert colleague.get("/api/projects").json()[0]["contacts"] == 2

    # a contact the team enters by hand survives a new search
    assert colleague.post(f"/api/projects/{pid}/contacts", json={"name": "Max Verein", "role": "Vorstand"}).status_code == 200
    fake.messages.created = [([search_result("https://ulm.de/hochbau"), text("Recherche")], "end_turn")]
    fake.messages.parsed = [{**contacts_result(0), "contacts": contacts_result()["contacts"][:1]}]
    pipeline.find_contacts(app.state.hr.db, app.state.hr.ai, pid)
    names = [c["name"] or c["role"] for c in colleague.get(f"/api/projects/{pid}").json()["contacts"]]
    assert names == ["Hochbauamt", "Max Verein"]
    assert pipeline.contact_candidates(app.state.hr.db, 10) == []


def test_contact_search_ends_quietly_when_project_was_removed_meanwhile(app, owner, fake, monkeypatch):
    pid = project(app)
    ai = app.state.hr.ai
    extract = ai.extract

    def remove_then_extract(*args, **kwargs):  # "uninteressant" clicked while the search is still running
        assert owner.post(f"/api/projects/{pid}/uninteressant").status_code == 200
        return extract(*args, **kwargs)

    monkeypatch.setattr(ai, "extract", remove_then_extract)
    fake.messages.created = [([search_result("https://ulm.de/hochbau", "https://plan.de/team"), text("Recherche")], "end_turn")]
    fake.messages.parsed = [contacts_result()]
    assert pipeline.find_contacts(app.state.hr.db, ai, pid) == []  # no FOREIGN KEY error
    assert app.state.hr.db.all("SELECT * FROM contacts WHERE project_id=?", (pid,)) == []


def test_first_mail_ends_quietly_when_project_was_removed_meanwhile(app, owner, fake, monkeypatch):
    pid = project(app)
    db = app.state.hr.db
    with db.tx() as conn:
        cid = conn.execute("INSERT INTO contacts (project_id, name, email, is_primary) VALUES (?,?,?,1)",
                           (pid, "Anna Plan", "a.plan@plan.de")).lastrowid
    ai = app.state.hr.ai
    extract = ai.extract

    def remove_then_extract(*args, **kwargs):  # "uninteressant" clicked while the mail is being written
        with db.tx() as conn:
            conn.execute("DELETE FROM projects WHERE id=?", (pid,))
        return extract(*args, **kwargs)

    monkeypatch.setattr(ai, "extract", remove_then_extract)
    fake.messages.parsed = [{"subject": "Dreifeldhalle Ulm", "body": "Sehr geehrte Frau Plan, …"}]
    assert pipeline.write_first_contact(db, ai, pid, cid, {"id": 1, "name": "Chef"}) is None  # no FOREIGN KEY error
    assert db.all("SELECT * FROM drafts") == []


def test_first_mail_keeps_the_address_when_the_contact_was_replaced(app, owner, fake, monkeypatch):
    pid = project(app)
    db = app.state.hr.db
    with db.tx() as conn:
        cid = conn.execute("INSERT INTO contacts (project_id, name, email, is_primary) VALUES (?,?,?,1)",
                           (pid, "Anna Plan", "a.plan@plan.de")).lastrowid
    ai = app.state.hr.ai
    extract = ai.extract

    def replace_then_extract(*args, **kwargs):  # a new contact search replaced the contacts meanwhile
        with db.tx() as conn:
            conn.execute("DELETE FROM contacts WHERE id=?", (cid,))
        return extract(*args, **kwargs)

    monkeypatch.setattr(ai, "extract", replace_then_extract)
    fake.messages.parsed = [{"subject": "Dreifeldhalle Ulm", "body": "Sehr geehrte Frau Plan, …"}]
    draft_id = pipeline.write_first_contact(db, ai, pid, cid, {"id": 1, "name": "Chef"})
    draft = db.one("SELECT * FROM drafts WHERE id=?", (draft_id,))
    assert draft["contact_id"] is None and draft["recipient"] == "a.plan@plan.de"


def test_first_mail_puts_the_project_into_the_crm(app, owner, fake):
    pid = project(app)
    db = app.state.hr.db
    with db.tx() as conn:
        cid = conn.execute("INSERT INTO contacts (project_id, name, role, organisation, email, is_primary) VALUES (?,?,?,?,?,1)",
                           (pid, "Anna Plan", "Architektin", "Büro Plan", "a.plan@plan.de")).lastrowid
    anna = invite_and_login(app, owner, "kollege", "anna@example.test")
    ben = invite_and_login(app, owner, "kollege", "ben@example.test")
    anna.put("/api/profile", json={"name": "Anna Vertrieb", "phone": "+49 1"})
    fake.messages.parsed = [{"subject": "Dreifeldhalle Ulm – Sportboden", "body": "Sehr geehrte Frau Plan, …"}]
    draft = anna.post(f"/api/projects/{pid}/contacts/{cid}/mail").json()
    assert draft["recipient"] == "a.plan@plan.de" and draft["subject"].startswith("Dreifeldhalle")
    prompt = fake.messages.calls[-1][1]["messages"][0]["content"]
    assert "Anna Vertrieb" in prompt and "Neubau Dreifeldhalle Ulm" in prompt and "Architektin" in prompt

    crm = anna.get("/api/crm").json()["projects"]
    assert [p["id"] for p in crm] == [pid] and crm[0]["contact_name"] == "Anna Plan" and crm[0]["open_drafts"] == 1
    # a colleague sees who works on it and cannot write to the same person
    other = ben.get(f"/api/projects/{pid}").json()
    assert other["busy_with"] == "Kollege" and other["drafts"] == []
    assert ben.post(f"/api/projects/{pid}/contacts/{cid}/mail").status_code == 409
    assert ben.post(f"/api/drafts/{draft['id']}/erledigt").status_code == 403

    # the writer sends it from Outlook and marks it; status follows
    assert anna.post(f"/api/drafts/{draft['id']}/erledigt").status_code == 200
    assert anna.get(f"/api/projects/{pid}").json()["status"] == "kontaktiert"
    assert anna.post(f"/api/projects/{pid}/status", json={"status": "termin"}).status_code == 200
    assert ben.post(f"/api/projects/{pid}/status", json={"status": "verloren"}).status_code == 403

    # out of the CRM: free again for the team
    assert anna.post(f"/api/projects/{pid}/release").status_code == 200
    assert anna.get("/api/crm").json()["projects"] == []
    assert ben.post(f"/api/projects/{pid}/claim").status_code == 200


def test_uninteresting_projects_are_removed_and_never_come_back(app, owner, fake):
    pid = project(app)
    colleague = invite_and_login(app, owner, "kollege", "k@example.test")
    assert colleague.post(f"/api/projects/{pid}/uninteressant", json={"reason": "nur Kunstrasen"}).status_code == 200
    assert colleague.get(f"/api/projects/{pid}").status_code == 404
    db = app.state.hr.db
    # neither the same link nor the same project under another link is stored again
    assert upsert(db, "DE", {"title": "Neubau Dreifeldhalle Ulm", "city": "Ulm"}, ["https://ulm.de/halle?ref=x"], "websuche") == (None, False)
    assert upsert(db, "DE", {"title": "Dreifeldhalle Ulm Neubau", "city": "Ulm"}, ["https://zeitung.de/1"], "websuche") == (None, False)
    assert upsert(db, "DE", {"title": "Sporthalle Biberach", "city": "Biberach"}, ["https://b.de/1"], "websuche")[1] is True
    blocked = owner.get("/api/blocked").json()
    assert blocked[0]["title"] == "Neubau Dreifeldhalle Ulm" and blocked[0]["reason"] == "nur Kunstrasen"
    # the owner can let it in again
    owner.delete(f"/api/blocked/{blocked[0]['id']}")
    assert upsert(db, "DE", {"title": "Neubau Dreifeldhalle Ulm", "city": "Ulm"}, ["https://ulm.de/halle"], "websuche")[1] is True


def test_project_in_a_colleagues_crm_cannot_be_removed_by_others(app, owner):
    pid = project(app)
    anna = invite_and_login(app, owner, "kollege", "anna@example.test")
    ben = invite_and_login(app, owner, "kollege", "ben@example.test")
    anna.post(f"/api/projects/{pid}/claim")
    assert ben.post(f"/api/projects/{pid}/uninteressant").status_code == 409
    assert owner.post(f"/api/projects/{pid}/uninteressant").status_code == 200


def test_owner_revokes_rights_and_deletes_colleagues(app, owner):
    pid = project(app)
    colleague = invite_and_login(app, owner, "kollege", "k@example.test", assistant=True)
    user_id = next(u["id"] for u in owner.get("/api/users").json() if u["email"] == "k@example.test")
    colleague.post(f"/api/projects/{pid}/claim")
    owner.patch(f"/api/users/{user_id}", json={"assistant": False, "court_buddy": False})
    assert colleague.get("/api/assistant/inbox").status_code == 403
    assert owner.post(f"/api/users/{user_id}/active", json={"active": False}).status_code == 200
    assert colleague.get("/api/projects").status_code == 401  # blocked: signed out at once
    assert owner.request("DELETE", f"/api/users/{user_id}", json={"name": "Falsch"}).status_code == 400
    assert owner.request("DELETE", f"/api/users/{user_id}", json={"name": "Kollege"}).status_code == 200
    assert app.state.hr.db.one("SELECT assigned_to FROM projects WHERE id=?", (pid,))["assigned_to"] is None
    assert all(u["email"] != "k@example.test" for u in owner.get("/api/users").json())


def test_contact_search_digs_into_the_architects_office(app, owner, fake):
    db = app.state.hr.db
    pid = project(app)
    # first pass: the office is named in the sources, but no address was found yet
    fake.messages.created = [([search_result("https://ulm.de/rat"), text("Planung durch Büro Plan Architekten")], "end_turn"),
                             ([search_result("https://plan-architekten.de/impressum", "https://plan-architekten.de/team"),
                               text("Impressum: Anna Plan, info@plan-architekten.de")], "end_turn")]
    fake.messages.parsed = [
        {"contacts": [{"name": "", "role": "Architekturbüro", "organisation": "Plan Architekten", "email": "", "phone": "",
                       "source_url": "https://ulm.de/rat", "why": "plant die Halle"}],
         "primary_index": 0, "note": "Adresse fehlt", "architect_office": "Plan Architekten", "office_website": "https://plan-architekten.de"},
        {"contacts": [{"name": "Anna Plan", "role": "Inhaberin", "organisation": "Plan Architekten", "email": "info@plan-architekten.de",
                       "phone": "0731 1", "source_url": "https://plan-architekten.de/impressum", "why": "Inhaberin des Planungsbüros"}],
         "primary_index": 0, "note": "", "architect_office": "Plan Architekten", "office_website": "https://plan-architekten.de"}]
    pipeline.find_contacts(db, app.state.hr.ai, pid)
    research_calls = [c for c in fake.messages.calls if c[0] == "create"]
    assert len(research_calls) == 2 and "Planungsbüro: Plan Architekten" in research_calls[1][1]["messages"][0]["content"]
    assert "Impressum" in research_calls[0][1]["system"]
    contacts = owner.get(f"/api/projects/{pid}").json()["contacts"]
    assert contacts[0]["email"] == "info@plan-architekten.de" and contacts[0]["source_url"] == "https://plan-architekten.de/impressum"
    assert db.one("SELECT architect FROM projects WHERE id=?", (pid,))["architect"] == "Plan Architekten"
