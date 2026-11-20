"""Monday mail: new projects of the past week, per person and only for their regions.

Goes to the owner and every approved, active colleague who has not switched it off under
"Mein Konto". It is a system mail from the server (like the approval mails); titles are
translated into the reader's language when Claude is available.
"""
import json
import logging

from . import notify, translate
from .ai import AI, AIError
from .config import Settings
from .db import Database, now
from .regions import COUNTRIES, countries_for, parse_regions

log = logging.getLogger(__name__)
LIMIT = 40

TEXTS = {
    "subject": {"de": "JSCAN: {n} neue Projekte in deiner Region", "en": "JSCAN: {n} new projects in your region",
                "da": "JSCAN: {n} nye projekter i din region"},
    "intro": {"de": "Hallo {name},\n\ndiese Projekte hat JSCAN seit {since} neu gefunden (höchste Relevanz zuerst):",
              "en": "Hello {name},\n\nJSCAN has found these new projects since {since} (most relevant first):",
              "da": "Hej {name},\n\nJSCAN har fundet disse nye projekter siden {since} (mest relevante først):"},
    "more": {"de": "… und {n} weitere im Radar.", "en": "… and {n} more in the radar.", "da": "… og {n} flere i radaren."},
    "outro": {"de": "Alle Projekte: {link}\n\nDiese Mail kommt jeden Montag. Abbestellen unter JSCAN → Mein Konto.",
              "en": "All projects: {link}\n\nThis mail comes every Monday. Unsubscribe under JSCAN → My account.",
              "da": "Alle projekter: {link}\n\nDenne mail kommer hver mandag. Afmeld under JSCAN → Min konto."},
    "relevance": {"de": "Relevanz", "en": "Relevance", "da": "Relevans"},
    "sport": {"de": "Sport", "en": "Sports", "da": "Sport"},
    "wohnungsbau": {"de": "Wohnungsbau", "en": "Residential", "da": "Boligbyggeri"},
    "gewerblich": {"de": "Gewerblich", "en": "Commercial", "da": "Erhverv"},
}
DATE_FORMAT = {"de": "%d.%m.%Y", "en": "%d/%m/%Y", "da": "%d.%m.%Y"}


def _t(key: str, lang: str, **values) -> str:
    return TEXTS[key].get(lang, TEXTS[key]["de"]).format(**values)


def recipients(db: Database) -> list[dict]:
    return db.all("SELECT id, name, email, role, regions, language FROM users WHERE active=1 AND approved=1 "
                  "AND weekly_mail=1 AND pw_hash IS NOT NULL AND role IN ('inhaber','kollege')")


def send(db: Database, ai: AI | None, settings: Settings, since: int | None = None) -> int:
    """Queue the Monday mails; returns how many were queued."""
    from datetime import datetime
    last = db.one("SELECT value FROM settings WHERE key='digest:last'")
    since = since if since is not None else (int(json.loads(last["value"])) if last else now() - 7 * 86400)
    newest = db.one("SELECT COALESCE(MAX(first_seen), 0) AS t FROM projects")["t"]
    # (since, newest]: every project goes out exactly once, even when two runs fall into the same second
    projects = db.all("SELECT id, title, segment, country, city, relevance, stage FROM projects WHERE first_seen>? AND first_seen<=? "
                      "AND relevance>=? AND status!='verworfen' ORDER BY relevance DESC, first_seen DESC",
                      (since, newest, settings.digest_min_relevance))
    queued = 0
    origin = settings.origin.rstrip("/")
    for person in recipients(db):
        mine = set(COUNTRIES) if person["role"] == "inhaber" else set(countries_for(parse_regions(person["regions"])))
        rows = [p for p in projects if p["country"] in mine]
        if not rows:
            continue
        lang = person["language"] if person["language"] in TEXTS["subject"] else "de"
        titles = [p["title"] for p in rows[:LIMIT]]
        if ai and ai.configured() and settings.translate:
            try:
                translate.translate(ai, db, settings.translate_model, titles, lang)
            except AIError as e:
                log.warning("digest translation failed: %s", e)
        cache = translate.lookup(db, titles, lang)
        lines = [_t("intro", lang, name=person["name"], since=datetime.fromtimestamp(since).strftime(DATE_FORMAT[lang])), ""]
        for p in rows[:LIMIT]:
            place = ", ".join(x for x in (p["city"], COUNTRIES[p["country"]][0] if p["country"] in COUNTRIES else p["country"]) if x)
            segment = f"{_t(p['segment'], lang)} · " if p["segment"] in TEXTS else ""
            lines += [f"• {cache.get(p['title'], p['title'])}", f"  {segment}{place} · {_t('relevance', lang)} {p['relevance']}",
                      f"  {origin}/#projekt/{p['id']}"]
        if len(rows) > LIMIT:
            lines.append(_t("more", lang, n=len(rows) - LIMIT))
        lines += ["", _t("outro", lang, link=f"{origin}/#radar")]
        notify.enqueue(db, person["email"], _t("subject", lang, n=len(rows)), "\n".join(lines))
        queued += 1
    with db.tx() as conn:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('digest:last', ?)", (json.dumps(max(newest, since)),))
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('digest:sent', ?)", (json.dumps(now()),))
    return queued
