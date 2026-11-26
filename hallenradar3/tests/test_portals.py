import asyncio
from datetime import date, datetime
import json

import httpx

from conftest import invite_and_login, search_result, text

from app import digest
from app.scheduler import Scheduler, sweep_start
from app.search import engine, portals
from app.search.merge import upsert

portals.PAUSE = 0


def portal_transport(request: httpx.Request) -> httpx.Response:
    host, path = request.url.host, request.url.path
    if host == "api.ted.europa.eu":
        body = json.loads(request.content)
        assert "45212225" in body["query"] and "DEU AUT CHE" in body["query"]
        return httpx.Response(200, json={"notices": [
            {"publication-number": "1-2026", "notice-title": {"deu": "Deutschland – Bodenbelagsarbeiten – Neubau Sporthalle Ulm, Los 12 Sportboden"},
             "buyer-name": {"deu": ["Stadt Ulm"]}, "buyer-city": {"deu": ["Ulm"]}, "place-of-performance": ["DE144", "DEU"],
             "publication-date": "2026-11-18+01:00", "description-lot": {"deu": ["Schwingboden mit Parkett"]},
             "links": {"html": {"DEU": "https://ted.europa.eu/de/notice/-/detail/1-2026"}}},
            {"publication-number": "2-2026", "notice-title": {"deu": "Bodenbelag Verwaltungsgebäude"}, "place-of-performance": ["DEU"],
             "publication-date": "2026-11-18+01:00"},
            {"publication-number": "3-2026", "notice-title": {"deu": "Sanierung Hallenbad Sportzentrum"}, "place-of-performance": ["DEU"]}]})
    if host == "www.simap.ch":
        if request.url.params["search"] != "Turnhalle":
            return httpx.Response(200, json={"projects": [], "pagination": {}})
        return httpx.Response(200, json={"projects": [
            {"id": "p1", "publicationId": "pub1", "title": {"de": "Neubau Turnhalle Oberglatt"}, "publicationDate": date.today().isoformat(),
             "pubType": "tender", "projectSubType": "construction", "procOfficeName": {"de": "Gemeinde Oberglatt"},
             "orderAddress": {"city": {"de": "Oberglatt"}, "cantonId": "ZH"}},
            {"id": "p0", "publicationId": "pub0", "title": {"de": "Turnhalle alt"}, "publicationDate": "2020-01-01", "orderAddress": None}],
            "pagination": {"lastItem": "x"}})
    if host == "pncp.gov.br" and path.startswith("/api/consulta"):
        p = request.url.params
        if p["codigoModalidadeContratacao"] != "4" or p["dataInicial"] != date.today().strftime("%Y%m%d"):
            return httpx.Response(204)
        return httpx.Response(200, json={"totalPaginas": 1, "data": [
            {"numeroControlePNCP": "1-1-000148/2026", "objetoCompra": "Reforma do ginásio poliesportivo municipal",
             "orgaoEntidade": {"cnpj": "0878", "razaoSocial": "Município de Guarabira"}, "anoCompra": 2026, "sequencialCompra": 148,
             "unidadeOrgao": {"municipioNome": "Guarabira", "ufSigla": "PB"}, "dataPublicacaoPncp": date.today().isoformat() + "T00:00:00"},
            {"numeroControlePNCP": "9-9-000001/2026", "objetoCompra": "Pavimentação asfáltica da Rua A",
             "orgaoEntidade": {"cnpj": "1"}, "unidadeOrgao": {}}]})
    if host == "pncp.gov.br":
        if request.url.params["q"] != "ginásio":
            return httpx.Response(503)  # the keyword search is often throttled; must not break the run
        return httpx.Response(200, json={"items": [
            {"numero_controle_pncp": "1-1-000148/2026", "title": "Edital 11/2026", "description": "Reforma do ginásio poliesportivo municipal",
             "orgao_nome": "Município de Guarabira", "municipio_nome": "Guarabira", "uf": "PB", "item_url": "/compras/0878/2026/148",
             "createdAt": date.today().isoformat() + "T00:00:00"}]})
    if host == "www.datos.gov.co":
        assert "COLISEO" in request.url.params["$where"]
        return httpx.Response(200, json=[
            {"id_del_proceso": "CO1.REQ.1", "descripci_n_del_procedimiento": "CONSTRUCCION DEL COLISEO CUBIERTO MUNICIPAL",
             "entidad": "Alcaldía de Supía", "ciudad_entidad": "Supía", "fecha_de_publicacion_del": "2026-11-17T00:00:00",
             "urlproceso": {"url": "https://community.secop.gov.co/Public/Tendering/OpportunityDetail/Index?noticeUID=CO1.NTC.1"}},
            {"id_del_proceso": "CO1.REQ.2", "descripci_n_del_procedimiento": "SERVICIOS DE FISIOTERAPIA", "urlproceso": {"url": "https://x"}}])
    return httpx.Response(404)


def test_portals_are_fetched_filtered_and_judged(app, owner, fake):
    db, ai = app.state.hr.db, app.state.hr.ai
    verdicts = {"items": [
        {"index": i, "relevant": i != 1, "country": "",
         "project": {"title": f"Projekt {i}", "segment": "sport", "kind": "neubau", "city": "", "region": "", "client_org": "", "architect": "",
                     "stage": "ausschreibung", "size": "", "budget": "", "timeline": "", "summary": "", "relevance": 70}}
        for i in range(4)]}
    fake.messages.parsed = [verdicts]
    with httpx.Client(transport=httpx.MockTransport(portal_transport)) as client:
        result = portals.run(db, ai, client)
    assert result["error"] == ""
    assert fake.messages.calls[-1][1]["model"] == "claude-haiku-5-5" and "betas" not in fake.messages.calls[-1][1]
    items = db.all("SELECT portal, country, url, state FROM portal_items ORDER BY id")
    assert [(i["portal"], i["country"]) for i in items] == [("ted", "DE"), ("simap", "CH"), ("pncp", "BR"), ("secop", "CO")]
    assert items[2]["url"] == "https://pncp.gov.br/app/editais/0878/2026/148"
    assert [i["state"] for i in items] == ["übernommen", "irrelevant", "übernommen", "übernommen"]
    assert result == {"relevant": 3, "created": 3, "error": ""}
    sources = db.all("SELECT via FROM sources ORDER BY id")
    assert [s["via"] for s in sources] == ["ted", "pncp", "secop"]
    status = {p["key"]: p for p in owner.get("/api/runs").json()["portals"]}
    assert status["ted"]["taken"] == 1 and status["simap"]["error"] == ""

    # the next run only asks for new notices and stores nothing twice
    with httpx.Client(transport=httpx.MockTransport(portal_transport)) as client:
        portals.run(db, ai, client)
    assert len(db.all("SELECT id FROM portal_items")) == 4


def test_portal_failure_is_recorded(app):
    db = app.state.hr.db
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503))) as client:
        assert portals.poll(db, "ted", client) == 0
    assert portals.status(db)[0]["error"].startswith("Abruf fehlgeschlagen")


def test_rate_limit_keeps_what_was_found(app):
    db = app.state.hr.db
    def transport(request):
        if request.url.path.startswith("/api/consulta"):
            if request.url.params["dataInicial"] == date.today().strftime("%Y%m%d"):
                return httpx.Response(429, headers={"retry-after": "0"})
            return httpx.Response(200, json={"totalPaginas": 1, "data": [
                {"numeroControlePNCP": f"k-{request.url.params['dataInicial']}-{request.url.params['codigoModalidadeContratacao']}",
                 "objetoCompra": "Construção de quadra poliesportiva coberta", "orgaoEntidade": {"cnpj": "1"}, "unidadeOrgao": {}}]})
        return httpx.Response(503)
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        added = portals.poll(db, "pncp", client)
    assert added == 2 * portals.PNCP_MAX_DAYS
    status = {p["key"]: p for p in portals.status(db)}["pncp"]
    assert status["error"].startswith("Abruf unvollständig")
    assert db.one("SELECT value FROM settings WHERE key='portal:pncp'")["value"].find("since") == -1  # retried next time


def test_architect_angle_names_known_offices(app, fake):
    db, ai = app.state.hr.db, app.state.hr.ai
    upsert(db, "AT", {"title": "Sporthalle Graz", "city": "Graz", "architect": "Büro Beispiel ZT", "relevance": 80}, ["https://graz.at/x"], "websuche")
    fake.messages.created = [([search_result("https://a.at/1"), text("nichts Neues")], "end_turn")]
    fake.messages.parsed = [{"projects": []}]
    result = engine.run_slot(db, ai, "AT", "Steiermark", "architekten")
    prompt = fake.messages.calls[0][1]["messages"][0]["content"]
    assert "Büro Beispiel ZT" in prompt and "arching.at" in prompt and result["label"].endswith("Architekten und Wettbewerbe")
    fake.messages.created = [([search_result("https://a.at/1"), text("x")], "end_turn")]
    fake.messages.parsed = [{"projects": []}]
    engine.run_slot(db, ai, "AT", "Steiermark", "wohnungsbau")
    prompt = fake.messages.calls[-2][1]["messages"][0]["content"]
    assert "gemeinnützige Bauvereinigungen" in prompt and "Eigentumswohnungen" in prompt and "nur Projekte im Bereich Wohnungsbau" in prompt


def test_monthly_search_covers_every_slot_once(app, monkeypatch):
    state = app.state.hr
    assert sweep_start(datetime(2026, 12, 1, 1), 2) is None             # the 1st, before the search hour
    assert sweep_start(datetime(2026, 12, 3, 23), 2) == datetime(2026, 12, 1, 2)   # still finishing
    assert sweep_start(datetime(2026, 12, 9, 3), 2) is None             # window over
    assert sweep_start(datetime(2026, 11, 21, 3), 2) is None            # a Saturday is no longer search day
    assert sweep_start(datetime(2026, 12, 15, 3), 2, day=15) == datetime(2026, 12, 15, 2)
    ran = []
    monkeypatch.setattr(engine, "run_slot", lambda db, ai, c, r, m: ran.append((c, r, m)) or engine.mark_done(db, {"country": c, "region": r, "mode": m}) or {"error": "", "label": ""})
    monkeypatch.setattr(portals, "run", lambda db, ai: {})
    monkeypatch.setattr("app.search.alerts.run", lambda db, ai: {})
    scheduler = Scheduler(state)
    asyncio.run(scheduler.tick(datetime(2026, 11, 1, 21)))              # default: no automatic web search
    assert ran == []
    from dataclasses import replace
    state.settings = replace(state.settings, search_day=1)              # HALLENRADAR_SEARCH_DAY=1
    scheduler = Scheduler(state)
    asyncio.run(scheduler.tick(datetime(2026, 11, 1, 21)))              # a past 1st of the month, evening
    total = len(list(engine.slots())) * 4
    assert len(ran) == total and len(set(ran)) == total
    asyncio.run(scheduler.tick(datetime(2026, 11, 2, 10)))              # next day: nothing left
    assert len(ran) == total


def test_monday_mail_per_person_and_region(app, owner, fake):
    db = app.state.hr.db
    upsert(db, "DE", {"title": "Neubau Sporthalle Ulm", "city": "Ulm", "relevance": 80}, ["https://ulm.de/x"], "websuche")
    upsert(db, "BR", {"title": "Ginásio Curitiba", "city": "Curitiba", "relevance": 75}, ["https://pr.gov.br/g"], "pncp")
    upsert(db, "DE", {"title": "Vereinsheim mit Halle", "city": "Ulm-Nord", "relevance": 10}, ["https://ulm.de/y"], "websuche")
    dach = invite_and_login(app, owner, "kollege", "dach@example.test", regions=["dach"])
    latam = invite_and_login(app, owner, "kollege", "latam@example.test", regions=["latam"])
    latam.put("/api/me/language", json={"language": "da"})
    off = invite_and_login(app, owner, "kollege", "off@example.test")
    off.put("/api/me/weekly-mail", json={"weekly_mail": False})
    invite_and_login(app, owner, "kunde", "kunde@example.test")

    assert owner.post("/api/digest/send").json() == {"queued": 3}
    mails = {m["recipient"]: m for m in db.all("SELECT recipient, subject, body FROM outbox")}
    assert set(mails) == {"chef@example.test", "dach@example.test", "latam@example.test"}
    assert "Neubau Sporthalle Ulm" in mails["dach@example.test"]["body"] and "Curitiba" not in mails["dach@example.test"]["body"]
    assert mails["latam@example.test"]["subject"] == "JSCAN: 1 nye projekter i din region"
    assert "Vereinsheim" not in mails["chef@example.test"]["body"]       # below the relevance threshold
    assert "https://test.example/#projekt/" in mails["chef@example.test"]["body"]
    # nothing new since the last mail: nobody gets an empty mail
    assert digest.send(db, None, app.state.hr.settings) == 0


def test_complete_search_only_by_hand_with_estimate_and_stop(app, owner, monkeypatch):
    import time
    ran = []
    monkeypatch.setattr(engine, "run_slot", lambda db, ai, c, r, m: ran.append((c, r, m)) or engine.mark_done(db, {"country": c, "region": r, "mode": m}) or {"error": "", "label": ""})
    est = owner.get("/api/runs").json()["estimate"]
    assert est["slots"] == len(list(engine.slots())) * 4 and est["usd"] is None   # no experience yet
    assert owner.post("/api/search/sweep").json()["started"] is True
    for _ in range(100):
        if app.state.hr.jobs.get("suche-komplett") != "läuft":
            break
        time.sleep(0.05)
    assert len(ran) == est["slots"] and app.state.hr.jobs["suche-komplett"] == "fertig"
    assert owner.post("/api/search/stop").json() == {"ok": True}
    colleague = invite_and_login(app, owner, "kollege", "k@example.test")
    assert colleague.post("/api/search/sweep").status_code == 403 and colleague.post("/api/search/stop").status_code == 403
