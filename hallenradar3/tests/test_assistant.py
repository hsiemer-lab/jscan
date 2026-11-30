from datetime import date

from conftest import invite_and_login, search_result, text

from app.assistant import pipeline
from app.search.merge import upsert


def dossier(verified=True):
    return {
        "verified": verified, "confidence": 85, "verification_note": "Ratsbeschluss vom März.",
        "project": {"title": "Neubau Dreifeldhalle A", "segment": "sport", "kind": "neubau", "city": "Stadt A", "region": "Bayern",
                    "client_org": "Stadt A", "architect": "Büro B", "stage": "planung", "size": "Dreifeldhalle",
                    "budget": "8 Mio. EUR", "timeline": "Ausschreibung Q2/2027", "summary": "Belegt.", "relevance": 85},
        "analysis": {"fit": "gut", "opportunity": "1.200 m²", "decision_timing": "LV durch Büro B", "risks": "Budget",
                     "open_questions": ["Wer ist Fachplaner?"]},
        "decision_makers": [
            {"name": "Erika Muster", "role": "Leiterin Hochbauamt", "organisation": "Stadt A", "email": "e.muster@stadt-a.de",
             "phone": "", "source_url": "https://stadt-a.de/hochbau", "why": "Projektleitung"},
            {"name": "Erfundener Kontakt", "role": "Chef", "organisation": "X", "email": "x@x.de",
             "phone": "", "source_url": "https://erfunden.example", "why": "?"},
        ],
        "strategy_summary": "Früh mit dem Architekten sprechen.",
        "steps": [{"order": 1, "when": "sofort", "who": "Büro B", "channel": "email", "action": "Planungshilfe anbieten"}],
        "drafts": [
            {"channel": "email", "recipient_name": "Erika Muster", "recipient_email": "e.muster@stadt-a.de",
             "subject": "Sporthalle A – Bodenplanung", "body": "Guten Tag Frau Muster, …", "suggested_date": "2026-11-25"},
            {"channel": "email", "recipient_name": "Erfundener Kontakt", "recipient_email": "x@x.de",
             "subject": "Hallo", "body": "…", "suggested_date": ""},
        ],
    }


def make_project(app):
    project_id, _ = upsert(app.state.hr.db, "DE", {"title": "Neubau Dreifeldhalle A", "city": "Stadt A", "relevance": 80},
                           ["https://stadt-a.de/halle"], "websuche")
    return project_id


def test_verify_keeps_only_sourced_people_and_addresses(app, owner, fake):
    project_id = make_project(app)
    fake.messages.created = [([search_result("https://stadt-a.de/hochbau"), text("Recherche")], "end_turn")]
    fake.messages.parsed = [dossier()]
    pipeline.verify_and_plan(app.state.hr.db, app.state.hr.ai, project_id)
    p = owner.get(f"/api/projects/{project_id}").json()
    assert p["status"] == "strategie" and p["architect"] == "Büro B"
    assert [c["name"] for c in p["contacts"]] == ["Erika Muster"]
    assert [m["name"] for m in p["dossier"]["decision_makers"]] == ["Erika Muster"]
    recipients = sorted(d["recipient"] for d in p["drafts"])
    assert recipients == ["", "e.muster@stadt-a.de"]  # the invented address is not carried over
    assert fake.messages.calls[0][1]["output_config"] == {"effort": "high"}


def test_colleague_does_not_see_assistant_data(app, owner, fake):
    project_id = make_project(app)
    colleague = invite_and_login(app, owner, "kollege", "k@example.test")
    p = colleague.get(f"/api/projects/{project_id}").json()
    assert "dossier" not in p and p["drafts"] == [] and "handoff_note" not in p  # only their own mails
    assert colleague.post(f"/api/projects/{project_id}/notes", json={"text": "Kenne den Architekten"}).status_code == 200
    assert colleague.post(f"/api/projects/{project_id}/assistant/pruefen").status_code == 403


def test_handoff_followup_and_draft_lifecycle(app, owner, fake):
    project_id = make_project(app)
    assert owner.post(f"/api/projects/{project_id}/handoff", json={"action": "termin"}).json() == {"ok": True}
    assert owner.get("/api/assistant/inbox").json()["appointments"][0]["id"] == project_id
    today = date.today().isoformat()
    owner.post(f"/api/projects/{project_id}/handoff",
               json={"action": "zurueck", "date": today, "note": "Gutes Gespräch, Muster vor Ort schicken."})
    db = app.state.hr.db
    assert pipeline.due_followups(db) == [project_id]

    fake.messages.created = [([search_result("https://stadt-a.de/news"), text("Ausschreibung veröffentlicht")], "end_turn")]
    fake.messages.parsed = [{"news": "Ausschreibung veröffentlicht", "stage": "ausschreibung", "recommendation": "Jetzt nachfassen.",
                             "draft": {"channel": "email", "recipient_name": "Niemand", "recipient_email": "neu@unbekannt.de",
                                       "subject": "Nachfrage", "body": "Guten Tag …", "suggested_date": today}}]
    pipeline.follow_up(db, app.state.hr.ai, project_id)
    assert "Übergabenotiz des Inhabers:\nGutes Gespräch" in fake.messages.calls[-1][1]["messages"][0]["content"]
    p = owner.get(f"/api/projects/{project_id}").json()
    assert p["followup_at"] is None and p["stage"] == "ausschreibung"
    draft = p["drafts"][0]
    assert draft["purpose"] == "nachfassen" and draft["recipient"] == ""  # unknown address not trusted
    assert pipeline.due_followups(db) == []

    # the server never sends e-mail; the draft is opened in Outlook and then marked as sent
    owner.patch(f"/api/drafts/{draft['id']}", json={"recipient": "e.muster@stadt-a.de"})
    assert owner.post(f"/api/drafts/{draft['id']}/send").status_code == 404
    assert owner.post(f"/api/drafts/{draft['id']}/erledigt").json() == {"ok": True}
    assert owner.post(f"/api/drafts/{draft['id']}/erledigt").status_code == 400
    assert owner.get("/api/assistant/inbox").json()["drafts"] == []


def test_follow_up_ends_quietly_when_project_was_removed_meanwhile(app, owner, fake, monkeypatch):
    project_id = make_project(app)
    db = app.state.hr.db
    ai = app.state.hr.ai
    research = ai.research

    def remove_then_research(*args, **kwargs):  # "uninteressant" clicked while the assistant researches
        with db.tx() as conn:
            conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
        return research(*args, **kwargs)

    monkeypatch.setattr(ai, "research", remove_then_research)
    fake.messages.created = [([search_result("https://stadt-a.de/news"), text("Nichts Neues")], "end_turn")]
    fake.messages.parsed = [{"news": "", "stage": "unklar", "recommendation": "Abwarten.",
                             "draft": {"channel": "email", "recipient_name": "", "recipient_email": "",
                                       "subject": "Nachfrage", "body": "Guten Tag …", "suggested_date": ""}}]
    assert pipeline.follow_up(db, ai, project_id) == {}  # no FOREIGN KEY error
    assert db.all("SELECT * FROM drafts") == [] and db.all("SELECT * FROM notes") == []


def test_profile_and_key(owner, app):
    owner.put("/api/profile", json={"name": "Chef", "position": "Vertrieb", "evil": "x"})
    profile = owner.get("/api/profile").json()
    assert profile["name"] == "Chef" and "evil" not in profile and profile["company"] == "Junckers"
    assert owner.put("/api/ai-key", json={"key": "falsch"}).status_code == 502
    assert owner.put("/api/ai-key", json={"key": "sk-ant-test"}).status_code == 200
    assert (app.state.hr.settings.data_dir / ".anthropic-key").stat().st_mode & 0o077 == 0


def test_draft_recipients_are_filled_from_known_contacts():
    from app.assistant.pipeline import pick_recipient
    contacts = [{"id": 1, "name": "Erika Muster", "role": "Leiterin Hochbauamt", "organisation": "Stadt A", "email": "e.muster@stadt-a.de"},
                {"id": 2, "name": "", "role": "Vergabestelle", "organisation": "Stadt A", "email": "vergabe@stadt-a.de"},
                {"id": 3, "name": "Jan Plan", "role": "Architekt", "organisation": "Büro B", "email": ""}]
    assert pick_recipient(contacts, "Frau Dr. Erika Muster") == (1, "e.muster@stadt-a.de")
    assert pick_recipient(contacts, "Erika Muster (Hochbauamt)") == (1, "e.muster@stadt-a.de")
    assert pick_recipient(contacts, "Vergabestelle") == (2, "vergabe@stadt-a.de")
    assert pick_recipient(contacts, "Irgendwer", "E.MUSTER@stadt-a.de") == (1, "e.muster@stadt-a.de")
    assert pick_recipient(contacts, "Herr Jan Plan") == (3, "")          # known person, no public address
    assert pick_recipient(contacts, "Erfundener Kontakt", "x@x.de") == (None, "")  # never someone else's address


def test_contact_search_fills_open_drafts_without_address(app, owner):
    from app.assistant.pipeline import fill_open_drafts
    db = app.state.hr.db
    project_id = make_project(app)
    with db.tx() as conn:
        cid = conn.execute("INSERT INTO contacts (project_id, name, email) VALUES (?,?,?)", (project_id, "Erika Muster", "")).lastrowid
        conn.execute("INSERT INTO drafts (project_id, contact_id, purpose, channel, recipient, body, created) VALUES (?,?,?,?,?,?,?)",
                     (project_id, cid, "erstkontakt", "email", "", "Guten Tag", 1))
        conn.execute("UPDATE contacts SET email='e.muster@stadt-a.de' WHERE id=?", (cid,))
        fill_open_drafts(conn, project_id)
    assert db.one("SELECT recipient FROM drafts")["recipient"] == "e.muster@stadt-a.de"
