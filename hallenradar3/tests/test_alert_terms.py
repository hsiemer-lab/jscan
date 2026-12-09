"""Many alerts at once: search terms JSCAN polls on Google News, and Google Alerts feeds."""
from urllib.parse import parse_qs, urlsplit

import httpx

from conftest import invite_and_login

from app.search import alerts

NEWS = """<?xml version="1.0"?><rss><channel><title>x</title>
<item><title>Stadt Ulm beschließt Neubau einer Dreifeldhalle</title><link>https://news.google.com/rss/articles/abc</link>
<guid>abc</guid><description>Der Gemeinderat hat den Bau beschlossen.</description><pubDate>Fri, 20 Nov 2026 08:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_owner_creates_many_alerts_at_once(app, owner):
    lines = "Ausschreibung [Stadt] Sporthalle\nNeubau Dreifeldhalle\n\nAusschreibung Sporthalle\nxy\nhttps://www.google.de/alerts/feeds/123/456\nhttp://unsicher.example/feed"
    r = owner.post("/api/feeds/bulk", json={"lines": lines, "market": "AT"}).json()
    assert r["added"][:2] == ["Ausschreibung Sporthalle", "Neubau Dreifeldhalle"] and len(r["added"]) == 3
    assert any("gibt es schon" in s for s in r["skipped"]) and any("zu kurz" in s for s in r["skipped"])
    assert any("keine https-Adresse" in s for s in r["skipped"])
    feeds = {f["label"]: f for f in owner.get("/api/feeds").json()}
    term = feeds["Ausschreibung Sporthalle"]
    q = parse_qs(urlsplit(term["url"]).query)
    assert term["market"] == "AT" and q["gl"] == ["AT"] and q["q"] == ["Ausschreibung Sporthalle when:30d"]
    google = next(f for f in feeds.values() if not f["query"])
    assert google["url"] == "https://www.google.de/alerts/feeds/123/456"

    assert owner.patch(f"/api/feeds/{term['id']}", json={"active": False}).status_code == 200
    assert next(f for f in owner.get("/api/feeds").json() if f["id"] == term["id"])["active"] == 0
    assert owner.post("/api/feeds/bulk", json={"lines": "x y z", "market": "XX"}).status_code == 400
    colleague = invite_and_login(app, owner, "kollege", "k@example.test")
    assert colleague.post("/api/feeds/bulk", json={"lines": "Sporthalle", "market": "DE"}).status_code == 403


def test_search_term_hits_are_judged_with_their_market(app, owner, fake):
    db = app.state.hr.db
    owner.post("/api/feeds/bulk", json={"lines": "Neubau Dreifeldhalle", "market": "DE"})
    feed = db.one("SELECT * FROM alert_feeds")
    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, text=NEWS))) as client:
        assert alerts.poll_feed(db, feed, client) == 1
    fake.messages.parsed = [{"items": [{"index": 0, "relevant": True, "country": "DE", "project": {
        "title": "Neubau Dreifeldhalle Ulm", "segment": "sport", "kind": "neubau", "city": "Ulm", "region": "", "client_org": "Stadt Ulm",
        "architect": "", "stage": "beschluss", "size": "", "budget": "", "timeline": "", "summary": "", "relevance": 75}}]}]
    assert alerts.judge_pending(db, app.state.hr.ai) == {"relevant": 1, "created": 1}
    content = fake.messages.calls[-1][1]["messages"][0]["content"]
    assert '"markt": "Deutschland"' in content and '"suchbegriff": "Neubau Dreifeldhalle"' in content
    assert fake.messages.calls[-1][1]["model"] == "claude-haiku-5-5"  # hits are judged by the small model
    assert owner.get("/api/projects").json()[0]["title"] == "Neubau Dreifeldhalle Ulm"


def test_colleague_with_alerts_right_manages_alerts_and_claude_sorts_them(app, owner, fake):
    plain = invite_and_login(app, owner, "kollege", "plain@example.test")
    helper = invite_and_login(app, owner, "kollege", "alerts@example.test")
    uid = next(u["id"] for u in owner.get("/api/users").json() if u["email"] == "alerts@example.test")
    assert helper.post("/api/feeds/bulk", json={"lines": "Hotel Neubau", "market": "DE"}).status_code == 403
    owner.patch(f"/api/users/{uid}", json={"alerts_admin": True})
    assert helper.get("/api/me").json()["user"]["alerts_admin"] is True
    r = helper.post("/api/feeds/bulk", json={"lines": "Hotel Neubau Parkett\nAusschreibung Dreifeldhalle\nWohnquartier Baubeginn", "market": "DE"}).json()
    assert len(r["added"]) == 3
    feeds = {f["label"]: f for f in helper.get("/api/feeds").json()}
    # quick keyword guess at once, by whom it was created
    assert feeds["Hotel Neubau Parkett"]["segment"] == "gewerblich" and feeds["Wohnquartier Baubeginn"]["segment"] == "wohnungsbau"
    assert feeds["Ausschreibung Dreifeldhalle"]["created_by_name"] == "Kollege"
    # the web search stays visible but cannot be started; plain colleagues cannot touch alerts
    assert helper.get("/api/runs").status_code == 200 and helper.post("/api/search/run", json={}).status_code == 403
    assert plain.post("/api/alerts/run").status_code == 403
    assert plain.get("/api/me").json()["user"]["alerts_admin"] is False

    # Claude sorts into segment and topic, reusing topics
    ids = {f["label"]: f["id"] for f in feeds.values()}
    fake.messages.parsed = [{"items": [
        {"id": ids["Hotel Neubau Parkett"], "segment": "gewerblich", "topic": "Hotelprojekte"},
        {"id": ids["Ausschreibung Dreifeldhalle"], "segment": "sport", "topic": "Ausschreibungen Sporthallen"},
        {"id": ids["Wohnquartier Baubeginn"], "segment": "alle", "topic": "Wohnquartiere"}]}]
    assert alerts.classify(app.state.hr.db, app.state.hr.ai, "claude-haiku-5-5") == 3
    assert fake.messages.calls[-1][1]["model"] == "claude-haiku-5-5"
    sorted_ = {f["label"]: (f["segment"], f["topic"]) for f in helper.get("/api/feeds").json()}
    assert sorted_["Ausschreibung Dreifeldhalle"] == ("sport", "Ausschreibungen Sporthallen")
    assert sorted_["Wohnquartier Baubeginn"] == ("", "Wohnquartiere")
    assert alerts.classify(app.state.hr.db, app.state.hr.ai, "claude-haiku-5-5") == 0  # nothing left to sort
    owner.patch(f"/api/users/{uid}", json={"alerts_admin": False})
    assert helper.patch(f"/api/feeds/{ids['Wohnquartier Baubeginn']}", json={"active": False}).status_code == 403


def test_single_alert_can_be_tested_right_away(app, owner, monkeypatch):
    owner.post("/api/feeds/bulk", json={"lines": "Neubau Dreifeldhalle", "market": "DE"})
    feed = owner.get("/api/feeds").json()[0]
    real = httpx.Client

    def fake_client(*a, **k):
        return real(transport=httpx.MockTransport(lambda req: httpx.Response(200, text=NEWS)))
    monkeypatch.setattr(httpx, "Client", fake_client)
    r = owner.post(f"/api/feeds/{feed['id']}/test").json()
    assert r == {"new": 1, "items": 1, "error": ""}
    assert owner.post("/api/feeds/9999/test").status_code == 404


def test_alerts_are_told_apart_by_region_only(app, owner):
    r = owner.post("/api/feeds/bulk", json={"lines": "Neubau Sporthalle", "market": "alle", "region": "dach"}).json()
    assert r["added"] == ["Neubau Sporthalle"]
    r = owner.post("/api/feeds/bulk", json={"lines": "coliseo cubierto\nhttps://www.google.de/alerts/feeds/1/2", "market": "CO", "region": "latam"}).json()
    assert len(r["added"]) == 2
    feeds = owner.get("/api/feeds").json()
    dach = sorted(f["market"] for f in feeds if f["region"] == "dach")
    assert dach == ["AT", "CH", "DE"]                                   # one alert per country of the region
    assert {(f["label"], f["market"]) for f in feeds if f["region"] == "latam"} == {("coliseo cubierto", "CO"), ("Google Alert 2", "")}
    assert owner.post("/api/feeds/bulk", json={"lines": "x y z", "market": "DE", "region": "latam"}).status_code == 400
    google = next(f for f in feeds if not f["market"])
    assert owner.patch(f"/api/feeds/{google['id']}", json={"region": "dach"}).status_code == 200
    # colleagues see and create alerts only for their own region
    helper = invite_and_login(app, owner, "kollege", "alerts@example.test", regions=["dach"])
    uid = next(u["id"] for u in owner.get("/api/users").json() if u["email"] == "alerts@example.test")
    owner.patch(f"/api/users/{uid}", json={"alerts_admin": True})
    assert {f["region"] for f in helper.get("/api/feeds").json()} == {"dach"}
    assert helper.post("/api/feeds/bulk", json={"lines": "ginásio", "market": "BR", "region": "latam"}).status_code == 403


def test_saudi_and_nigeria_get_local_language_alerts(tmp_path, fake):
    from app.config import Settings
    from app.main import create_app
    from app.regions import COUNTRIES, REGIONS, countries_for
    from app.search import alerts
    app = create_app(Settings(data_dir=tmp_path, scheduler=False, origin="https://test.example", translate=False,
                              auto_contacts=False, auto_sort=False), ai_client=fake)
    db = app.state.hr.db
    feeds = db.all("SELECT region, market, query, url FROM alert_feeds")
    by = lambda region, market: [f for f in feeds if f["region"] == region and f["market"] == market]  # noqa: E731
    assert by("saudi", "SA") and by("saudi", "SA-en") and by("nigeria", "NG")
    arabic = by("saudi", "SA")[0]
    assert "hl=ar" in arabic["url"] and "gl=SA" in arabic["url"] and any("؀" <= ch <= "ۿ" for ch in arabic["query"])
    assert all("Saudi" in f["url"] for f in by("saudi", "SA-en"))  # English coverage is narrowed to Saudi Arabia
    assert all("gl=NG" in f["url"] for f in by("nigeria", "NG"))
    assert alerts.seed_defaults(db) == 0  # only once per region
    assert countries_for(["saudi", "nigeria"]) == ["SA", "NG"] and "ar" in COUNTRIES["SA"][1]
    assert set(REGIONS) >= {"dach", "latam", "saudi", "nigeria"}


def test_alerts_for_saudi_arabia_in_both_languages(owner):
    r = owner.post("/api/feeds/bulk", json={"lines": "مجمع رياضي", "market": "alle", "region": "saudi"}).json()
    assert r["added"] == ["مجمع رياضي"]
    markets = sorted(f["market"] for f in owner.get("/api/feeds").json() if f["region"] == "saudi")
    assert markets == ["SA", "SA-en"]
    assert owner.post("/api/feeds/bulk", json={"lines": "x y z", "market": "NG", "region": "saudi"}).status_code == 400
