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
