"""Store found projects, merging duplicates into one record."""
from difflib import SequenceMatcher
import re
import unicodedata

from ..ai import normalize_url
from ..db import Database, now

FIELDS = ("segment", "kind", "region", "city", "client_org", "architect", "stage", "size", "budget", "timeline", "summary")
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


def is_blocked(conn, country: str, fields: dict, urls: list[str]) -> bool:
    """True for projects someone marked as uninteresting (same source URL or same project)."""
    keys = [normalize_url(u) for u in urls if normalize_url(u)]
    if keys and conn.execute("SELECT 1 FROM blocked_urls WHERE url IN (%s)" % ",".join("?" * len(keys)), keys).fetchone():
        return True
    rows = conn.execute("SELECT title, city FROM blocked_projects WHERE country=?", (country,)).fetchall()
    return any(similar(fields, dict(r)) for r in rows)


def block(db: Database, project_id: int, user_id: int | None, reason: str = "") -> dict:
    """Delete a project for everyone and keep it from coming back."""
    with db.tx() as conn:
        project = conn.execute("SELECT id, country, title, city, segment FROM projects WHERE id=?", (project_id,)).fetchone()
        if not project:
            raise ValueError("Projekt nicht gefunden.")
        vias = ",".join(sorted({r["via"] for r in conn.execute("SELECT via FROM sources WHERE project_id=?", (project_id,))}))
        block_id = conn.execute(
            "INSERT INTO blocked_projects (country, title, city, reason, user_id, created, vias, segment) VALUES (?,?,?,?,?,?,?,?)",
            (project["country"], project["title"], project["city"], reason.strip()[:500], user_id, now(), vias,
             project["segment"])).lastrowid
        for row in conn.execute("SELECT url FROM sources WHERE project_id=?", (project_id,)).fetchall():
            if normalize_url(row["url"]):
                conn.execute("INSERT OR IGNORE INTO blocked_urls (url, block_id) VALUES (?,?)", (normalize_url(row["url"]), block_id))
        conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
    return dict(project)


def upsert(db: Database, country: str, fields: dict, urls: list[str], via: str) -> tuple[int | None, bool]:
    """Insert or merge a project; returns (project_id, created). project_id is None for a blocked project."""
    ts = now()
    with db.tx() as conn:
        existing = find_duplicate(conn, country, fields, urls)
        if not existing and is_blocked(conn, country, fields, urls):
            return None, False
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
                # new projects were judged with the current Junckers scope, so they count as reviewed
                "INSERT INTO projects (title, country, relevance, first_seen, last_seen, updated, reviewed, "
                + ", ".join(FIELDS) + ") VALUES (?,?,?,?,?,?,?," + ",".join("?" * len(FIELDS)) + ")",
                (fields["title"].strip()[:300], country, max(0, min(100, int(fields.get("relevance") or 0))),
                 ts, ts, ts, ts, *[(fields.get(k) or "").strip() for k in FIELDS]))
            project_id = cur.lastrowid
            created = True
        for url in urls:
            conn.execute("INSERT OR IGNORE INTO sources (project_id, url, via, seen) VALUES (?,?,?,?)",
                         (project_id, url, via, ts))
    return project_id, created
