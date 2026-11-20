"""Project data in the reader's language.

Every text is translated once per language and cached under the hash of its source text,
so an edited summary is translated again and identical texts are translated only once.
Pages show what is cached right away; missing texts are translated in the background.
"""
import hashlib
import json
import logging
import re

from pydantic import BaseModel

from .ai import AI
from .db import Database, now

log = logging.getLogger(__name__)
LANGUAGE_NAMES = {"de": "Deutsch", "en": "Englisch (britisch)", "da": "Dänisch"}
PROJECT_FIELDS = ("title", "region", "size", "budget", "timeline", "summary", "handoff_note")
# Dossier keys with prose; drafts stay in the recipient's language, names/URLs/e-mails stay as they are.
DOSSIER_KEYS = {"verification_note", "strategy_summary", "fit", "opportunity", "decision_timing", "risks",
                "open_questions", "role", "why", "when", "who", "action", "title", "size", "budget", "timeline",
                "summary", "news", "recommendation"}
BATCH_ITEMS = 40
BATCH_CHARS = 12000
SYSTEM = (
    "Du übersetzt Projektdaten für den Vertrieb von Holz-Sportböden (Sporthallen, Schulen, Vereine). "
    "Übersetze jeden Text vollständig in die Zielsprache, sachlich und knapp wie im Original. "
    "Eigennamen, Orte, Firmen, Behörden, Personen, Zahlen, Maße, Beträge mit Währung und Daten bleiben unverändert. "
    "Ist ein Text schon in der Zielsprache, gib ihn unverändert zurück. Gib zu jeder id genau einen Text zurück.")


class Item(BaseModel):
    id: str
    text: str


class Translation(BaseModel):
    items: list[Item]


def _key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _worth(text) -> bool:
    return isinstance(text, str) and bool(re.search(r"[^\W\d_]{2}", text))  # at least one word


def lookup(db: Database, texts, lang: str) -> dict[str, str]:
    """Cached translations: source text -> translated text."""
    wanted = {_key(t): t for t in set(texts) if _worth(t)}
    found = {}
    keys = list(wanted)
    for i in range(0, len(keys), 500):
        chunk = keys[i:i + 500]
        for row in db.all("SELECT hash, text FROM translations WHERE lang=? AND hash IN (%s)" % ",".join("?" * len(chunk)),
                          [lang, *chunk]):
            found[wanted[row["hash"]]] = row["text"]
    return found


def translate(ai: AI, db: Database, model: str, texts, lang: str) -> int:
    """Translate and cache the texts not yet cached; returns how many were translated."""
    if lang not in LANGUAGE_NAMES:
        return 0
    known = lookup(db, texts, lang)
    todo = sorted({t for t in texts if _worth(t) and t not in known})
    done = 0
    batch: list[str] = []
    for text in todo + [None]:
        if text is not None and (not batch or (len(batch) < BATCH_ITEMS and sum(map(len, batch)) + len(text) < BATCH_CHARS)):
            batch.append(text)
            continue
        if batch:
            done += _translate_batch(ai, db, model, batch, lang)
        batch = [text] if text is not None else []
    return done


def _translate_batch(ai: AI, db: Database, model: str, batch: list[str], lang: str) -> int:
    payload = json.dumps([{"id": str(i), "text": t} for i, t in enumerate(batch)], ensure_ascii=False)
    result = ai.extract("übersetzung", SYSTEM, f"Zielsprache: {LANGUAGE_NAMES[lang]}\n\nTexte:\n{payload}",
                        Translation, effort="low", model=model)
    rows = []
    for item in result.items:
        if item.id.isdigit() and int(item.id) < len(batch) and item.text.strip():
            rows.append((_key(batch[int(item.id)]), lang, item.text.strip(), now()))
    with db.tx() as conn:
        conn.executemany("INSERT OR REPLACE INTO translations (hash, lang, text, created) VALUES (?,?,?,?)", rows)
    return len(rows)


# --- applying cached translations to API data ----------------------------------
def dossier_texts(node, key: str = "") -> list[str]:
    if isinstance(node, dict):
        return [t for k, v in node.items() if k != "drafts" for t in dossier_texts(v, k)]
    if isinstance(node, list):
        return [t for v in node for t in dossier_texts(v, key)]
    return [node] if key in DOSSIER_KEYS and _worth(node) else []


def _apply_dossier(node, cache: dict, key: str = ""):
    if isinstance(node, dict):
        return {k: (v if k == "drafts" else _apply_dossier(v, cache, k)) for k, v in node.items()}
    if isinstance(node, list):
        return [_apply_dossier(v, cache, key) for v in node]
    return cache.get(node, node) if key in DOSSIER_KEYS and isinstance(node, str) else node


def localize(db: Database, lang: str, projects=(), dossier=None, notes=(), contacts=()) -> tuple[list[str], dict | None]:
    """Replace texts in place with cached translations. Returns the texts still missing and the
    translated dossier."""
    texts = [p[f] for p in projects for f in PROJECT_FIELDS if p.get(f)]
    texts += [n["text"] for n in notes] + [c[k] for c in contacts for k in ("role", "why") if c.get(k)]
    if dossier:
        texts += dossier_texts(dossier)
    texts = [t for t in texts if _worth(t)]
    cache = lookup(db, texts, lang)
    for p in projects:
        for f in PROJECT_FIELDS:
            if p.get(f) in cache:
                p[f] = cache[p[f]]
    for n in notes:
        n["text"] = cache.get(n["text"], n["text"])
    for c in contacts:
        for k in ("role", "why"):
            if c.get(k) in cache:
                c[k] = cache[c[k]]
    if dossier:
        dossier = _apply_dossier(dossier, cache)
    return sorted({t for t in texts if t not in cache}), dossier
