"""Store found projects, merging duplicates into one record."""
from difflib import SequenceMatcher
import re
import unicodedata

from ..ai import normalize_url
from ..db import Database, now

FIELDS = ("kind", "region", "city", "client_org", "architect", "stage", "size", "budget", "timeline", "summary")
STOPWORDS = {"neubau", "sanierung", "der", "die", "das", "des", "und", "fur", "von", "in", "am", "an",
             "de", "del", "la", "el", "los", "las", "do", "da", "dos", "e", "y", "para", "construccion",
             "construcao", "reforma", "nuevo", "nova", "novo"}


def simplify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    words = [w for w in re.split(r"[^a-z0-9]+", text) if w and w not in STOPWORDS]
    return " ".join(words)


def similar(a: dict, b: dict) -> bool:
    city_a, city_b = simplify(a.get("city", "")), simplify(b.get("city", ""))
    if city_a and city_b and SequenceMatcher(None, city_a, city_b).ratio() < 0.8:
        return False
    ratio = SequenceMatcher(None, simplify(a["title"]), simplify(b["title"])).ratio()
    return ratio >= (0.72 if city_a and city_b else 0.85)


def find_duplicate(conn, country: str, fields: dict, urls: list[str]):
    keys = {normalize_url(u) for u in urls} - {""}
    candidates = conn.execute(
        "SELECT p.*, GROUP_CONCAT(s.url, ' ') AS urls FROM projects p LEFT JOIN sources s ON s.project_id=p.id "
        "WHERE p.country=? GROUP BY p.id", (country,)).fetchall()
    for row in candidates:
        theirs = {normalize_url(u) for u in (row["urls"] or "").split()}
        if keys & theirs or similar(fields, dict(row)):
            return row
    return None


def upsert(db: Database, country: str, fields: dict, urls: list[str], via: str) -> tuple[int, bool]:
    """Insert or merge a project; returns (project_id, created)."""
    ts = now()
    with db.tx() as conn:
        existing = find_duplicate(conn, country, fields, urls)
        if existing:
            project_id = existing["id"]
            updates = {k: fields[k] for k in FIELDS if fields.get(k) and (not existing[k] or k in ("stage", "summary", "timeline"))
                       and fields[k] != "unklar"}
            updates["relevance"] = max(existing["relevance"], min(100, int(fields.get("relevance") or 0)))
            sets = ", ".join(f"{k}=?" for k in updates)
            conn.execute(f"UPDATE projects SET {sets}, last_seen=?, updated=? WHERE id=?",
                         (*updates.values(), ts, ts, project_id))
            created = False
        else:
            cur = conn.execute(
                "INSERT INTO projects (title, country, relevance, first_seen, last_seen, updated, "
                + ", ".join(FIELDS) + ") VALUES (?,?,?,?,?,?," + ",".join("?" * len(FIELDS)) + ")",
                (fields["title"].strip()[:300], country, max(0, min(100, int(fields.get("relevance") or 0))),
                 ts, ts, ts, *[(fields.get(k) or "").strip() for k in FIELDS]))
            project_id = cur.lastrowid
            created = True
        for url in urls:
            conn.execute("INSERT OR IGNORE INTO sources (project_id, url, via, seen) VALUES (?,?,?,?)",
                         (project_id, url, via, ts))
    return project_id, created
