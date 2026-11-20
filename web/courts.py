"""Account-scoped Junckers court portal and request delivery."""
from email.message import EmailMessage
from io import BytesIO
from decimal import Decimal, InvalidOperation, ROUND_CEILING
import json
import logging
from pathlib import Path
from secrets import token_bytes, token_urlsafe
import smtplib
from time import time
from urllib.parse import quote, urlencode
from uuid import uuid4
from PIL import Image, ImageOps, UnidentifiedImageError
try:
    from pillow_heif import register_heif_opener
    register_heif_opener(thumbnails=False)
except ImportError:
    pass  # Minimal local installations still support JPEG, PNG and WebP.

from web import notifications
from web.auth import AuthError, DEFAULT_LANGUAGE, EMAIL, LANGUAGES, WORKSPACES, hash_token, password_hash
from web.editorial import field

CATALOG = json.loads(Path(__file__).with_name("static").joinpath("shop/catalog.json").read_text())
MAX_FILE = 15 * 1024 * 1024
FILE_TYPES = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".heic": "image/heic", ".heif": "image/heif", ".jfif": "image/jpeg",
              ".webp": "image/webp",
              ".png": "image/png", ".dwg": "application/octet-stream", ".dxf": "application/octet-stream",
              ".docx": "application/octet-stream", ".xlsx": "application/octet-stream",
              ".zip": "application/zip"}


def read_upload(request, maximum):
    length = request.get("CONTENT_LENGTH")
    try:
        length = int(length) if length else None
    except (ValueError, TypeError):
        raise AuthError(400, "Ungültige Dateigröße.") from None
    if length is not None and length > maximum:
        raise AuthError(413, "Die Datei ist zu groß.")
    if length is None and not request.get("wsgi.input_terminated"):
        raise AuthError(400, "Die Datei konnte nicht vollständig gelesen werden.")
    content = request["wsgi.input"].read(maximum + 1 if length is None else max(0, length))
    if len(content) > maximum:
        raise AuthError(413, "Die Datei ist zu groß.")
    if not content or length is not None and len(content) != length:
        raise AuthError(400, "Die Datei konnte nicht vollständig gelesen werden.")
    return content


def compress_image(raw, *, profile=False):
    try:
        with Image.open(BytesIO(raw)) as original:
            if original.format not in {"JPEG", "MPO", "PNG", "WEBP", "HEIF", "HEIC", "AVIF"}:
                logging.getLogger(__name__).warning("Court image format rejected: %s", original.format)
                raise AuthError(400, "Dieses Bildformat wird nicht unterstützt. Bitte JPG, PNG, WebP oder HEIC verwenden.")
            # Camera JPEGs can carry multiple pictures (MPO). Store the primary
            # picture as a normal WebP; do not retain the multi-picture original.
            original.seek(0)
            if original.width * original.height > 50000000:
                raise AuthError(400, "Das Bild hat mehr als 50 Megapixel. Bitte vorher verkleinern.")
            if profile and original.format == "JPEG":
                original.draft("RGB", (2048, 2048))
            original.load()
            normalized = ImageOps.exif_transpose(original)
            normalized = normalized.convert("RGBA" if "A" in normalized.getbands() or "transparency" in original.info else "RGB")
            if profile:
                normalized.thumbnail((1024, 1024))
            output = BytesIO()
            # Library images retain their resolution and pixels, including text in drawings.
            normalized.save(output, format="WEBP", quality=80 if profile else 100,
                            lossless=not profile, method=6)
            content = output.getvalue()
            if not profile and original.format in {"JPEG", "PNG", "WEBP"} and len(content) >= len(raw):
                return raw, Image.MIME[original.format]
            return content, "image/webp"
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError) as error:
        logging.getLogger(__name__).warning("Court image decode/encode failed: %s", type(error).__name__)
        raise AuthError(400, "Das Bild konnte nicht verarbeitet werden. Bitte als JPG oder PNG exportieren und erneut versuchen.") from None


def estimate(item):
    """Validate selected SKU and calculate full packs using decimal arithmetic."""
    def number(key):
        try:
            value = Decimal(str(item.get(key, "")))
            if not value.is_finite() or not 0 < value <= 1000000:
                raise ValueError
            return value
        except (InvalidOperation, ValueError):
            raise AuthError(400, "Ungültige Eingabe.") from None
    if not isinstance(item, dict) or not isinstance(item.get("product"), str) or item.get("product") not in CATALOG:
        raise AuthError(400, "Ungültige Eingabe.")
    product = CATALOG[item["product"]]
    variant = item.get("variant")
    if not isinstance(variant, str) or variant not in product["variants"]:
        raise AuthError(400, "Ungültige Eingabe.")
    pack = number("pack")
    if pack not in [Decimal(str(size)) for size in product["variants"][variant]]:
        raise AuthError(400, "Ungültige Eingabe.")
    mode = item.get("mode")
    low = high = Decimal(0)
    basis = ""
    if mode == "manual":
        quantity = number("quantity")
        if quantity != quantity.to_integral_value():
            raise AuthError(400, "Ungültige Eingabe.")
    else:
        kind = product.get("calculator")
        if mode == "lines" and kind == "lines":
            length, width = number("length"), number("width")
            low = high = length * width / Decimal(600)
            basis = f"{length} m × {width} cm; 120 m × 5 cm ≈ 1 L"
        elif mode == "area" and kind:
            area = number("area")
            coats = number("coats")
            allowed = [1] if kind == "lines" or kind == "primer" and variant == "Clear" else [1, 2]
            if coats not in allowed:
                raise AuthError(400, "Ungültige Eingabe.")
            a, b = product["coverage"]
            low, high = area * coats / Decimal(b), area * coats / Decimal(a)
            basis = f"{area} m² × {coats}; {a}–{b} m²/L"
        else:
            raise AuthError(400, "Ungültige Eingabe.")
        quantity = (high / pack).to_integral_value(rounding=ROUND_CEILING)
    if not 1 <= quantity <= 999:
        raise AuthError(400, "Ungültige Eingabe.")
    return {"quantity": int(quantity), "litresMin": float(low), "litresMax": float(high),
            "totalLitres": float(quantity * pack), "basis": basis,
            "summary": f'{product["name"]} · {variant} · {quantity} × {pack} L = {quantity * pack} L',
            "selection": {key: item[key] for key in ("product", "variant", "pack", "mode", "quantity", "area", "coats", "length", "width") if key in item}}


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS court_buddies (user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS court_buddy_contact (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            phone TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS court_members (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            buddy INTEGER REFERENCES users(id) ON DELETE SET NULL,
            company TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS customer_courts (
            id TEXT PRIMARY KEY, member INTEGER NOT NULL REFERENCES court_members(user_id) ON DELETE CASCADE,
            name TEXT NOT NULL, location TEXT NOT NULL, details TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS court_files (
            id TEXT PRIMARY KEY, court TEXT NOT NULL REFERENCES customer_courts(id) ON DELETE CASCADE,
            name TEXT NOT NULL, mime TEXT NOT NULL, content BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS court_photos (
            court TEXT PRIMARY KEY REFERENCES customer_courts(id) ON DELETE CASCADE,
            version TEXT NOT NULL, content BLOB NOT NULL, mime TEXT NOT NULL DEFAULT 'image/jpeg');
        CREATE TABLE IF NOT EXISTS court_mail (
            id TEXT PRIMARY KEY, member INTEGER NOT NULL REFERENCES court_members(user_id) ON DELETE CASCADE,
            subject TEXT NOT NULL, body TEXT NOT NULL, next_attempt INTEGER NOT NULL DEFAULT 0,
            attempts INTEGER NOT NULL DEFAULT 0);
    """)
    if "mime" not in {row["name"] for row in db.execute("PRAGMA table_info(court_photos)")}:
        db.execute("ALTER TABLE court_photos ADD COLUMN mime TEXT NOT NULL DEFAULT 'image/jpeg'")


def managed(db, actor, member):
    row = db.execute("""SELECT c.*,u.name,u.email,u.language FROM court_members c
                        JOIN users u ON u.id=c.user_id WHERE c.user_id=?""", (member,)).fetchone()
    if not row or not (actor["role"] == "admin" or actor["id"] == row["buddy"] and
                       db.execute("SELECT 1 FROM court_buddies WHERE user_id=?", (actor["id"],)).fetchone()):
        raise AuthError(404, "Eintrag nicht gefunden.")
    return row


def buddy(db, value):
    row = db.execute("""SELECT u.id,u.name,u.email FROM court_buddies b JOIN users u ON u.id=b.user_id
                        WHERE u.id=? AND u.status='approved' AND u.role IN ('admin','member')""", (value,)).fetchone()
    if not row:
        raise AuthError(400, "Wähle einen aktiven Court Buddy.")
    return row


def invite(db, body, kind):
    name, email = field(body, "name", 100, True), field(body, "email", 254, True).lower()
    language = field(body, "language", 2) or DEFAULT_LANGUAGE
    workspace = field(body, "workspace", 8) or "dach"
    if not EMAIL.fullmatch(email) or language not in LANGUAGES or workspace not in WORKSPACES:
        raise AuthError(400, "Ungültige Eingabe.")
    if db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        raise AuthError(409, "Diese Adresse wurde bereits registriert.")
    db.execute("UPDATE user_sequence SET last_id=last_id+1 WHERE singleton=1")
    identifier = db.execute("SELECT last_id FROM user_sequence WHERE singleton=1").fetchone()[0]
    salt, token = token_bytes(16), token_urlsafe(32)
    db.execute("""INSERT INTO users(id,email,name,salt,password,status,role,created,language,workspaces)
                  VALUES (?,?,?,?,?,'approved',?,?,?,?)""",
               (identifier, email, name, salt, password_hash(token_urlsafe(48), salt),
                "court" if kind == "customer" else "member", int(time()), language,
                "" if kind == "customer" else workspace))
    db.execute("INSERT INTO password_resets(user_id,token_hash,delivery_token,expires) VALUES (?,?,?,?)",
               (identifier, hash_token(token), None, int(time()) + 72 * 3600))
    return identifier, token


def data(db, actor):
    admin = actor["role"] == "admin"
    customer = actor["role"] == "court"
    manager = admin or bool(db.execute("SELECT 1 FROM court_buddies WHERE user_id=?", (actor["id"],)).fetchone())
    if not customer and not manager:
        raise AuthError(403, "Dafür fehlt die Berechtigung.")
    query = """SELECT c.*,u.name,u.email,u.language,b.name AS buddyName,b.email AS buddyEmail,
               COALESCE(bc.phone, '') AS buddyPhone
               FROM court_members c JOIN users u ON u.id=c.user_id LEFT JOIN users b ON b.id=c.buddy
               LEFT JOIN court_buddy_contact bc ON bc.user_id=c.buddy"""
    members = [dict(row) for row in db.execute(query + (
        " WHERE c.user_id=?" if customer else "" if admin else " WHERE c.buddy=?"
    ), () if admin else (actor["id"],))]
    for member in members:
        member["courts"] = [dict(row) for row in db.execute(
            "SELECT * FROM customer_courts WHERE member=? ORDER BY name", (member["user_id"],))]
        for court in member["courts"]:
            court["canDeleteFiles"] = admin or actor["id"] == member["buddy"] and manager and not customer
            photo = db.execute("SELECT version FROM court_photos WHERE court=?", (court["id"],)).fetchone()
            court["photo"] = "/api/courts/photo?" + urlencode({"id":court["id"], "v":photo[0]}) if photo else ""
            court["files"] = [dict(row) for row in db.execute(
                "SELECT id,name,LENGTH(content) AS size FROM court_files WHERE court=? ORDER BY name", (court["id"],))]
    staff = [dict(row) for row in db.execute("""SELECT u.id,u.name,u.email,b.user_id IS NOT NULL AS buddy,COALESCE(bc.phone,'') AS phone
        FROM users u LEFT JOIN court_buddies b ON b.user_id=u.id
        LEFT JOIN court_buddy_contact bc ON bc.user_id=u.id
        WHERE u.status='approved' AND u.role IN ('admin','member') ORDER BY u.name""")] if admin else []
    own = db.execute("SELECT phone FROM court_buddy_contact WHERE user_id=?", (actor["id"],)).fetchone()
    return {"isBuddy": bool(db.execute("SELECT 1 FROM court_buddies WHERE user_id=?", (actor["id"],)).fetchone()), "buddyPhone": own[0] if own else "", "members": members, "staff": staff, "admin": admin, "customer": customer, "catalog": CATALOG}


def route(store, actor, method, action, body, request, env):
    if action == "estimate" and method == "POST" and actor["role"] == "court":
        return estimate(body)
    if action == "invitation-draft" and method == "POST":
        with store.connect() as db:
            initialize(db)
            member = db.execute("SELECT id,name,email,language,role FROM users WHERE id=? AND status='approved'",
                                (body.get("id"),)).fetchone()
            if not member:
                raise AuthError(404, "Eintrag nicht gefunden.")
            if actor["role"] != "admin":
                managed(db, actor, member["id"])
            elif member["role"] != "court" and not db.execute(
                    "SELECT 1 FROM court_buddies WHERE user_id=?", (member["id"],)).fetchone():
                raise AuthError(403, "Dafür fehlt die Berechtigung.")
        store.limit([("court-invitation-draft:" + str(actor["id"]), 18)], duration=600)
        try:
            intro = notifications.personal_intro({"purpose": "Invite to COURT-MEMBER" if member["role"] == "court" else "Invite Court Buddy to JSCAN",
                "recipient_name": member["name"], "sender_name": dict(actor).get("name", "Junckers"),
                "language": member["language"]}, env)
        except (RuntimeError, ValueError, OSError):
            raise AuthError(503, "Die KI-Anfrage ist fehlgeschlagen. Bitte versuche es erneut.") from None
        return {"email": member["email"], "intro": intro, "language": member["language"]}
    with store.connect() as db:
        initialize(db)
        if action == "buddy-contact" and method == "POST":
            target = body.get("id", actor["id"])
            if type(target) is not int:
                raise AuthError(400, "Ungültige Eingabe.")
            if actor["role"] != "admin" and target != actor["id"]:
                raise AuthError(403, "Dafür fehlt die Berechtigung.")
            if not db.execute("SELECT 1 FROM court_buddies WHERE user_id=?", (target,)).fetchone():
                raise AuthError(403, "Dafür fehlt die Berechtigung.")
            phone = field(body, "phone", 60)
            db.execute("INSERT INTO court_buddy_contact VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET phone=excluded.phone", (target, phone))
            return {"saved": True}
        if action == "data" and method == "GET":
            return data(db, actor)
        if action == "photo" and method in ("GET", "PUT"):
            if method == "PUT":
                db.execute("BEGIN IMMEDIATE")
            from urllib.parse import parse_qs
            identifier = parse_qs(request.get("QUERY_STRING", "")).get("id", [""])[0]
            court = db.execute("SELECT member FROM customer_courts WHERE id=?", (identifier,)).fetchone()
            if not court:
                raise AuthError(404, "Eintrag nicht gefunden.")
            if method == "PUT" or actor["role"] != "court" or actor["id"] != court["member"]:
                managed(db, actor, court["member"])
            if method == "GET":
                photo = db.execute("SELECT content,mime FROM court_photos WHERE court=?", (identifier,)).fetchone()
                if not photo:
                    raise AuthError(404, "Eintrag nicht gefunden.")
                return photo[0], photo[1], [("Cache-Control", "private, no-store")]
            raw = read_upload(request, 20 * 1024 * 1024)
            content, mime = compress_image(raw, profile=True)
            db.execute("""INSERT INTO court_photos(court,version,content,mime) VALUES (?,?,?,?) ON CONFLICT(court)
                          DO UPDATE SET version=excluded.version,content=excluded.content,mime=excluded.mime""",
                       (identifier, uuid4().hex, content, mime))
            return {"saved": True}
        if action == "file" and method == "GET":
            from urllib.parse import parse_qs
            identifier = parse_qs(request.get("QUERY_STRING", "")).get("id", [""])[0]
            row = db.execute("""SELECT f.*,c.member FROM court_files f JOIN customer_courts c ON c.id=f.court
                                WHERE f.id=?""", (identifier,)).fetchone()
            if not row:
                raise AuthError(404, "Eintrag nicht gefunden.")
            if actor["role"] != "court" or actor["id"] != row["member"]:
                managed(db, actor, row["member"])
            return row["content"], row["mime"], [("Content-Disposition", "attachment; filename*=UTF-8''" + quote(row["name"], safe=""))]
        if method not in ("POST", "PUT"):
            raise AuthError(404, "Seite nicht gefunden.")
        db.execute("BEGIN IMMEDIATE")
        if action in ("delete-file", "delete-photo") and method == "POST":
            identifier = field(body, "id", 40, True)
            if action == "delete-file":
                row = db.execute("SELECT c.member,f.name FROM court_files f JOIN customer_courts c ON c.id=f.court WHERE f.id=?", (identifier,)).fetchone()
            else:
                row = db.execute("SELECT c.member,c.name FROM customer_courts c JOIN court_photos p ON p.court=c.id WHERE c.id=?", (identifier,)).fetchone()
            if not row:
                raise AuthError(404, "Eintrag nicht gefunden.")
            member = managed(db, actor, row["member"])
            if actor["role"] != "admin" and (actor["id"] != member["buddy"] or not db.execute("SELECT 1 FROM court_buddies WHERE user_id=?", (actor["id"],)).fetchone()):
                raise AuthError(403, "Dafür fehlt die Berechtigung.")
            if body.get("confirmation") != row["name"]:
                raise AuthError(400, "Bitte bestätige das Löschen mit dem angezeigten Namen.")
            if action == "delete-file":
                db.execute("DELETE FROM court_files WHERE id=?", (identifier,))
            else:
                db.execute("DELETE FROM court_photos WHERE court=?", (identifier,))
            return {"deleted": True}
        if action in ("delete-member", "delete-court") and method == "POST":
            if actor["role"] != "admin":
                raise AuthError(403, "Dafür fehlt die Berechtigung.")
            identifier = body.get("id")
            if action == "delete-member":
                if type(identifier) is not int:
                    raise AuthError(400, "Ungültige Eingabe.")
                row = db.execute("SELECT name FROM users WHERE id=? AND role='court'", (identifier,)).fetchone()
            else:
                if not isinstance(identifier, str):
                    raise AuthError(400, "Ungültige Eingabe.")
                row = db.execute("SELECT name FROM customer_courts WHERE id=?", (identifier,)).fetchone()
            if not row:
                raise AuthError(404, "Eintrag nicht gefunden.")
            if body.get("confirmation") != row["name"]:
                raise AuthError(400, "Bitte bestätige das Löschen mit dem angezeigten Namen.")
            if action == "delete-member":
                db.execute("DELETE FROM mail_outbox WHERE user_id=?", (identifier,))
                db.execute("DELETE FROM users WHERE id=? AND role='court'", (identifier,))
            else:
                db.execute("DELETE FROM customer_courts WHERE id=?", (identifier,))
            return {"deleted": True}
        if action == "renew-invite":
            member = managed(db, actor, body.get("id"))
            token = token_urlsafe(32)
            db.execute("DELETE FROM password_resets WHERE user_id=?", (member["user_id"],))
            db.execute("INSERT INTO password_resets(user_id,token_hash,delivery_token,expires) VALUES (?,?,?,?)",
                       (member["user_id"], hash_token(token), None, int(time()) + 72 * 3600))
            return {"id": member["user_id"], "invite": env["HALLENRADAR_WEB_ORIGIN"].rstrip("/") + "/?" + urlencode({
                "portal": "court", "lang": member["language"]}) + "#reset=" + token}
        if action in ("service", "order") and actor["role"] == "court":
            if not notifications.configured(notifications.court_env(env)):
                raise AuthError(503, "Die E-Mail-Funktion ist noch nicht eingerichtet.")
            member = db.execute("SELECT * FROM court_members WHERE user_id=?", (actor["id"],)).fetchone()
            recipient = buddy(db, member["buddy"]) if member else None
            court_id = field(body, "court", 40, action == "order")
            court = db.execute("SELECT * FROM customer_courts WHERE id=? AND member=?", (court_id, actor["id"])).fetchone() if court_id else None
            if court_id and not court:
                raise AuthError(404, "Eintrag nicht gefunden.")
            note = field(body, "message", 5000, action == "service")
            lines = []
            if action == "order":
                selections = body.get("selections")
                if selections is not None:
                    if not isinstance(selections, list) or not 1 <= len(selections) <= 50:
                        raise AuthError(400, "Ungültige Eingabe.")
                    for selection in selections:
                        calculated = estimate(selection)
                        lines.extend([calculated["summary"], calculated["basis"]])
                        if calculated["litresMax"]:
                            lines.append(f'Estimated need: {calculated["litresMin"]:.2f}–{calculated["litresMax"]:.2f} L; rounded up to full packs.')
                else:
                    raise AuthError(400, "Bitte lade die Seite neu und wähle die Gebindegröße aus.")
            subject = "J-SHOP · Bestellanfrage" if action == "order" else "COURT-MEMBER · Serviceanfrage"
            text = "\n".join([f'Hallo {recipient["name"]},', "", "eine neue Anfrage wartet auf dich.",
                f'Kunde: {actor["name"]} <{actor["email"]}>', f'Organisation: {member["company"]}',
                f'Telefon: {member["phone"]}', f'Adresse: {member["address"]}',
                f'Court: {court["name"]} ({court["location"]})' if court else "Court: allgemein",
                "", *lines, note, "", "Vielen Dank!", "Junckers COURT-MEMBER"])
            db.execute("INSERT INTO court_mail(id,member,subject,body) VALUES (?,?,?,?)",
                       (uuid4().hex, actor["id"], subject, text))
            return {"queued": True}
        is_admin = actor["role"] == "admin"
        is_buddy = bool(db.execute("SELECT 1 FROM court_buddies WHERE user_id=?", (actor["id"],)).fetchone())
        if action in ("buddy", "invite-buddy", "invite-customer") and (is_admin or action == "invite-customer" and is_buddy):
            if action == "buddy":
                identifier = body.get("id")
                if type(identifier) is not int or not db.execute(
                    "SELECT 1 FROM users WHERE id=? AND status='approved' AND role IN ('admin','member')", (identifier,)
                ).fetchone():
                    raise AuthError(400, "Ungültige Eingabe.")
                db.execute("INSERT OR IGNORE INTO court_buddies VALUES (?)", (identifier,))
                return {"saved": True}
            is_customer = action == "invite-customer"
            assigned = buddy(db, body.get("buddy") if is_admin else actor["id"])["id"] if is_customer else None
            identifier, token = invite(db, body, "customer" if is_customer else "buddy")
            if is_customer:
                db.execute("INSERT INTO court_members(user_id,buddy,company,phone,address) VALUES (?,?,?,?,?)",
                           (identifier, assigned, field(body, "company", 200), field(body, "phone", 60), field(body, "address", 500)))
            else:
                db.execute("INSERT INTO court_buddies VALUES (?)", (identifier,))
            link = env["HALLENRADAR_WEB_ORIGIN"].rstrip("/") + "/?" + urlencode({
                "portal": "court" if is_customer else "jscan", "lang": field(body, "language", 2) or DEFAULT_LANGUAGE
            }) + "#reset=" + token
            return {"id": identifier, "invite": link}
        if actor["role"] == "court":
            raise AuthError(403, "Dafür fehlt die Berechtigung.")
        if action == "member" and method == "POST":
            identifier = body.get("id")
            member = managed(db, actor, identifier)
            name, email = field(body, "name", 100, True), field(body, "email", 254, True).lower()
            if not EMAIL.fullmatch(email):
                raise AuthError(400, "Ungültige Eingabe.")
            if db.execute("SELECT 1 FROM users WHERE email=? AND id<>?", (email, identifier)).fetchone():
                raise AuthError(409, "Diese Adresse wurde bereits registriert.")
            assigned = buddy(db, body.get("buddy"))["id"] if actor["role"] == "admin" else member["buddy"]
            if email != member["email"]:
                db.execute("DELETE FROM sessions WHERE user_id=?", (identifier,))
                db.execute("DELETE FROM password_resets WHERE user_id=?", (identifier,))
            db.execute("UPDATE users SET name=?,email=? WHERE id=?", (name, email, identifier))
            db.execute("UPDATE court_members SET buddy=?,company=?,phone=?,address=? WHERE user_id=?",
                       (assigned, field(body, "company", 200), field(body, "phone", 60), field(body, "address", 500), identifier))
            return {"saved": True}
        if action == "court" and method == "POST":
            identifier = body.get("member")
            managed(db, actor, identifier)
            key = field(body, "id", 40)
            values = (field(body, "name", 160, True), field(body, "location", 200), field(body, "details", 3000))
            if key:
                if not db.execute("UPDATE customer_courts SET name=?,location=?,details=? WHERE id=? AND member=?",
                                  (*values, key, identifier)).rowcount:
                    raise AuthError(404, "Eintrag nicht gefunden.")
            else:
                db.execute("INSERT INTO customer_courts VALUES (?,?,?,?,?)", (uuid4().hex, identifier, *values))
            return {"saved": True}
        if action == "file" and method == "PUT":
            from urllib.parse import parse_qs, unquote
            court_id = parse_qs(request.get("QUERY_STRING", "")).get("court", [""])[0]
            row = db.execute("SELECT member FROM customer_courts WHERE id=?", (court_id,)).fetchone()
            if not row:
                raise AuthError(404, "Eintrag nicht gefunden.")
            managed(db, actor, row["member"])
            name = unquote(request.get("HTTP_X_FILE_NAME", "")).replace("\\", "/").rsplit("/", 1)[-1]
            name = "".join(char for char in name if char.isprintable())[:160]
            mime = FILE_TYPES.get(Path(name).suffix.lower())
            if not mime:
                raise AuthError(400, "Dateityp oder Dateigröße ist nicht zulässig.")
            content = read_upload(request, 20 * 1024 * 1024 if mime.startswith("image/") else MAX_FILE)
            if mime.startswith("image/"):
                content, mime = compress_image(content)
                name = str(Path(name).with_suffix({"image/webp":".webp", "image/jpeg":".jpg", "image/png":".png"}[mime]))
            db.execute("INSERT INTO court_files VALUES (?,?,?,?,?)", (uuid4().hex, court_id, name, mime, content))
            return {"saved": True}
        raise AuthError(403, "Dafür fehlt die Berechtigung.")


def deliver(store, env):
    env = notifications.court_env(env)
    if not notifications.configured(env):
        return
    with store.connect() as db:
        initialize(db)
        rows = db.execute("""SELECT m.*, b.email AS recipient,u.email AS sender FROM court_mail m
            JOIN court_members c ON c.user_id=m.member JOIN users u ON u.id=c.user_id
            JOIN court_buddies cb ON cb.user_id=c.buddy JOIN users b ON b.id=c.buddy
            WHERE m.next_attempt<=? AND b.status='approved' AND u.status='approved'
            ORDER BY m.next_attempt LIMIT 20""", (int(time()),)).fetchall()
    for row in rows:
        msg = EmailMessage()
        msg["From"] = env.get("SMTP_FROM") or env["SMTP_USER"]
        msg["To"], msg["Reply-To"], msg["Subject"] = row["recipient"], row["sender"], row["subject"]
        msg.set_content(row["body"])
        try:
            notifications.send(msg, env)
        except (OSError, smtplib.SMTPException, ValueError) as error:
            logging.getLogger(__name__).warning("Court request delivery failed (%s)", type(error).__name__)
            with store.connect() as db:
                db.execute("UPDATE court_mail SET attempts=attempts+1,next_attempt=? WHERE id=?",
                           (int(time()) + min(3600, 60 * 2 ** min(row["attempts"], 6)), row["id"]))
        else:
            with store.connect() as db:
                db.execute("DELETE FROM court_mail WHERE id=?", (row["id"],))
