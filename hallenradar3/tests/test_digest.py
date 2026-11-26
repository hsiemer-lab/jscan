"""Monday mail: grouped by segment, with contacts, own follow-ups, chosen segments, HTML and preview."""
from datetime import date, timedelta

from conftest import invite_and_login

from app import digest, notify
from app.search.merge import upsert


def setup(app):
    db = app.state.hr.db
    halle, _ = upsert(db, "DE", {"title": "Dreifeldhalle Ulm", "city": "Ulm", "segment": "sport", "relevance": 80}, ["https://u.de/1"], "ted")
    upsert(db, "DE", {"title": "Hotel Bellevue Umbau", "city": "Köln", "segment": "gewerblich", "relevance": 70}, ["https://k.de/1"], "websuche")
    with db.tx() as conn:
        conn.execute("INSERT INTO contacts (project_id, name, role, organisation, is_primary) VALUES (?,?,?,?,1)",
                     (halle, "Anna Plan", "Architektin", "Plan GmbH"))
    return halle


def test_mail_groups_segments_with_contacts_and_follows_the_persons_choice(app, owner):
    db = app.state.hr.db
    setup(app)
    sport_only = invite_and_login(app, owner, "kollege", "sport@example.test")
    assert sport_only.put("/api/me/weekly-mail", json={"segments": ["sport"]}).status_code == 200
    assert sport_only.put("/api/me/weekly-mail", json={"segments": []}).status_code == 400
    assert digest.send(db, None, app.state.hr.settings) == 2
    mails = {m["recipient"]: m for m in db.all("SELECT * FROM outbox")}
    chef = mails["chef@example.test"]
    assert "SPORT (1)" in chef["body"] and "GEWERBLICH (1)" in chef["body"]
    assert "Ansprechpartner: Anna Plan · Architektin · Plan GmbH" in chef["body"]
    assert "Ansprechpartner wird beim Öffnen gesucht" in chef["body"]
    assert "class=\"tile\"" in chef["html"] and "Anna Plan" in chef["html"] and "#projekt/" in chef["html"]
    assert "Hotel" not in mails["sport@example.test"]["body"]


def test_follow_ups_due_come_even_without_new_projects(app, owner):
    db = app.state.hr.db
    halle = setup(app)
    digest.send(db, None, app.state.hr.settings)  # first mail moves the window
    with db.tx() as conn:
        conn.execute("DELETE FROM outbox")
        conn.execute("UPDATE projects SET assigned_to=1, followup_at=? WHERE id=?", ((date.today() + timedelta(days=3)).isoformat(), halle))
    assert digest.send(db, None, app.state.hr.settings) == 1
    mail = db.one("SELECT * FROM outbox")
    assert mail["subject"].startswith("JSCAN: deine Woche") and "Dein CRM diese Woche" in mail["body"]
    assert "Dreifeldhalle Ulm – nachfassen ab" in mail["body"]


def test_preview_goes_only_to_the_owner_and_keeps_the_window(app, owner):
    db = app.state.hr.db
    setup(app)
    invite_and_login(app, owner, "kollege", "k@example.test")
    assert owner.post("/api/digest/preview").json() == {"to": "chef@example.test"}
    (mail,) = db.all("SELECT * FROM outbox")
    assert mail["recipient"] == "chef@example.test" and mail["subject"].startswith("[Vorschau] JSCAN: 2 neue Projekte")
    assert digest.last_sent(db) == 0
    assert digest.send(db, None, app.state.hr.settings) == 2  # the real mail still covers everything


def test_html_part_is_sent_alongside_the_text(app, monkeypatch):
    sent = []
    monkeypatch.setattr(notify.smtplib, "SMTP_SSL", lambda *a, **k: Fake(sent))
    from dataclasses import replace
    settings = replace(app.state.hr.settings, smtp_host="smtp.example", smtp_user="u", smtp_password="p", smtp_from="jscan@example.test")
    notify.enqueue(app.state.hr.db, "a@example.test", "Betreff", "Text", html="<p>HTML</p>")
    assert notify.deliver(app.state.hr.db, settings) == 1
    message = sent[0]
    assert message.is_multipart() and [p.get_content_type() for p in message.iter_parts()] == ["text/plain", "text/html"]


class Fake:
    def __init__(self, sent):
        self.sent = sent

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def login(self, *a):
        pass

    def send_message(self, message):
        self.sent.append(message)


def test_mails_name_countries_and_regions_in_the_readers_language(app, owner):
    from app.regions import country_name, region_name
    assert country_name("DE", "en") == "Germany" and country_name("DE", "da") == "Tyskland" and country_name("DE") == "Deutschland"
    assert region_name("latam", "en") == "Central America, Caribbean & South America"
    db = app.state.hr.db
    setup(app)
    owner.put("/api/me/language", json={"language": "en"})
    digest.send(db, None, app.state.hr.settings)
    mail = db.one("SELECT body, html FROM outbox")
    assert "Ulm, Germany" in mail["body"] and "Deutschland" not in mail["html"] and "Relevance" in mail["body"]


def test_evening_run_and_morning_mail_whenever_there_are_new_projects(app, owner, monkeypatch):
    import asyncio
    from datetime import datetime
    from app.scheduler import Scheduler
    from app.search import alerts, portals
    calls = []
    monkeypatch.setattr(alerts, "run", lambda db, ai: calls.append("alerts") or {})
    monkeypatch.setattr(portals, "run", lambda db, ai: calls.append("portale") or {})
    scheduler = Scheduler(app.state.hr)
    asyncio.run(scheduler.tick(datetime(2026, 12, 2, 15)))   # afternoon: nothing
    assert calls == []
    asyncio.run(scheduler.tick(datetime(2026, 12, 2, 20, 5)))  # evening run
    assert calls == ["alerts", "portale"]
    asyncio.run(scheduler.tick(datetime(2026, 12, 2, 20, 15)))  # once per evening
    assert calls == ["alerts", "portale"]

    db = app.state.hr.db
    setup(app)  # two new projects
    asyncio.run(scheduler.tick(datetime(2026, 12, 3, 7, 5)))    # Thursday morning: mail because of new projects
    assert [m["subject"] for m in db.all("SELECT subject FROM outbox")] == ["JSCAN: 2 neue Projekte in deiner Region"]
    # only follow-ups, no new projects: no mail on a Friday, but on Monday
    with db.tx() as conn:
        conn.execute("DELETE FROM outbox")
        conn.execute("UPDATE projects SET assigned_to=1, followup_at='2026-11-27'")
    asyncio.run(scheduler.tick(datetime(2026, 12, 4, 7, 5)))
    assert db.all("SELECT * FROM outbox") == []
    asyncio.run(scheduler.tick(datetime(2026, 12, 7, 7, 5)))
    assert db.one("SELECT subject FROM outbox")["subject"].startswith("JSCAN: deine Woche")
