"""SQLite schema and connection helper."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('inhaber','kollege','kunde')),
    salt BLOB, pw_hash BLOB,
    active INTEGER NOT NULL DEFAULT 1,
    approved INTEGER NOT NULL DEFAULT 1,   -- 0 = self-registered, waiting for the owner
    regions TEXT NOT NULL DEFAULT '',       -- comma list of region keys (owner: all)
    assistant INTEGER NOT NULL DEFAULT 0,   -- owner decides who gets a personal assistant
    language TEXT NOT NULL DEFAULT 'de',
    court_buddy INTEGER NOT NULL DEFAULT 0, -- owner decides who looks after Court Members
    phone TEXT NOT NULL DEFAULT '',
    weekly_mail INTEGER NOT NULL DEFAULT 1,  -- Monday mail with new projects in the person's regions
    created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS invites (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS login_limits (
    bucket TEXT PRIMARY KEY, attempts INTEGER NOT NULL, until INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT '',
    country TEXT NOT NULL,
    region TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    client_org TEXT NOT NULL DEFAULT '',
    architect TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT '',
    size TEXT NOT NULL DEFAULT '',
    budget TEXT NOT NULL DEFAULT '',
    timeline TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    relevance INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'neu',
    followup_at TEXT,
    handoff_note TEXT NOT NULL DEFAULT '',
    assigned_to INTEGER REFERENCES users(id) ON DELETE SET NULL,  -- who works the project with an assistant
    first_seen INTEGER NOT NULL,
    last_seen INTEGER NOT NULL,
    updated INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS projects_country ON projects(country);
CREATE INDEX IF NOT EXISTS projects_status ON projects(status);

CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    via TEXT NOT NULL,
    seen INTEGER NOT NULL,
    UNIQUE (project_id, url)
);

CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    text TEXT NOT NULL,
    created INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS search_slots (
    country TEXT NOT NULL, region TEXT NOT NULL,
    last_run INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (country, region)
);
-- Web search plan: every (country, sub-region) from three angles (projects, municipal, architects).
CREATE TABLE IF NOT EXISTS search_plan (
    country TEXT NOT NULL, region TEXT NOT NULL, mode TEXT NOT NULL,
    last_run INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (country, region, mode)
);
CREATE TABLE IF NOT EXISTS portal_items (
    id INTEGER PRIMARY KEY,
    portal TEXT NOT NULL,
    guid TEXT NOT NULL UNIQUE,
    country TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    snippet TEXT NOT NULL DEFAULT '',
    published TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'offen',
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    started INTEGER NOT NULL,
    finished INTEGER,
    found INTEGER NOT NULL DEFAULT 0,
    created INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS alert_feeds (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    last_polled INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS alert_items (
    id INTEGER PRIMARY KEY,
    feed_id INTEGER NOT NULL REFERENCES alert_feeds(id) ON DELETE CASCADE,
    guid TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    snippet TEXT NOT NULL DEFAULT '',
    published TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'offen',
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS dossiers (
    project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    data TEXT NOT NULL,
    updated INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    organisation TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT ''
);
-- Projects someone marked as uninteresting: deleted, and never stored again by any search.
CREATE TABLE IF NOT EXISTS blocked_projects (
    id INTEGER PRIMARY KEY,
    country TEXT NOT NULL,
    title TEXT NOT NULL,
    city TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS blocked_urls (
    url TEXT PRIMARY KEY,                -- normalized source URL
    block_id INTEGER NOT NULL REFERENCES blocked_projects(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    purpose TEXT NOT NULL,
    channel TEXT NOT NULL,
    recipient TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL,
    suggested_date TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'entwurf',
    created INTEGER NOT NULL,
    sent INTEGER
);

-- LinkedIn and editorial (per account unless noted)
CREATE TABLE IF NOT EXISTS linkedin_connections (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS linkedin_states (
    state TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS linkedin_avatars (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    mime TEXT NOT NULL, content BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS brands (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS brand_photos (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mime TEXT NOT NULL, content BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS knowledge (            -- shared by all radar users
    id INTEGER PRIMARY KEY,
    owner INTEGER REFERENCES users(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    created INTEGER NOT NULL,
    updated INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY,
    owner INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT 'idee' CHECK (stage IN ('idee','schreiben','eingeplant','archiv')),
    scheduled_at INTEGER,
    publish_as TEXT,
    publish_status TEXT NOT NULL DEFAULT '',
    published_at INTEGER,
    post_url TEXT NOT NULL DEFAULT '',
    created INTEGER NOT NULL,
    updated INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS posts_due ON posts(stage, scheduled_at);
CREATE TABLE IF NOT EXISTS post_media (
    id TEXT PRIMARY KEY,
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    name TEXT NOT NULL, mime TEXT NOT NULL,
    content BLOB NOT NULL, thumbnail BLOB
);
CREATE TABLE IF NOT EXISTS engagement (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    keywords TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS outbox (           -- system mails sent by the server (approvals)
    id INTEGER PRIMARY KEY,
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT '',
    created INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- COURT-MEMBER: customers (role kunde), their courts, documents and requests to their Court Buddy.
CREATE TABLE IF NOT EXISTS court_members (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    buddy_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    company TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS courts (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES court_members(user_id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT '',
    photo BLOB,
    photo_version TEXT NOT NULL DEFAULT '',
    created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS court_files (
    id INTEGER PRIMARY KEY,
    court_id INTEGER NOT NULL REFERENCES courts(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    mime TEXT NOT NULL,
    size INTEGER NOT NULL,
    content BLOB NOT NULL,
    created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS court_requests (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES court_members(user_id) ON DELETE CASCADE,
    court_id INTEGER REFERENCES courts(id) ON DELETE SET NULL,
    kind TEXT NOT NULL CHECK (kind IN ('service','bestellung')),
    message TEXT NOT NULL DEFAULT '',
    items TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'offen',
    created INTEGER NOT NULL,
    done INTEGER
);

-- Machine translations of project data, keyed by the source text's hash: a changed text is translated again.
CREATE TABLE IF NOT EXISTS translations (
    hash TEXT NOT NULL,
    lang TEXT NOT NULL,
    text TEXT NOT NULL,
    created INTEGER NOT NULL,
    PRIMARY KEY (hash, lang)
);

-- Websites of planning offices, read by JSCAN itself (imprint, contact, team); reused across projects.
CREATE TABLE IF NOT EXISTS offices (
    domain TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    checked INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS usage (
    id INTEGER PRIMARY KEY,
    ts INTEGER NOT NULL,
    purpose TEXT NOT NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cache_read_tokens INTEGER NOT NULL DEFAULT 0,
    web_searches INTEGER NOT NULL DEFAULT 0
);
"""


class Database:
    """One connection per thread; the app runs as a single process."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        conn = self.connect()
        conn.executescript(SCHEMA)  # executescript manages its own transaction
        migrations = {
            "users": [("approved", "INTEGER NOT NULL DEFAULT 1"), ("regions", "TEXT NOT NULL DEFAULT ''"),
                      ("assistant", "INTEGER NOT NULL DEFAULT 0"), ("language", "TEXT NOT NULL DEFAULT 'de'"), ("court_buddy", "INTEGER NOT NULL DEFAULT 0"), ("phone", "TEXT NOT NULL DEFAULT ''"),
                      ("weekly_mail", "INTEGER NOT NULL DEFAULT 1"),
                      ("mail_segments", "TEXT NOT NULL DEFAULT ''"),
                      ("alerts_admin", "INTEGER NOT NULL DEFAULT 0"),
                      ("linkedin", "INTEGER NOT NULL DEFAULT 0")],  # owner unlocks the LinkedIn area per colleague  # owner lets a colleague manage alerts  # segments in the Monday mail ('' = all)
            # assigned_to: the person who has the project in their CRM (one per project, so nobody contacts twice)
            "projects": [("assigned_to", "INTEGER REFERENCES users(id) ON DELETE SET NULL"),
                         ("contacts_checked", "INTEGER NOT NULL DEFAULT 0"),  # last contact search
                         ("segment", "TEXT NOT NULL DEFAULT ''"),  # sport, wohnungsbau or gewerblich
                         # stock review against the Junckers scope: 0 = not yet checked; state '', 'passt' or 'zweifel'
                         ("reviewed", "INTEGER NOT NULL DEFAULT 0"), ("review_state", "TEXT NOT NULL DEFAULT ''"),
                         ("review_note", "TEXT NOT NULL DEFAULT ''")],
            "contacts": [("why", "TEXT NOT NULL DEFAULT ''"), ("is_primary", "INTEGER NOT NULL DEFAULT 0"),
                         ("salutation", "TEXT NOT NULL DEFAULT ''"),  # 'Frau', 'Herr' or '' for the greeting
                         # 1 = JSCAN read the source page itself and found the e-mail/phone there
                         ("confirmed", "INTEGER NOT NULL DEFAULT 0")],
            "drafts": [("user_id", "INTEGER REFERENCES users(id) ON DELETE SET NULL")],  # who the draft was written for
            "outbox": [("account", "TEXT NOT NULL DEFAULT ''"), ("html", "TEXT NOT NULL DEFAULT ''"),
                       ("reply_to", "TEXT NOT NULL DEFAULT ''")],
            # search-term alerts: JSCAN polls Google News for the query in one market (country code)
            "alert_feeds": [("query", "TEXT NOT NULL DEFAULT ''"), ("market", "TEXT NOT NULL DEFAULT ''"),
                            # sorted by Claude: segment (sport/wohnungsbau/gewerblich/'') and a short topic
                            ("segment", "TEXT NOT NULL DEFAULT ''"), ("topic", "TEXT NOT NULL DEFAULT ''"),
                            ("created_by", "INTEGER REFERENCES users(id) ON DELETE SET NULL"),
                            ("region", "TEXT NOT NULL DEFAULT ''")],  # dach or latam: alerts are told apart only by region
            # where a removed project had come from (for learning which channels bring noise)
            "blocked_projects": [("vias", "TEXT NOT NULL DEFAULT ''"), ("segment", "TEXT NOT NULL DEFAULT ''")],  # '' = main mailbox, 'court' = Court Buddy mailbox
        }
        for table, columns in migrations.items():
            existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for name, ddl in columns:
                if name not in existing:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
                    if (table, name) == ("projects", "segment"):  # until now JSCAN only searched sports halls
                        conn.execute("UPDATE projects SET segment='sport'")
                    if (table, name) == ("alert_feeds", "region"):  # existing alerts: region from their country
                        conn.execute("UPDATE alert_feeds SET region=CASE WHEN market IN ('DE','AT','CH') THEN 'dach' "
                                     "WHEN market!='' THEN 'latam' ELSE 'dach' END")

    def connect(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=30, isolation_level=None, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=30000")
            self._local.conn = conn
        return conn

    @contextmanager
    def tx(self):
        conn = self.connect()
        if conn.in_transaction:  # nested use joins the outer transaction
            yield conn
            return
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")

    def all(self, sql, params=()):
        return [dict(row) for row in self.connect().execute(sql, params)]

    def one(self, sql, params=()):
        row = self.connect().execute(sql, params).fetchone()
        return dict(row) if row else None


def now() -> int:
    return int(time.time())
