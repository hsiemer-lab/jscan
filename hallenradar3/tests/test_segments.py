"""Projects are tagged Sport / Wohnungsbau / Gewerblich and the search covers all three."""
from conftest import invite_and_login

from app.config import _modes
from app import digest
from app.search import portals
from app.search.engine import EXTRACT_SYSTEM, RESEARCH_SYSTEM
from app.search.merge import upsert


def test_projects_carry_a_segment_and_can_be_filtered(app, owner):
    db = app.state.hr.db
    upsert(db, "DE", {"title": "Dreifeldhalle Ulm", "city": "Ulm", "segment": "sport", "relevance": 80}, ["https://u.de/1"], "websuche")
    upsert(db, "DE", {"title": "Wohnquartier Am Hafen", "city": "Hamburg", "segment": "wohnungsbau", "relevance": 70}, ["https://h.de/1"], "websuche")
    hotel, _ = upsert(db, "AT", {"title": "Hotel Mozart Umbau", "city": "Salzburg", "segment": "gewerblich", "relevance": 75}, ["https://s.at/1"], "websuche")
    assert owner.get("/api/regions").json()["segments"] == {"sport": "Sport", "wohnungsbau": "Wohnungsbau", "gewerblich": "Gewerblich"}
    assert [p["title"] for p in owner.get("/api/projects?segment=wohnungsbau").json()] == ["Wohnquartier Am Hafen"]
    assert len(owner.get("/api/projects").json()) == 3
    # a wrong tag is corrected with one click
    assert owner.post(f"/api/projects/{hotel}/segment", json={"segment": "wohnungsbau"}).status_code == 200
    assert owner.get(f"/api/projects/{hotel}").json()["segment"] == "wohnungsbau"
    assert owner.post(f"/api/projects/{hotel}/segment", json={"segment": "garten"}).status_code == 400
    # hand-entered projects need a segment too
    assert owner.post("/api/projects", json={"title": "Konzertsaal", "country": "CH", "segment": "gewerblich"}).json()["created"]
    assert owner.post("/api/projects", json={"title": "X", "country": "CH", "segment": "garten"}).status_code == 400


def test_monday_mail_names_the_segment(app, owner):
    upsert(app.state.hr.db, "DE", {"title": "Wohnquartier Am Hafen", "segment": "wohnungsbau", "relevance": 70}, ["https://h.de/1"], "websuche")
    digest.send(app.state.hr.db, None, app.state.hr.settings)
    body = app.state.hr.db.one("SELECT body FROM outbox")["body"]
    assert "WOHNUNGSBAU (1)" in body and "Wohnquartier Am Hafen" in body


def test_search_scope_is_junckers_and_old_settings_still_work():
    for prompt in (RESEARCH_SYSTEM, EXTRACT_SYSTEM, portals.JUDGE_SYSTEM):
        assert "Junckers" in prompt and "wohnungsbau" in prompt and "Kunstrasen" in prompt
    assert _modes("projekte,kommunal,architekten") == ("sport", "wohnungsbau", "gewerblich", "architekten")
    assert _modes("sport,gewerblich") == ("sport", "gewerblich")
    assert _modes("") == ("sport", "wohnungsbau", "gewerblich", "architekten")


def test_portal_prefilter_takes_wood_flooring_lots_of_any_building():
    assert portals.relevant_text("Neubau Museum, Los 14 Parkettarbeiten")
    assert portals.relevant_text("Hotel, piso de madera en salones")
    assert portals.relevant_text("Neubau Sporthalle Gymnasium")
    assert not portals.relevant_text("Sanierung Hallenbad, Fliesenarbeiten")
    assert not portals.relevant_text("Straßenbau Los 2 Asphalt")


def test_counts_cover_the_whole_selection_and_the_list_loads_in_pages(app, owner):
    db = app.state.hr.db
    from app.db import now
    with db.tx() as conn:
        for i in range(620):
            country = "DE" if i < 600 else "BR"
            conn.execute("INSERT INTO projects (title, country, segment, relevance, first_seen, last_seen, updated, assigned_to) "
                         "VALUES (?,?,?,?,?,?,?,?)", (f"Halle {i}", country, "sport", 50, now() - (i % 10) * 86400, now(), now(),
                                                      1 if i < 3 else None))
    stats = owner.get("/api/projects/stats").json()
    assert stats == {"total": 620, "new7": 434, "mine": 3}
    assert len(owner.get("/api/projects").json()) == 500
    assert len(owner.get("/api/projects?offset=500").json()) == 120
    assert owner.get("/api/projects/stats?group=DACH").json()["total"] == 600
    assert owner.get("/api/projects/stats?country=BR").json()["total"] == 20


def test_puerto_rico_is_gone_and_lost_projects_are_hidden(app, owner, tmp_path, fake):
    from app.config import Settings
    from app.main import create_app
    from app.regions import COUNTRIES, REGIONS
    from app.search import engine
    assert "PR" not in COUNTRIES and "PR" not in REGIONS["latam"][1]
    assert not any(c == "PR" for c, _ in engine.slots())
    db = app.state.hr.db
    from app.db import now
    with db.tx() as conn:
        conn.execute("INSERT INTO projects (title, country, relevance, first_seen, last_seen, updated) VALUES ('Coliseo San Juan','PR',80,?,?,?)",
                     (now(), now(), now()))
    create_app(Settings(data_dir=app.state.hr.settings.data_dir, scheduler=False, translate=False, auto_contacts=False, auto_sort=False),
               ai_client=fake)  # restart cleans up
    assert db.one("SELECT COUNT(*) AS n FROM projects WHERE country='PR'")["n"] == 0

    won, _ = upsert(db, "DE", {"title": "Halle Gewonnen", "city": "A", "relevance": 80}, ["https://a.de/1"], "websuche")
    lost, _ = upsert(db, "DE", {"title": "Halle Verloren", "city": "B", "relevance": 80}, ["https://b.de/1"], "websuche")
    owner.post(f"/api/projects/{won}/claim"); owner.post(f"/api/projects/{lost}/claim")
    owner.post(f"/api/projects/{lost}/status", json={"status": "verloren"})
    owner.post(f"/api/projects/{won}/status", json={"status": "gewonnen"})
    titles = [p["title"] for p in owner.get("/api/projects").json()]
    assert "Halle Verloren" not in titles and "Halle Gewonnen" in titles
    assert [p["title"] for p in owner.get("/api/projects?status=verloren").json()] == ["Halle Verloren"]  # only via the filter
    assert owner.get("/api/projects/stats").json()["total"] == len(titles)
    assert [p["title"] for p in owner.get("/api/crm").json()["projects"]] == ["Halle Gewonnen"]
