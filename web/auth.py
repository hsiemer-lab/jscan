"""Account approval, password authentication and optional TOTP for Hallenradar."""
import base64
from contextlib import closing, contextmanager
import hashlib
from hmac import compare_digest, digest
from http.cookies import CookieError, SimpleCookie
import re
import secrets
import sqlite3
import struct
from time import time
from urllib.parse import quote, urlencode

COOKIE = "__Host-hallenradar"
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
SESSION_SECONDS = 12 * 3600
CHALLENGE_SECONDS = 300
IDLE_SECONDS = 12 * 3600


class AuthError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


LANGUAGES = ("en", "de", "da")
DEFAULT_LANGUAGE = LANGUAGES[0]
WORKSPACES = ("dach", "emea", "southamerica")


def validate_language(language):
    if language not in LANGUAGES:
        raise AuthError(400, "Bitte wähle eine gültige Profilsprache.")


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64 * 1024 * 1024)


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def totp(secret, counter):
    key = base64.b32decode(secret)
    mac = digest(key, struct.pack(">Q", counter), "sha1")
    offset = mac[-1] & 15
    value = int.from_bytes(mac[offset:offset + 4], "big") & 0x7FFFFFFF
    return f"{value % 1_000_000:06d}"


def matching_counter(secret, code, minimum=-1):
    if not re.fullmatch(r"[0-9]{6}", code):
        return None
    current = int(time()) // 30
    return next((i for i in (current, current - 1, current + 1)
                 if i > minimum and compare_digest(totp(secret, i), code)), None)


def session_cookie(token="", seconds=0):
    return f"{COOKIE}={token}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age={seconds}"


def read_cookie(header):
    try:
        cookie = SimpleCookie(header).get(COOKIE)
        if cookie and re.fullmatch(r"[A-Za-z0-9_-]{43}", cookie.value):
            return cookie.value
    except CookieError:
        pass
    return ""


def queue_mail(db, kind, user_id):
    # A worker may still hold an old row after a concurrent deletion.
    db.execute("INSERT INTO mail_outbox (id,kind,user_id) VALUES (?,?,?)",
               (secrets.randbits(62) + (1 << 62), kind, user_id))


class Accounts:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
                    salt BLOB NOT NULL, password BLOB NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
                    role TEXT NOT NULL DEFAULT 'member', created INTEGER NOT NULL,
                    totp_secret TEXT, last_counter INTEGER NOT NULL DEFAULT -1
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires INTEGER NOT NULL, stage TEXT NOT NULL, enrollment TEXT
                );
                CREATE TABLE IF NOT EXISTS passkeys (
                    id BLOB PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    public_key BLOB NOT NULL, sign_count INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS passkeys_user ON passkeys(user_id);
                CREATE TABLE IF NOT EXISTS passkey_challenges (
                    session TEXT PRIMARY KEY REFERENCES sessions(token) ON DELETE CASCADE,
                    purpose TEXT NOT NULL, challenge BLOB NOT NULL, expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS recovery (
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, code TEXT NOT NULL,
                    PRIMARY KEY (user_id, code)
                );
                CREATE TABLE IF NOT EXISTS auth_limits (
                    bucket TEXT PRIMARY KEY, until INTEGER NOT NULL, attempts INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS mail_outbox (
                    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, user_id INTEGER NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0, next_attempt INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS user_sequence (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1), last_id INTEGER NOT NULL
                );
                INSERT OR IGNORE INTO user_sequence SELECT 1, COALESCE(MAX(id),0) FROM users;
                CREATE TABLE IF NOT EXISTS password_resets (
                    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    token_hash TEXT NOT NULL UNIQUE, delivery_token TEXT, expires INTEGER NOT NULL
                );
            """)

            db.execute("BEGIN IMMEDIATE")
            if "last_active" not in {column["name"] for column in db.execute("PRAGMA table_info(sessions)")}:
                db.execute("ALTER TABLE sessions ADD COLUMN last_active INTEGER NOT NULL DEFAULT 0")
                db.execute("UPDATE sessions SET last_active=MAX(0,expires-CASE WHEN stage='full' THEN ? ELSE ? END)",
                           (SESSION_SECONDS, CHALLENGE_SECONDS))
            columns = {column["name"] for column in db.execute("PRAGMA table_info(users)")}
            if "workspaces" not in columns:
                db.execute("ALTER TABLE users ADD COLUMN workspaces TEXT NOT NULL DEFAULT 'dach'")
            if "language" not in columns:
                db.execute(f"ALTER TABLE users ADD COLUMN language TEXT NOT NULL DEFAULT '{DEFAULT_LANGUAGE}'")

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            yield db

    def limit(self, buckets, duration=600):
        now = int(time())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM auth_limits WHERE until <= ?", (now,))
            for bucket, maximum in buckets:
                row = db.execute("SELECT attempts FROM auth_limits WHERE bucket=?", (bucket,)).fetchone()
                if row and row["attempts"] >= maximum:
                    raise AuthError(429, "Zu viele Versuche. Bitte warte einige Minuten.")
                db.execute("""INSERT INTO auth_limits VALUES (?, ?, 1)
                    ON CONFLICT(bucket) DO UPDATE SET attempts=attempts+1""", (bucket, now + duration))

    def set_language(self, user_id, language):
        validate_language(language)
        with self.connect() as db:
            db.execute("UPDATE users SET language=? WHERE id=?", (language, user_id))

    def register(self, name, email, password, *, admin=False, language=DEFAULT_LANGUAGE, workspace="dach"):
        validate_language(language)
        if workspace not in WORKSPACES:
            raise AuthError(400, "Bitte wähle eine gültige Umgebung.")
        name, email = name.strip(), email.strip().lower()
        if not 1 <= len(name) <= 100 or len(email) > 254 or not EMAIL.fullmatch(email):
            raise AuthError(400, "Bitte gib deinen Namen und eine gültige E-Mail-Adresse ein.")
        if not 14 <= len(password) <= 128:
            raise AuthError(400, "Das Passwort muss 14 bis 128 Zeichen lang sein.")
        salt = secrets.token_bytes(16)
        hashed = password_hash(password, salt)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if admin:
                if db.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
                    raise AuthError(409, "Es gibt bereits ein Administratorkonto.")
                if db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                    raise AuthError(409, "Diese Adresse wurde bereits registriert.")
            elif not db.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
                raise AuthError(503, "Die Registrierung öffnet, sobald das Administratorkonto eingerichtet ist.")
            db.execute("UPDATE user_sequence SET last_id=last_id+1")
            identifier = db.execute("SELECT last_id FROM user_sequence").fetchone()[0]
            inserted = db.execute("""INSERT INTO users (id,email,name,salt,password,status,role,created,language,workspaces)
                VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(email) DO NOTHING""", (
                    identifier, email, name, salt, hashed, "approved" if admin else "pending",
                    "admin" if admin else "member", int(time()), language, workspace,
                ))
            if not admin and inserted.rowcount:
                queue_mail(db, "registration", inserted.lastrowid)

    def new_session(self, db, user_id, stage):
        token = secrets.token_urlsafe(32)
        seconds = SESSION_SECONDS if stage == "full" else CHALLENGE_SECONDS
        now = int(time())
        db.execute("DELETE FROM sessions WHERE expires<=? OR (stage='full' AND last_active<=?)", (now, now - IDLE_SECONDS))
        db.execute("INSERT INTO sessions (token,user_id,expires,stage,last_active) VALUES (?,?,?,?,?)",
                   (hash_token(token), user_id, now + seconds, stage, now))
        return session_cookie(token, seconds)

    def lookup(self, db, token, stage):
        if not token:
            return None
        return db.execute("""SELECT users.*, sessions.enrollment, sessions.last_active, sessions.expires AS session_expires FROM sessions JOIN users ON users.id=sessions.user_id
            WHERE token=? AND expires>? AND stage=? AND status='approved'
            AND (stage<>'full' OR last_active>?)""", (hash_token(token), int(time()), stage, int(time()) - IDLE_SECONDS)).fetchone()

    def user(self, token, stage="full"):
        with self.connect() as db:
            return self.lookup(db, token, stage)

    def touch(self, token):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time())
            user = self.lookup(db, token, "full")
            if not user:
                raise AuthError(401, "Bitte melde dich erneut an.")
            db.execute("UPDATE sessions SET last_active=?,expires=? WHERE token=?", (now, now + IDLE_SECONDS, hash_token(token)))
            return IDLE_SECONDS

    def login(self, email, password, previous="", *, workspace="dach", portal="jscan"):
        email = email.strip().lower()
        with self.connect() as db:
            user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if len(password) > 128:
            raise AuthError(401, "E-Mail-Adresse oder Passwort stimmt nicht.")
        actual = password_hash(password, user["salt"] if user else bytes(16))
        if not user or not compare_digest(actual, user["password"]):
            raise AuthError(401, "E-Mail-Adresse oder Passwort stimmt nicht.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
            if not current or not compare_digest(current["password"], user["password"]):
                raise AuthError(401, "E-Mail-Adresse oder Passwort stimmt nicht.")
            user = current
            if user["status"] != "approved":
                message = "Dein Konto wartet auf die Freigabe." if user["status"] == "pending" else "Dein Konto ist gesperrt."
                raise AuthError(403, message)
            if portal not in ("jscan", "court") or (portal == "court") != (user["role"] == "court"):
                raise AuthError(403, "Bitte wähle den passenden Anmeldebereich.")
            if portal == "jscan" and workspace not in self.workspaces(user):
                raise AuthError(403, "Für diese Umgebung fehlt die Freigabe. Bitte wende dich an Harm.")
            if previous:
                db.execute("DELETE FROM sessions WHERE token=?", (hash_token(previous),))
            stage = "challenge" if user["totp_secret"] or self.has_passkey(user["id"], db) else "full"
            return stage, self.new_session(db, user["id"], stage)

    def has_passkey(self, identifier, db=None):
        if db is None:
            with self.connect() as connection:
                return self.has_passkey(identifier, connection)
        return bool(db.execute("SELECT 1 FROM passkeys WHERE user_id=? LIMIT 1", (identifier,)).fetchone())

    def consume_code(self, db, user, code):
        counter = matching_counter(user["totp_secret"], code, user["last_counter"]) if user["totp_secret"] else None
        if counter is not None:
            db.execute("UPDATE users SET last_counter=? WHERE id=?", (counter, user["id"]))
            return
        if re.fullmatch(r"[A-Fa-f0-9]{16}", code):
            if db.execute("DELETE FROM recovery WHERE user_id=? AND code=?",
                          (user["id"], hash_token(code.lower()))).rowcount:
                return
        raise AuthError(401, "Der Sicherheitscode ist ungültig oder wurde schon verwendet.")

    def verify(self, token, code):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            user = self.lookup(db, token, "challenge")
            if not user:
                raise AuthError(401, "Bitte melde dich erneut an.")
            self.consume_code(db, user, code)
            db.execute("DELETE FROM sessions WHERE token=?", (hash_token(token),))
            return self.new_session(db, user["id"], "full")

    def logout(self, token):
        with self.connect() as db:
            if token:
                db.execute("DELETE FROM sessions WHERE token=?", (hash_token(token),))

    def enrollment(self, token, password):
        user = self.user(token)
        if not user or len(password) > 128 or not compare_digest(password_hash(password, user["salt"]), user["password"]):
            raise AuthError(401, "Das Passwort stimmt nicht.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            user = self.lookup(db, token, "full")
            if not user or user["totp_secret"]:
                raise AuthError(409, "Die Authenticator-App ist bereits eingerichtet oder die Sitzung ist abgelaufen.")
            secret = base64.b32encode(secrets.token_bytes(20)).decode()
            db.execute("UPDATE sessions SET enrollment=? WHERE token=?", (secret, hash_token(token)))
            return secret

    def qr_uri(self, token):
        user = self.user(token)
        if not user or not user["enrollment"] or user["totp_secret"]:
            raise AuthError(404, "Starte zuerst die Einrichtung.")
        issuer = "Sposearch"
        label = quote(f"{issuer}:{user['email']}", safe=":")
        return f"otpauth://totp/{label}?" + urlencode({"secret": user["enrollment"], "issuer": issuer})

    def confirm(self, token, code):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            user = self.lookup(db, token, "full")
            if not user or not user["enrollment"] or user["totp_secret"]:
                raise AuthError(409, "Starte zuerst die Einrichtung.")
            counter = matching_counter(user["enrollment"], code)
            if counter is None:
                raise AuthError(400, "Der Sicherheitscode stimmt nicht.")
            db.execute("UPDATE users SET totp_secret=?, last_counter=? WHERE id=?",
                       (user["enrollment"], counter, user["id"]))
            db.execute("DELETE FROM sessions WHERE user_id=? AND token<>?", (user["id"], hash_token(token)))
            db.execute("UPDATE sessions SET enrollment=NULL WHERE token=?", (hash_token(token),))
            return self.recovery_codes(db, user["id"], replace=True)

    @staticmethod
    def recovery_codes(db, identifier, *, replace=False):
        if not replace and db.execute("SELECT 1 FROM recovery WHERE user_id=? LIMIT 1", (identifier,)).fetchone():
            return []
        db.execute("DELETE FROM recovery WHERE user_id=?", (identifier,))
        codes = [secrets.token_hex(8) for _ in range(8)]
        db.executemany("INSERT INTO recovery VALUES (?,?)",
                       ((identifier, hash_token(code)) for code in codes))
        return codes

    @staticmethod
    def workspaces(user):
        return WORKSPACES if user["role"] == "admin" else tuple(
            workspace for workspace in WORKSPACES if workspace in user["workspaces"].split(",")
        )

    def set_workspaces(self, identifier, workspaces):
        if type(identifier) is not int or not isinstance(workspaces, list) or any(
            workspace not in WORKSPACES for workspace in workspaces
        ):
            raise AuthError(400, "Ungültige Eingabe.")
        values = ",".join(workspace for workspace in WORKSPACES if workspace in workspaces)
        with self.connect() as db:
            if not db.execute("UPDATE users SET workspaces=? WHERE id=? AND role='member'",
                              (values, identifier)).rowcount:
                raise AuthError(404, "Benutzerkonto nicht gefunden.")

    def list_members(self):
        with self.connect() as db:
            rows = db.execute(
                """SELECT id, email, name, status, role, workspaces FROM users
                   WHERE role='member' ORDER BY status='pending' DESC, created DESC"""
            )
            return [{"id": row["id"], "email": row["email"], "name": row["name"],
                     "status": row["status"], "workspaces": self.workspaces(row)} for row in rows]

    def delete_member(self, identifier):
        if type(identifier) is not int:
            raise AuthError(400, "Ungültiges Benutzerkonto.")
        with self.connect() as db:
            if not db.execute("DELETE FROM users WHERE id=? AND role='member'", (identifier,)).rowcount:
                raise AuthError(404, "Benutzerkonto nicht gefunden.")
            db.execute("DELETE FROM mail_outbox WHERE user_id=?", (identifier,))

    def request_password_reset(self, *, email=None, identifier=None):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if identifier is not None:
                user = db.execute("SELECT id FROM users WHERE id=? AND status='approved' AND role='member'",
                                  (identifier,)).fetchone()
                if not user:
                    raise AuthError(404, "Das Konto ist nicht freigegeben oder fehlt.")
            else:
                user = db.execute("SELECT id FROM users WHERE email=? AND status='approved'", (email,)).fetchone()
                if not user:
                    return
            user_id = user["id"]
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM password_resets WHERE expires<=? OR user_id=?", (int(time()), user_id))
            db.execute("INSERT INTO password_resets VALUES (?,?,?,?)",
                       (user_id, hash_token(token), token, int(time()) + 1800))
            db.execute("DELETE FROM mail_outbox WHERE kind='reset' AND user_id=?", (user_id,))
            queue_mail(db, "reset", user_id)

    def reset_password(self, token, password):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            raise AuthError(400, "Der Link ist ungültig oder abgelaufen.")
        if not 14 <= len(password) <= 128:
            raise AuthError(400, "Das Passwort muss 14 bis 128 Zeichen lang sein.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT user_id FROM password_resets JOIN users ON users.id=user_id
                WHERE token_hash=? AND expires>? AND status='approved'""", (hash_token(token), int(time()))).fetchone()
            if not row:
                raise AuthError(400, "Der Link ist ungültig oder abgelaufen.")
            salt = secrets.token_bytes(16)
            user_id = row["user_id"]
            db.execute("UPDATE users SET salt=?,password=? WHERE id=?", (salt, password_hash(password, salt), user_id))
            db.execute("DELETE FROM password_resets WHERE user_id=?", (user_id,))
            db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
            db.execute("DELETE FROM mail_outbox WHERE kind='reset' AND user_id=?", (user_id,))

    def update_member(self, identifier, status, *, pending_only=False):
        if status not in {"approved", "blocked", "rejected"} or type(identifier) is not int:
            raise AuthError(400, "Ungültiger Benutzerstatus.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            user = db.execute("SELECT status FROM users WHERE id=? AND role='member'", (identifier,)).fetchone()
            if not user:
                raise AuthError(404, "Benutzerkonto nicht gefunden.")
            previous = user["status"]
            if previous == status:
                return
            if (pending_only or status == "rejected") and previous != "pending":
                raise AuthError(409, "Diese Registrierung wurde bereits bearbeitet.")
            db.execute("UPDATE users SET status=? WHERE id=?", (status, identifier))
            if status in {"blocked", "rejected"}:
                db.execute("DELETE FROM sessions WHERE user_id=?", (identifier,))
                db.execute("DELETE FROM password_resets WHERE user_id=?", (identifier,))
                db.execute("DELETE FROM mail_outbox WHERE kind='reset' AND user_id=?", (identifier,))
            if status == "approved":
                queue_mail(db, "approved", identifier)


if __name__ == "__main__":
    from argparse import ArgumentParser
    from getpass import getpass
    from os import environ

    parser = ArgumentParser(description="Einmalig das Administratorkonto anlegen.")
    parser.add_argument("email")
    parser.add_argument("--name", default="Harm Siemer")
    args = parser.parse_args()
    try:
        password = getpass("Passwort (mindestens 14 Zeichen): ")
        if password != getpass("Passwort wiederholen: "):
            raise AuthError(400, "Die Passwörter stimmen nicht überein.")
        Accounts(environ["HALLENRADAR_DB"]).register(args.name, args.email, password, admin=True)
    except AuthError as error:
        parser.exit(1, f"{error}\n")
    print("Administratorkonto angelegt.")
