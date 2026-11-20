"""Fill an empty local database with demo data to try the interface without an API key.

    HALLENRADAR_DATA=./demo-data python scripts/demo_seed.py

Demo login: demo@example.test / demo-passwort-123 (owner). Never run against production data.
"""
from datetime import date, timedelta
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import auth  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db import Database, now  # noqa: E402
from app.search.merge import upsert  # noqa: E402

DEMO_EMAIL, DEMO_PASSWORD = "demo@example.test", "demo-passwort-123"

settings = Settings()
db = Database(settings.db_path)
if db.one("SELECT 1 AS x FROM users"):
    sys.exit("Die Datenbank ist nicht leer – Demo-Daten werden nur in eine leere Datenbank geschrieben.")
auth.create_user(db, DEMO_EMAIL, "Demo Inhaber", "inhaber", DEMO_PASSWORD)

projects = [
    ("DE", {"title": "Neubau Dreifeldhalle Gymnasium Beispielstadt", "kind": "neubau", "city": "Beispielstadt",
            "region": "Bayern", "client_org": "Stadt Beispielstadt", "architect": "Musterplan Architekten",
            "stage": "planung", "size": "Dreifeldhalle, ca. 1.215 m²", "budget": "ca. 9 Mio. EUR",
            "timeline": "Ausschreibung Ausbau voraussichtlich Q3/2027",
            "summary": "Stadtrat hat den Neubau beschlossen; Vorentwurf liegt vor. Bodenbelag noch offen.", "relevance": 88},
     ["https://example.org/ratsinfo/beschluss-sporthalle"]),
    ("AT", {"title": "Sanierung Sporthalle Mittelschule Musterdorf", "kind": "sanierung", "city": "Musterdorf",
            "region": "Süd (Steiermark, Kärnten)", "stage": "beschluss", "summary": "Austausch des Hallenbodens 2027 geplant.",
            "relevance": 74}, ["https://example.org/gemeinde/musterdorf"]),
    ("BR", {"title": "Ginásio poliesportivo coberto Vila Exemplo", "kind": "ausschreibung", "city": "Vila Exemplo",
            "region": "Sul", "stage": "ausschreibung", "budget": "R$ 6,2 mi", "summary": "Licitação für Neubau mit Holzboden.",
            "relevance": 70}, ["https://example.org/pncp/edital-123"]),
    ("MX", {"title": "Polideportivo municipal Ejemplo Norte", "kind": "neubau", "city": "Ejemplo", "region": "Norte",
            "stage": "idee", "summary": "Ankündigung im Gemeindehaushalt 2027.", "relevance": 45},
     ["https://example.org/noticias/polideportivo"]),
]
ids = [upsert(db, country, fields, urls, "websuche")[0] for country, fields, urls in projects]

dossier = {
    "verified": True, "confidence": 82, "verification_note": "Beschluss und Vorentwurf in Ratsunterlagen belegt (Demo).",
    "project": {**projects[0][1]},
    "analysis": {"fit": "Schul- und Vereinssport, Wettkampfhalle: massiver Holzboden passt sehr gut.",
                 "opportunity": "ca. 1.215 m² Sportfläche", "decision_timing": "Leistungsverzeichnis durch das Architekturbüro im Frühjahr 2027.",
                 "risks": "Kostendruck, Alternativen mit Kunststoffbelag.", "open_questions": ["Ist ein Fachplaner Sportstättenbau beauftragt?"]},
    "decision_makers": [{"name": "Max Beispiel", "role": "Projektleiter", "organisation": "Musterplan Architekten",
                         "email": "", "phone": "", "source_url": "https://example.org/ratsinfo/beschluss-sporthalle",
                         "why": "Schreibt das Leistungsverzeichnis."}],
    "strategy_summary": "Früh beim Architekturbüro Planungsunterstützung anbieten, bevor das LV entsteht.",
    "steps": [{"order": 1, "when": "sofort", "who": "Projektleiter Architekturbüro", "channel": "email",
               "action": "Planungsunterlagen und Referenzhalle anbieten."},
              {"order": 2, "when": "Januar 2027", "who": "Hochbauamt", "channel": "telefon", "action": "Termin zur Bemusterung vereinbaren."}],
    "drafts": [],
}
ts = now()
with db.tx() as conn:
    conn.execute("INSERT INTO dossiers VALUES (?,?,?)", (ids[0], json.dumps(dossier, ensure_ascii=False), ts))
    conn.execute("UPDATE projects SET status='strategie' WHERE id=?", (ids[0],))
    conn.execute("INSERT INTO contacts (project_id, name, role, organisation, source_url) VALUES (?,?,?,?,?)",
                 (ids[0], "Max Beispiel", "Projektleiter", "Musterplan Architekten", "https://example.org/ratsinfo/beschluss-sporthalle"))
    conn.execute(
        "INSERT INTO drafts (project_id, purpose, channel, recipient, subject, body, suggested_date, created) VALUES (?,?,?,?,?,?,?,?)",
        (ids[0], "erstkontakt", "email", "", "Sporthalle Gymnasium Beispielstadt – Unterstützung bei der Bodenplanung",
         "Guten Tag Herr Beispiel,\n\nich habe vom geplanten Neubau der Dreifeldhalle gelesen …\n\nViele Grüße",
         date.today().isoformat(), ts))
    conn.execute("UPDATE projects SET status='nachfassen', followup_at=? WHERE id=?",
                 ((date.today() + timedelta(days=21)).isoformat(), ids[1]))
print(f"Demo-Daten angelegt. Anmeldung: {DEMO_EMAIL} / {DEMO_PASSWORD}")
