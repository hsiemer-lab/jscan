"""Contact search: JSCAN reads office websites itself and keeps only addresses that really stand on the page."""
from conftest import search_result, text

from app.assistant import pipeline
from app.search import contactpages
from app.search.merge import upsert

SITE = {
    "https://plan-architekten.de/": """<html><body><h1>Plan Architekten</h1>
        <a href="/team">Team</a> <a href="/impressum">Impressum</a> <a href="https://other.example/">Partner</a>
        <script>var x="fake@fake.de"</script></body></html>""",
    "https://plan-architekten.de/impressum": """<html><body><p>Inhaberin: Dipl.-Ing. Anna Plan</p>
        <p>Telefon: +49 (0)731 / 12 34 56</p><a href="mailto:info@plan-architekten.de">Mail</a></body></html>""",
    "https://plan-architekten.de/team": """<html><body><li>Anna Plan, Partnerin – a.plan [at] plan-architekten.de</li>
        <li>Jan Bau, Projektleitung</li></body></html>""",
}


def serve(pages, calls=None):
    def fetch(url):
        if calls is not None:
            calls.append(url)
        url = url if url in pages else url.rstrip("/")
        return (url, pages[url]) if url in pages else None
    return fetch


def test_reading_and_checking_pages(monkeypatch):
    calls = []
    monkeypatch.setattr(contactpages, "fetch", serve(SITE, calls))
    pages = contactpages.office_pages("plan-architekten.de")
    assert [p.url for p in pages] == ["https://plan-architekten.de/", "https://plan-architekten.de/impressum",
                                      "https://plan-architekten.de/team"]  # imprint first, other domains never
    assert "https://other.example/" not in calls
    assert "fake@fake.de" not in pages[0].text  # scripts are not page text
    imprint, team = pages[1].text, pages[2].text
    assert contactpages.email_on(imprint, "INFO@plan-architekten.de")  # from the mailto link
    assert contactpages.email_on(team, "a.plan@plan-architekten.de")   # written as [at]
    assert not contactpages.email_on(team, "j.bau@plan-architekten.de")  # guessed from the pattern
    assert contactpages.phone_on(imprint, "0731 123456") and contactpages.phone_on(imprint, "+49731123456")
    assert not contactpages.phone_on(imprint, "0731 999999")
    assert contactpages.is_personal("a.plan@x.de") and not contactpages.is_personal("info@x.de")
    assert "Anna Plan" in contactpages.excerpt(pages)


def test_private_hosts_are_never_fetched():
    assert contactpages._http_get("http://127.0.0.1/") is None
    assert contactpages._http_get("http://localhost:8000/") is None
    assert contactpages._http_get("file:///etc/passwd") is None


def project(app, title, url):
    return upsert(app.state.hr.db, "DE", {"title": title, "city": "Ulm", "relevance": 80}, [url], "websuche")[0]


def test_contact_search_reads_office_site_and_drops_invented_addresses(app, owner, fake, monkeypatch):
    calls = []
    monkeypatch.setattr(contactpages, "fetch", serve({**SITE, "https://ulm.de/rat": "<p>Planung: Plan Architekten</p>"}, calls))
    db = app.state.hr.db
    pid = project(app, "Neubau Dreifeldhalle Ulm", "https://ulm.de/halle")
    fake.messages.created = [([search_result("https://ulm.de/rat"), text("Planung durch Plan Architekten")], "end_turn")]
    first = {"contacts": [{"name": "", "role": "Architekturbüro", "organisation": "Plan Architekten", "email": "", "phone": "",
                           "source_url": "https://ulm.de/rat", "why": "plant die Halle"}],
             "primary_index": 0, "note": "", "architect_office": "Plan Architekten", "office_website": "https://plan-architekten.de"}
    second = {"contacts": [
        {"name": "", "role": "Zentrale", "organisation": "Plan Architekten", "email": "info@plan-architekten.de",
         "phone": "0731 123456", "source_url": "https://plan-architekten.de/impressum", "why": "Büro"},
        {"name": "Anna Plan", "salutation": "Frau", "role": "Partnerin", "organisation": "Plan Architekten",
         "email": "a.plan@plan-architekten.de", "phone": "", "source_url": "https://plan-architekten.de/team", "why": "plant"},
        {"name": "Jan Bau", "role": "Projektleitung", "organisation": "Plan Architekten", "email": "j.bau@plan-architekten.de",
         "phone": "", "source_url": "https://plan-architekten.de/team", "why": "Projektleiter"}],
        "primary_index": 0, "note": "", "architect_office": "Plan Architekten", "office_website": "https://plan-architekten.de"}
    fake.messages.parsed = [first, second]
    pipeline.find_contacts(db, app.state.hr.ai, pid)

    creates = [c for c in fake.messages.calls if c[0] == "create"]
    parses = [c for c in fake.messages.calls if c[0] == "parse"]
    assert len(creates) == 1  # the office website was read by JSCAN, no second web research
    assert creates[0][1]["model"] == "claude-sonnet-5-5" and parses[0][1]["model"] == "claude-haiku-5-5"
    assert "Website des Planungsbüros" in parses[1][1]["messages"][0]["content"]
    contacts = {c["name"] or c["role"]: c for c in owner.get(f"/api/projects/{pid}").json()["contacts"]}
    assert contacts["Anna Plan"]["is_primary"] and contacts["Anna Plan"]["salutation"] == "Frau"  # a person, not info@
    assert contacts["Anna Plan"]["confirmed"] == 1
    assert contacts["Jan Bau"]["email"] == "" and contacts["Jan Bau"]["confirmed"] == 0  # guessed address dropped
    assert contacts["Zentrale"]["phone"] == "0731 123456" and contacts["Zentrale"]["confirmed"] == 1

    # the next hall by the same office: the website comes from the cache
    calls.clear()
    pid2 = project(app, "Sanierung Sporthalle Neu-Ulm", "https://ulm.de/halle2")
    fake.messages.created = [([search_result("https://ulm.de/rat"), text("Plan Architekten")], "end_turn")]
    fake.messages.parsed = [first, second]
    pipeline.find_contacts(db, app.state.hr.ai, pid2)
    assert not [u for u in calls if "plan-architekten.de" in u]
