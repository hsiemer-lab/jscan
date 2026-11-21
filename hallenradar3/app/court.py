"""COURT-MEMBER: customers, their courts and documents, service and J-SHOP requests.

Roles: the owner manages everything; colleagues the owner has made Court Buddy look after the
Court Members assigned to them; customers (role kunde) see only their own courts.
Requests are kept in the app for the Court Buddy; the server only sends a short notice mail
(a system mail). Replies to customers go out through Outlook like every other contact mail.
"""
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from io import BytesIO
import json
from pathlib import Path
import secrets
from urllib.parse import quote, unquote

from fastapi import Depends, HTTPException, Request, Response
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel

from . import auth, invitations, notify
from .db import now
from .regions import REGIONS

try:  # iPhone photos
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:  # pragma: no cover
    pass

CATALOG = json.loads((Path(__file__).resolve().parent.parent / "static" / "shop" / "catalog.json").read_text())
FILE_LIMIT = 15 * 1024 * 1024
PHOTO_LIMIT = 20 * 1024 * 1024
FILE_TYPES = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".jfif": "image/jpeg",
              ".png": "image/png", ".webp": "image/webp", ".heic": "image/heic", ".heif": "image/heif",
              ".dwg": "application/octet-stream", ".dxf": "application/octet-stream",
              ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
              ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
              ".csv": "text/csv", ".zip": "application/zip"}

TEXTS = {
    "subject": {"de": "COURT-MEMBER: neue {kind} von {name}", "en": "COURT-MEMBER: new {kind} from {name}",
                "da": "COURT-MEMBER: ny {kind} fra {name}"},
    "kind": {"service": {"de": "Serviceanfrage", "en": "service request", "da": "serviceanmodning"},
             "bestellung": {"de": "Bestellanfrage", "en": "order request", "da": "bestillingsanmodning"}},
    "body": {
        "de": "Hallo {buddy},\n\n{name} ({company}) hat eine {kind} geschickt.\nCourt: {court}\n\n{text}\n\n"
              "Antworten und erledigen in JSCAN unter COURT-MEMBER → Anfragen:\n{link}\n",
        "en": "Hello {buddy},\n\n{name} ({company}) has sent a {kind}.\nCourt: {court}\n\n{text}\n\n"
              "Reply and close it in JSCAN under COURT-MEMBER → Requests:\n{link}\n",
        "da": "Hej {buddy},\n\n{name} ({company}) har sendt en {kind}.\nCourt: {court}\n\n{text}\n\n"
              "Svar og afslut den i JSCAN under COURT-MEMBER → Anmodninger:\n{link}\n"},
}


def error(status: int, message: str):
    raise HTTPException(status, message)


# --- J-SHOP quantity calculation -------------------------------------------------
def estimate(item: dict) -> dict:
    """Validate the selected product and pack and round up to full packs (decimal arithmetic)."""
    def number(key):
        try:
            value = Decimal(str(item.get(key, "")))
            if not value.is_finite() or not 0 < value <= 1_000_000:
                raise ValueError
            return value
        except (InvalidOperation, ValueError):
            error(400, "Bitte gültige Werte eingeben.")

    if not isinstance(item, dict) or item.get("product") not in CATALOG:
        error(400, "Unbekanntes Produkt.")
    product = CATALOG[item["product"]]
    variant = item.get("variant")
    if not isinstance(variant, str) or variant not in product["variants"]:
        error(400, "Unbekannte Variante.")
    pack = number("pack")
    if pack not in [Decimal(str(size)) for size in product["variants"][variant]]:
        error(400, "Unbekannte Gebindegröße.")
    mode = item.get("mode")
    low = high = Decimal(0)
    basis = ""
    if mode == "manual":
        quantity = number("quantity")
        if quantity != quantity.to_integral_value():
            error(400, "Bitte eine ganze Anzahl Gebinde eingeben.")
    else:
        kind = product.get("calculator")
        if mode == "lines" and kind == "lines":
            length, width = number("length"), number("width")
            low = high = length * width / Decimal(600)  # 120 m × 5 cm ≈ 1 L
            basis = f"{length} m × {width} cm; 120 m × 5 cm ≈ 1 L"
        elif mode == "area" and kind:
            area, coats = number("area"), number("coats")
            single = kind == "lines" or (kind == "primer" and variant == "Clear")
            if coats not in ([1] if single else [1, 2]):
                error(400, "Ungültige Anzahl Aufträge.")
            a, b = product["coverage"]
            low, high = area * coats / Decimal(b), area * coats / Decimal(a)
            basis = f"{area} m² × {coats}; {a}–{b} m²/L"
        else:
            error(400, "Ungültige Mengenbestimmung.")
        quantity = (high / pack).to_integral_value(rounding=ROUND_CEILING)
    if not 1 <= quantity <= 999:
        error(400, "Die Menge muss zwischen 1 und 999 Gebinden liegen.")
    return {"quantity": int(quantity), "litres_min": float(low), "litres_max": float(high),
            "total_litres": float(quantity * pack), "basis": basis,
            "summary": f"{product['name']} · {variant} · {quantity} × {pack} L = {quantity * pack} L",
            "selection": {k: item[k] for k in ("product", "variant", "pack", "mode", "quantity", "area", "coats", "length", "width")
                          if k in item}}


# --- images and files ------------------------------------------------------------
def court_photo(raw: bytes) -> bytes:
    """Court profile photo as JPEG, at most 1600 px."""
    try:
        with Image.open(BytesIO(raw)) as source:
            if source.format not in {"JPEG", "MPO", "PNG", "WEBP", "HEIF", "HEIC", "AVIF"}:
                raise ValueError("format")
            if source.width * source.height > 50_000_000:
                error(400, "Das Bild hat mehr als 50 Megapixel. Bitte vorher verkleinern.")
            source.seek(0)
            if source.format in {"JPEG", "MPO"}:
                source.draft("RGB", (1600, 1600))
            image = ImageOps.exif_transpose(source).convert("RGBA")
            image.thumbnail((1600, 1600))
            flat = Image.new("RGB", image.size, "white")
            flat.paste(image, mask=image.getchannel("A"))
            out = BytesIO()
            flat.save(out, "JPEG", quality=85, optimize=True)
            return out.getvalue()
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        error(400, "Das Bild konnte nicht verarbeitet werden. Bitte als JPG oder PNG speichern und erneut versuchen.")


def document(raw: bytes, name: str) -> tuple[bytes, str, str]:
    name = "".join(c for c in name.replace("\\", "/").rsplit("/", 1)[-1] if c.isprintable()).strip()[:160]
    suffix = Path(name).suffix.lower()
    if not name or suffix not in FILE_TYPES:
        error(400, "Dieser Dateityp ist nicht erlaubt (PDF, Bilder, DWG/DXF, DOCX, XLSX, CSV, ZIP).")
    if not raw:
        error(400, "Die Datei ist leer.")
    mime = FILE_TYPES[suffix]
    if suffix == ".pdf" and not raw.startswith(b"%PDF-"):
        error(400, "Die Datei ist kein gültiges PDF.")
    if mime.startswith("image/"):  # browsers cannot show HEIC: keep a JPEG for every image
        if suffix in (".heic", ".heif"):
            raw = court_photo(raw)
            name, mime = str(Path(name).with_suffix(".jpg")), "image/jpeg"
        else:
            try:
                with Image.open(BytesIO(raw)) as check:
                    check.verify()
            except Exception:
                error(400, "Das Bild konnte nicht gelesen werden.")
    return raw, mime, name


def _clean(value, limit: int) -> str:
    return str(value or "").strip()[:limit]


# --- routes ----------------------------------------------------------------------
def mount(app, db, settings, state, current, owner, read_body, localize):
    def is_buddy(user) -> bool:
        return user["role"] == "inhaber" or (user["role"] == "kollege" and bool(user.get("court_buddy")))

    def staff(user=Depends(current)):
        row = db.one("SELECT court_buddy FROM users WHERE id=?", (user["id"],))
        user = {**user, "court_buddy": row["court_buddy"] if row else 0}
        if not is_buddy(user):
            error(403, "Nur für Court Buddies. Der Inhaber kann dich unter Team freischalten.")
        return user

    def managed_member(user, member_id: int) -> dict:
        member = db.one("SELECT m.*, u.name, u.email, u.language FROM court_members m JOIN users u ON u.id=m.user_id "
                        "WHERE m.user_id=?", (member_id,))
        if not member or (user["role"] != "inhaber" and member["buddy_id"] != user["id"]):
            error(404, "Court Member nicht gefunden.")
        return member

    def court_for(user, court_id: int, write: bool = False) -> dict:
        court = db.one("SELECT id, member_id, name, location, details, photo_version FROM courts WHERE id=?", (court_id,))
        if not court:
            error(404, "Court nicht gefunden.")
        if user["role"] == "kunde" and not write:
            if court["member_id"] != user["id"]:
                error(404, "Court nicht gefunden.")
        else:
            staff_user = staff(user)
            managed_member(staff_user, court["member_id"])
        return court

    def buddy_row(buddy_id) -> dict:
        row = db.one("SELECT id, name, email, phone, language FROM users WHERE id=? AND active=1 AND approved=1 "
                     "AND (role='inhaber' OR (role='kollege' AND court_buddy=1))", (buddy_id,))
        if not row:
            error(400, "Bitte einen aktiven Court Buddy wählen.")
        return row

    def courts_of(member_id: int, user) -> list[dict]:
        courts = db.all("SELECT id, name, location, details, photo_version FROM courts WHERE member_id=? ORDER BY name", (member_id,))
        for c in courts:
            c["photo"] = f"/api/court/courts/{c['id']}/photo?v={c['photo_version']}" if c["photo_version"] else ""
            c["files"] = db.all("SELECT id, name, size, created FROM court_files WHERE court_id=? ORDER BY name", (c["id"],))
        return courts

    def requests_where(sql: str, params) -> list[dict]:
        rows = db.all("SELECT r.*, u.name AS member_name, u.email AS member_email, u.language AS member_language, "
                      "m.company, m.phone AS member_phone, c.name AS court_name FROM court_requests r "
                      "JOIN court_members m ON m.user_id=r.member_id JOIN users u ON u.id=r.member_id "
                      f"LEFT JOIN courts c ON c.id=r.court_id WHERE {sql} ORDER BY r.status='erledigt', r.created DESC LIMIT 200",
                      params)
        for r in rows:
            r["items"] = json.loads(r["items"])
        return rows

    @app.get("/api/court")
    def overview(user=Depends(current)):
        if user["role"] == "kunde":
            member = db.one("SELECT m.company, m.phone, m.address, b.name AS buddy_name, b.email AS buddy_email, "
                            "b.phone AS buddy_phone FROM court_members m LEFT JOIN users b ON b.id=m.buddy_id "
                            "WHERE m.user_id=?", (user["id"],)) or {}
            courts = courts_of(user["id"], user)
            requests = requests_where("r.member_id=?", (user["id"],))
            pending = localize(user, [(c, "details") for c in courts])
            return {"view": "kunde", "member": member, "courts": courts, "requests": requests,
                    "catalog": CATALOG, "translating": pending}
        row = db.one("SELECT court_buddy, phone FROM users WHERE id=?", (user["id"],))
        user = {**user, "court_buddy": row["court_buddy"]}
        if not is_buddy(user):
            return {"view": "keiner"}
        is_owner = user["role"] == "inhaber"
        where, params = ("1", ()) if is_owner else ("m.buddy_id=?", (user["id"],))
        members = db.all("SELECT m.*, u.name, u.email, u.language, u.active, (u.pw_hash IS NOT NULL) AS activated, "
                         "COALESCE(b.name, '') AS buddy_name FROM court_members m JOIN users u ON u.id=m.user_id "
                         f"LEFT JOIN users b ON b.id=m.buddy_id WHERE {where} ORDER BY u.name", params)
        for m in members:
            m["courts"] = courts_of(m["user_id"], user)
        requests = requests_where("1" if is_owner else "m.buddy_id=?", params)
        pending = localize(user, [(c, "details") for m in members for c in m["courts"]] + [(r, "message") for r in requests])
        buddies = db.all("SELECT id, name, email, phone FROM users WHERE active=1 AND approved=1 AND "
                         "(role='inhaber' OR (role='kollege' AND court_buddy=1)) ORDER BY name") if is_owner else []
        return {"view": "buddy", "owner": is_owner, "phone": row["phone"], "members": members, "requests": requests,
                "buddies": buddies, "catalog": CATALOG, "translating": pending}

    class Phone(BaseModel):
        phone: str

    @app.put("/api/court/phone")
    def save_phone(body: Phone, user=Depends(staff)):
        with db.tx() as conn:
            conn.execute("UPDATE users SET phone=? WHERE id=?", (_clean(body.phone, 60), user["id"]))
        return {"ok": True}

    class Member(BaseModel):
        name: str = ""
        email: str = ""
        company: str = ""
        phone: str = ""
        address: str = ""
        language: str = "de"
        region: str = "dach"
        buddy_id: int | None = None

    def send_invite(member_id: int, inviter: dict, reset: bool) -> dict:
        """Premium invitation from the Court Buddy mailbox; the link is returned for copying as well."""
        result = invitations.send_court(db, settings, member_id, inviter, reset)
        if result["sent"]:
            try:
                state.background(f"mail-court-invite-{member_id}", notify.deliver, db, settings)
            except HTTPException:
                pass
        return result

    @app.post("/api/court/members")
    def add_member(body: Member, user=Depends(staff)):
        buddy = buddy_row(body.buddy_id if user["role"] == "inhaber" and body.buddy_id else user["id"])
        region = body.region if body.region in REGIONS else "dach"
        user_id = auth.create_user(db, body.email, body.name, "kunde", regions=region, language=body.language)
        with db.tx() as conn:
            conn.execute("INSERT INTO court_members (user_id, buddy_id, company, phone, address) VALUES (?,?,?,?,?)",
                         (user_id, buddy["id"], _clean(body.company, 200), _clean(body.phone, 60), _clean(body.address, 500)))
        return {"id": user_id, **send_invite(user_id, user, reset=False)}

    @app.patch("/api/court/members/{member_id}")
    def change_member(member_id: int, body: Member, user=Depends(staff)):
        member = managed_member(user, member_id)
        buddy_id = buddy_row(body.buddy_id)["id"] if user["role"] == "inhaber" and body.buddy_id else member["buddy_id"]
        name = " ".join(body.name.split())[:120] or member["name"]
        with db.tx() as conn:
            conn.execute("UPDATE court_members SET buddy_id=?, company=?, phone=?, address=? WHERE user_id=?",
                         (buddy_id, _clean(body.company, 200), _clean(body.phone, 60), _clean(body.address, 500), member_id))
            conn.execute("UPDATE users SET name=? WHERE id=?", (name, member_id))
        return {"ok": True}

    @app.post("/api/court/members/{member_id}/invite")
    def renew_invite(member_id: int, user=Depends(staff)):
        managed_member(user, member_id)
        # a customer who already set a password gets a link for a new one instead
        active = db.one("SELECT pw_hash IS NOT NULL AS a FROM users WHERE id=?", (member_id,))["a"]
        return send_invite(member_id, user, reset=bool(active))

    class Confirm(BaseModel):
        confirmation: str

    @app.post("/api/court/members/{member_id}/delete")
    def delete_member(member_id: int, body: Confirm, user=Depends(owner)):
        member = managed_member(user, member_id)
        if body.confirmation.strip() != member["name"]:
            error(400, "Bitte zur Bestätigung den Namen genau so eingeben, wie er angezeigt wird.")
        with db.tx() as conn:
            conn.execute("DELETE FROM users WHERE id=? AND role='kunde'", (member_id,))
        return {"ok": True}

    class Court(BaseModel):
        name: str
        location: str = ""
        details: str = ""

    @app.post("/api/court/members/{member_id}/courts")
    def add_court(member_id: int, body: Court, user=Depends(staff)):
        managed_member(user, member_id)
        if not body.name.strip():
            error(400, "Bitte einen Namen für den Court angeben.")
        with db.tx() as conn:
            cur = conn.execute("INSERT INTO courts (member_id, name, location, details, created) VALUES (?,?,?,?,?)",
                               (member_id, _clean(body.name, 160), _clean(body.location, 200), _clean(body.details, 3000), now()))
        return {"id": cur.lastrowid}

    @app.patch("/api/court/courts/{court_id}")
    def change_court(court_id: int, body: Court, user=Depends(staff)):
        court_for(user, court_id, write=True)
        if not body.name.strip():
            error(400, "Bitte einen Namen für den Court angeben.")
        with db.tx() as conn:
            conn.execute("UPDATE courts SET name=?, location=?, details=? WHERE id=?",
                         (_clean(body.name, 160), _clean(body.location, 200), _clean(body.details, 3000), court_id))
        return {"ok": True}

    @app.post("/api/court/courts/{court_id}/delete")
    def delete_court(court_id: int, body: Confirm, user=Depends(owner)):
        court = court_for(user, court_id, write=True)
        if body.confirmation.strip() != court["name"]:
            error(400, "Bitte zur Bestätigung den Namen genau so eingeben, wie er angezeigt wird.")
        with db.tx() as conn:
            conn.execute("DELETE FROM courts WHERE id=?", (court_id,))
        return {"ok": True}

    @app.put("/api/court/courts/{court_id}/photo")
    async def upload_photo(court_id: int, request: Request, user=Depends(staff)):
        court_for(user, court_id, write=True)
        photo = court_photo(await read_body(request, PHOTO_LIMIT))
        with db.tx() as conn:
            conn.execute("UPDATE courts SET photo=?, photo_version=? WHERE id=?", (photo, secrets.token_hex(6), court_id))
        return {"ok": True}

    @app.delete("/api/court/courts/{court_id}/photo")
    def delete_photo(court_id: int, user=Depends(staff)):
        court_for(user, court_id, write=True)
        with db.tx() as conn:
            conn.execute("UPDATE courts SET photo=NULL, photo_version='' WHERE id=?", (court_id,))
        return {"ok": True}

    @app.get("/api/court/courts/{court_id}/photo")
    def get_photo(court_id: int, user=Depends(current)):
        court_for(user, court_id)
        row = db.one("SELECT photo FROM courts WHERE id=?", (court_id,))
        if not row or not row["photo"]:
            error(404, "Kein Foto vorhanden.")
        return Response(row["photo"], media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.post("/api/court/courts/{court_id}/files")
    async def upload_file(court_id: int, request: Request, user=Depends(staff)):
        court_for(user, court_id, write=True)
        raw, mime, name = document(await read_body(request, FILE_LIMIT), unquote(request.headers.get("x-file-name", "")))
        with db.tx() as conn:
            cur = conn.execute("INSERT INTO court_files (court_id, name, mime, size, content, created) VALUES (?,?,?,?,?,?)",
                               (court_id, name, mime, len(raw), raw, now()))
        return {"id": cur.lastrowid}

    def file_row(user, file_id: int, write: bool = False) -> dict:
        row = db.one("SELECT id, court_id, name, mime FROM court_files WHERE id=?", (file_id,))
        if not row:
            error(404, "Datei nicht gefunden.")
        court_for(user, row["court_id"], write)
        return row

    @app.get("/api/court/files/{file_id}")
    def get_file(file_id: int, user=Depends(current)):
        row = file_row(user, file_id)
        content = db.one("SELECT content FROM court_files WHERE id=?", (file_id,))["content"]
        return Response(content, media_type=row["mime"], headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(row['name'], safe='')}",
            "Cache-Control": "private, no-store"})

    @app.delete("/api/court/files/{file_id}")
    def delete_file(file_id: int, user=Depends(staff)):
        file_row(user, file_id, write=True)
        with db.tx() as conn:
            conn.execute("DELETE FROM court_files WHERE id=?", (file_id,))
        return {"ok": True}

    @app.post("/api/court/estimate")
    def calculate(item: dict, user=Depends(current)):
        return estimate(item)

    class NewRequest(BaseModel):
        kind: str
        court_id: int | None = None
        message: str = ""
        selections: list[dict] = []

    @app.post("/api/court/requests")
    def send_request(body: NewRequest, user=Depends(current)):
        if user["role"] != "kunde":
            error(403, "Anfragen senden Court Member.")
        member = db.one("SELECT * FROM court_members WHERE user_id=?", (user["id"],))
        if not member:
            error(400, "Dein Zugang ist noch keinem Court Buddy zugeordnet.")
        if body.kind not in ("service", "bestellung"):
            error(400, "Unbekannte Anfrage.")
        court = None
        if body.court_id:
            court = db.one("SELECT id, name, location FROM courts WHERE id=? AND member_id=?", (body.court_id, user["id"]))
            if not court:
                error(404, "Court nicht gefunden.")
        message = _clean(body.message, 5000)
        items = []
        if body.kind == "bestellung":
            if not court:
                error(400, "Bitte einen Court wählen.")
            if not 1 <= len(body.selections) <= 50:
                error(400, "Bitte 1 bis 50 Positionen wählen.")
            items = [estimate(s) for s in body.selections]
        elif not message:
            error(400, "Bitte beschreibe kurz, wobei wir helfen können.")
        with db.tx() as conn:
            cur = conn.execute("INSERT INTO court_requests (member_id, court_id, kind, message, items, created) VALUES (?,?,?,?,?,?)",
                               (user["id"], court["id"] if court else None, body.kind, message,
                                json.dumps([{k: i[k] for k in ("summary", "basis", "litres_min", "litres_max", "selection")} for i in items],
                                           ensure_ascii=False), now()))
        buddy = db.one("SELECT name, email, language FROM users WHERE id=? AND active=1", (member["buddy_id"],)) if member["buddy_id"] else None
        recipient = buddy or db.one("SELECT name, email, language FROM users WHERE role='inhaber'")
        if recipient:
            lang = recipient["language"] if recipient["language"] in ("de", "en", "da") else "de"
            kind = TEXTS["kind"][body.kind][lang]
            lines = [i["summary"] for i in items] + ([message] if message else [])
            subject = TEXTS["subject"][lang].format(kind=kind, name=user["name"][:80])
            text = TEXTS["body"][lang].format(buddy=recipient["name"], name=user["name"], company=member["company"] or "–",
                                              kind=kind, court=f"{court['name']} ({court['location']})" if court else "–",
                                              text="\n".join(lines), link=settings.origin.rstrip("/") + "/#court/anfragen")
            notify.enqueue(db, recipient["email"], subject, text, account=notify.COURT)
            try:
                state.background(f"mail-court-{cur.lastrowid}", notify.deliver, db, settings)
            except HTTPException:
                pass
        return {"id": cur.lastrowid}

    class Status(BaseModel):
        done: bool

    @app.post("/api/court/requests/{request_id}/status")
    def request_status(request_id: int, body: Status, user=Depends(staff)):
        row = db.one("SELECT member_id FROM court_requests WHERE id=?", (request_id,))
        if not row:
            error(404, "Anfrage nicht gefunden.")
        managed_member(user, row["member_id"])
        with db.tx() as conn:
            conn.execute("UPDATE court_requests SET status=?, done=? WHERE id=?",
                         ("erledigt" if body.done else "offen", now() if body.done else None, request_id))
        return {"ok": True}
