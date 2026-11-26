"""Monday mail: new projects of the past week, per person, plus their own follow-ups.

Goes to the owner and every approved, active colleague who has not switched it off under "Mein
Konto". Each person gets only their regions and the segments they chose (Sport, Wohnungsbau,
Gewerblich), grouped by segment with the recommended contact, plus a short block on their own CRM
(follow-ups due this week, open drafts). Sent as HTML with a plain-text part from the main mailbox;
titles are translated into the reader's language when Claude is available. The owner can send a
preview to himself without moving the weekly window.
"""
from datetime import date, datetime, timedelta
from html import escape
import json
import logging

from . import notify, translate
from .ai import AI, AIError
from .config import Settings
from .db import Database, now
from .regions import COUNTRIES, countries_for, country_name, parse_regions

log = logging.getLogger(__name__)
LIMIT = 40
SEGMENT_ORDER = ("sport", "wohnungsbau", "gewerblich", "")

TEXTS = {
    "subject": {"de": "JSCAN: {n} neue Projekte in deiner Region", "en": "JSCAN: {n} new projects in your region",
                "da": "JSCAN: {n} nye projekter i din region"},
    "subject_crm": {"de": "JSCAN: deine Woche – {n} Termine zum Nachfassen", "en": "JSCAN: your week – {n} follow-ups",
                    "da": "JSCAN: din uge – {n} opfølgninger"},
    "preview": {"de": "[Vorschau] ", "en": "[Preview] ", "da": "[Forhåndsvisning] "},
    "hello": {"de": "Hallo {name},", "en": "Hello {name},", "da": "Hej {name},"},
    "intro": {"de": "diese Projekte hat JSCAN seit {since} neu gefunden – je Bereich die relevantesten zuerst.",
              "en": "JSCAN has found these new projects since {since} – most relevant first in each segment.",
              "da": "JSCAN har fundet disse nye projekter siden {since} – de mest relevante først i hvert område."},
    "none": {"de": "Seit {since} sind in deinen Regionen und Bereichen keine neuen Projekte dazugekommen.",
             "en": "No new projects in your regions and segments since {since}.",
             "da": "Ingen nye projekter i dine regioner og områder siden {since}."},
    "crm": {"de": "Dein CRM diese Woche", "en": "Your CRM this week", "da": "Dit CRM denne uge"},
    "followup": {"de": "nachfassen ab {date}", "en": "follow up from {date}", "da": "følg op fra {date}"},
    "drafts": {"de": "{n} Mail-Entwurf offen", "en": "{n} e-mail draft open", "da": "{n} mailkladde åben"},
    "new_projects": {"de": "Neue Projekte", "en": "New projects", "da": "Nye projekter"},
    "contact": {"de": "Ansprechpartner", "en": "Contact", "da": "Kontaktperson"},
    "no_contact": {"de": "Ansprechpartner wird beim Öffnen gesucht", "en": "Contact is searched when you open the project",
                   "da": "Kontaktperson søges, når projektet åbnes"},
    "open": {"de": "Projekt öffnen", "en": "Open project", "da": "Åbn projekt"},
    "more": {"de": "… und {n} weitere im Radar.", "en": "… and {n} more in the radar.", "da": "… og {n} flere i radaren."},
    "outro": {"de": "Alle Projekte: {link}\n\nDiese Mail kommt jeden Morgen, wenn es neue Projekte gibt – montags mit deinen Nachfass-Terminen. Bereiche wählen oder abbestellen unter JSCAN → Mein Konto.",
              "en": "All projects: {link}\n\nThis mail comes every morning when there are new projects – on Mondays with your follow-ups. Choose segments or unsubscribe under JSCAN → My account.",
              "da": "Alle projekter: {link}\n\nDenne mail kommer hver morgen, når der er nye projekter – om mandagen med dine opfølgninger. Vælg områder eller afmeld under JSCAN → Min konto."},
    "relevance": {"de": "Relevanz", "en": "Relevance", "da": "Relevans"},
    "sport": {"de": "Sport", "en": "Sports", "da": "Sport"},
    "wohnungsbau": {"de": "Wohnungsbau", "en": "Residential", "da": "Boligbyggeri"},
    "gewerblich": {"de": "Gewerblich", "en": "Commercial", "da": "Erhverv"},
    "": {"de": "Ohne Bereich", "en": "No segment", "da": "Uden område"},
}
DATE_FORMAT = {"de": "%d.%m.%Y", "en": "%d/%m/%Y", "da": "%d.%m.%Y"}
SEGMENT_COLOR = {"sport": "#1d4f8a", "wohnungsbau": "#7a4a14", "gewerblich": "#5a3a86", "": "#555555"}


def _t(key: str, lang: str, **values) -> str:
    return TEXTS[key].get(lang, TEXTS[key]["de"]).format(**values)


def recipients(db: Database, only: int | None = None) -> list[dict]:
    if only is not None:
        return db.all("SELECT id, name, email, role, regions, language, mail_segments FROM users WHERE id=?", (only,))
    return db.all("SELECT id, name, email, role, regions, language, mail_segments FROM users WHERE active=1 AND approved=1 "
                  "AND weekly_mail=1 AND pw_hash IS NOT NULL AND role IN ('inhaber','kollege')")


def _window(db: Database, since: int | None) -> tuple[int, int]:
    last = db.one("SELECT value FROM settings WHERE key='digest:last'")
    since = since if since is not None else (int(json.loads(last["value"])) if last else now() - 7 * 86400)
    newest = db.one("SELECT COALESCE(MAX(first_seen), 0) AS t FROM projects")["t"]
    return since, newest


def _projects(db: Database, since: int, newest: int, min_relevance: int) -> list[dict]:
    # (since, newest]: every project goes out exactly once, even when two runs fall into the same second
    return db.all(
        "SELECT p.id, p.title, p.segment, p.country, p.city, p.relevance, p.stage, "
        "c.name AS contact_name, c.role AS contact_role, c.organisation AS contact_org "
        "FROM projects p LEFT JOIN contacts c ON c.id=(SELECT id FROM contacts WHERE project_id=p.id ORDER BY is_primary DESC, id LIMIT 1) "
        "WHERE p.first_seen>? AND p.first_seen<=? AND p.relevance>=? AND p.status NOT IN ('verworfen','verloren') "
        "ORDER BY p.relevance DESC, p.first_seen DESC", (since, newest, min_relevance))


def _crm(db: Database, user_id: int) -> list[dict]:
    soon = (date.today() + timedelta(days=7)).isoformat()
    return db.all(
        "SELECT p.id, p.title, p.followup_at, (SELECT COUNT(*) FROM drafts d WHERE d.project_id=p.id AND d.status='entwurf' "
        "AND (d.user_id=? OR d.user_id IS NULL)) AS drafts FROM projects p WHERE p.assigned_to=? "
        "AND ((p.followup_at IS NOT NULL AND p.followup_at<=?) OR EXISTS (SELECT 1 FROM drafts d WHERE d.project_id=p.id "
        "AND d.status='entwurf' AND (d.user_id=? OR d.user_id IS NULL))) ORDER BY COALESCE(p.followup_at, '9999')",
        (user_id, user_id, soon, user_id))


def segments_of(person: dict) -> set[str]:
    chosen = {s for s in (person.get("mail_segments") or "").split(",") if s}
    return chosen or {"sport", "wohnungsbau", "gewerblich"}


def compose(person: dict, rows: list[dict], crm: list[dict], since: int, origin: str, cache: dict) -> tuple[str, str, str]:
    """Subject, plain text and HTML for one person."""
    lang = person["language"] if person["language"] in TEXTS["subject"] else "de"
    since_text = datetime.fromtimestamp(since).strftime(DATE_FORMAT[lang])
    fmt = lambda iso: datetime.fromisoformat(iso).strftime(DATE_FORMAT[lang])  # noqa: E731
    title = lambda p: cache.get(p["title"], p["title"])  # noqa: E731
    place = lambda p: ", ".join(x for x in (p["city"], country_name(p["country"], lang)) if x)  # noqa: E731
    contact = lambda p: " · ".join(x for x in (p["contact_name"], cache.get(p["contact_role"], p["contact_role"]), p["contact_org"]) if x)  # noqa: E731
    shown = rows[:LIMIT]
    groups = [(seg, [p for p in shown if (p["segment"] or "") == seg]) for seg in SEGMENT_ORDER]
    groups = [(seg, items) for seg, items in groups if items]
    crm_lines = []
    for p in crm:
        bits = [_t("followup", lang, date=fmt(p["followup_at"]))] if p["followup_at"] else []
        bits += [_t("drafts", lang, n=p["drafts"])] if p["drafts"] else []
        crm_lines.append((p, ", ".join(bits)))

    subject = _t("subject", lang, n=len(rows)) if rows else _t("subject_crm", lang, n=len(crm))
    intro = _t("intro", lang, since=since_text) if rows else _t("none", lang, since=since_text)
    outro = _t("outro", lang, link=f"{origin}/#radar")

    text = [_t("hello", lang, name=person["name"]), ""]
    if crm_lines:
        text += [_t("crm", lang) + ":"] + [f"• {title(p)} – {bits}\n  {origin}/#projekt/{p['id']}" for p, bits in crm_lines] + [""]
    text += [intro, ""]
    for seg, items in groups:
        text += [f"{_t(seg, lang).upper()} ({len(items)})"]
        for p in items:
            who = contact(p)
            text += [f"• {title(p)}", f"  {place(p)} · {_t('relevance', lang)} {p['relevance']}",
                     f"  {_t('contact', lang)}: {who}" if who else f"  {_t('no_contact', lang)}", f"  {origin}/#projekt/{p['id']}"]
        text.append("")
    if len(rows) > LIMIT:
        text.append(_t("more", lang, n=len(rows) - LIMIT))
    text += ["", outro]

    html = render_html(lang, person["name"], intro, outro, origin, groups, crm_lines, len(rows), title, place, contact)
    return subject, "\n".join(text), html


# --- premium HTML: table layout with inline styles, so Outlook, Gmail and Apple Mail show the same tiles ---
INK, MUTED, LINE, PAPER, ACCENT = "#1f2a24", "#6b7268", "#e6e3d9", "#f6f4ee", "#9d2a1e"
SEG_SOFT = {"sport": "#e3ecf7", "wohnungsbau": "#f3e9dc", "gewerblich": "#ece6f4", "": "#eeeeee"}
FONT = "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;"


def _kpi(value, label: str, color: str) -> str:
    return (f'<td class="kpi" width="25%" style="padding:6px" valign="top"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="background:#ffffff;border-radius:12px;border:1px solid {LINE}"><tr><td style="padding:14px 14px 12px;{FONT}">'
            f'<div style="font-size:26px;font-weight:800;color:{color};line-height:1">{value}</div>'
            f'<div style="font-size:12px;color:{MUTED};margin-top:6px;text-transform:uppercase;letter-spacing:.06em">{escape(label)}</div>'
            '</td></tr></table></td>')


def _tile(p: dict, seg: str, lang: str, origin: str, title, place, contact) -> str:
    who = contact(p)
    color = SEGMENT_COLOR[seg]
    hot = p["relevance"] >= 70
    badge_bg, badge_fg = ("#fbe9e6", ACCENT) if hot else (PAPER, MUTED)
    link = f"{origin}/#projekt/{p['id']}"
    contact_html = (
        f'<div style="font-size:11px;color:{MUTED};text-transform:uppercase;letter-spacing:.06em">{escape(_t("contact", lang))}</div>'
        f'<div style="font-size:14px;color:{INK};font-weight:600;margin-top:2px">{escape(who)}</div>' if who else
        f'<div style="font-size:13px;color:{MUTED};font-style:italic">{escape(_t("no_contact", lang))}</div>')
    return (
        f'<td class="tile" width="50%" style="padding:8px" valign="top"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="background:#ffffff;border-radius:14px;border:1px solid {LINE};border-top:4px solid {color}">'
        f'<tr><td style="padding:16px 18px 18px;{FONT}">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
        f'<td style="{FONT}"><span style="display:inline-block;background:{SEG_SOFT[seg]};color:{color};font-size:11px;font-weight:700;'
        f'padding:3px 9px;border-radius:999px;text-transform:uppercase;letter-spacing:.05em">{escape(_t(seg, lang))}</span></td>'
        f'<td align="right" style="{FONT}"><span style="display:inline-block;background:{badge_bg};color:{badge_fg};font-size:11px;font-weight:700;'
        f'padding:3px 9px;border-radius:999px">{escape(_t("relevance", lang))} {p["relevance"]}</span></td></tr></table>'
        f'<a href="{link}" style="display:block;margin-top:12px;font-size:16px;line-height:1.3;font-weight:700;color:{INK};text-decoration:none">'
        f'{escape(title(p))}</a>'
        f'<div style="font-size:13px;color:{MUTED};margin-top:4px">{escape(place(p))}</div>'
        f'<div style="border-top:1px solid {LINE};margin:14px 0 12px"></div>{contact_html}'
        f'<div style="margin-top:14px"><a href="{link}" style="display:inline-block;background:{INK};color:#ffffff;font-size:13px;font-weight:700;'
        f'text-decoration:none;padding:9px 16px;border-radius:8px">{escape(_t("open", lang))} →</a></div>'
        '</td></tr></table></td>')


def render_html(lang, name, intro, outro, origin, groups, crm_lines, total, title, place, contact) -> str:
    counts = {seg: len(items) for seg, items in groups}
    kpis = [_kpi(total, _t("new_projects", lang), ACCENT)]
    kpis += [_kpi(counts.get(seg, 0), _t(seg, lang), SEGMENT_COLOR[seg]) for seg in ("sport", "wohnungsbau", "gewerblich")]
    blocks = []
    if crm_lines:
        items = "".join(
            f'<tr><td style="padding:10px 0;border-top:1px solid {LINE};{FONT}"><a href="{origin}/#projekt/{p["id"]}" '
            f'style="color:{INK};font-weight:600;text-decoration:none;font-size:14px">{escape(title(p))}</a>'
            f'<div style="font-size:12px;color:{ACCENT};margin-top:2px;font-weight:600">{escape(bits)}</div></td></tr>' for p, bits in crm_lines)
        blocks.append(
            f'<tr><td style="padding:8px 8px 4px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="background:#fffaf3;border:1px solid #f0dcc4;border-radius:14px"><tr><td style="padding:16px 18px;{FONT}">'
            f'<div style="font-size:13px;font-weight:800;color:#8a5a12;text-transform:uppercase;letter-spacing:.06em">{escape(_t("crm", lang))}</div>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:6px">{items}</table>'
            '</td></tr></table></td></tr>')
    for seg, items in groups:
        blocks.append(
            f'<tr><td style="padding:22px 8px 4px;{FONT}"><span style="font-size:18px;font-weight:800;color:{SEGMENT_COLOR[seg]}">'
            f'{escape(_t(seg, lang))}</span> <span style="font-size:14px;color:{MUTED}">({len(items)})</span></td></tr>')
        for k in range(0, len(items), 2):
            pair = items[k:k + 2]
            cells = "".join(_tile(p, seg, lang, origin, title, place, contact) for p in pair)
            if len(pair) == 1:
                cells += '<td class="tile" width="50%" style="padding:8px"></td>'
            blocks.append(f'<tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{cells}</tr></table></td></tr>')
    if total > LIMIT:
        blocks.append(f'<tr><td style="padding:12px 8px;{FONT};font-size:14px;color:{MUTED}">{escape(_t("more", lang, n=total - LIMIT))}</td></tr>')
    outro_html = escape(outro).replace("\n\n", "<br><br>").replace(f"{origin}/#radar", f'<a href="{origin}/#radar" style="color:{ACCENT}">{origin}/#radar</a>')
    return (
        '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<style>@media (max-width:620px){.tile,.kpi{display:block!important;width:100%!important;box-sizing:border-box}}</style></head>'
        f'<body style="margin:0;padding:0;background:{PAPER}">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAPER}"><tr><td align="center" style="padding:24px 12px">'
        '<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="max-width:640px;width:100%">'
        # header
        '<tr><td style="padding:0 8px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="background:#202c26;background-image:linear-gradient(130deg,#202c26,#354435);border-radius:16px">'
        f'<tr><td style="padding:26px 26px 24px;{FONT}">'
        '<div style="font-size:12px;letter-spacing:.18em;color:#cfd8c9;font-weight:700">JUNCKERS · JSCAN</div>'
        f'<div style="font-size:24px;font-weight:800;color:#ffffff;margin-top:10px">{escape(_t("hello", lang, name=name))}</div>'
        f'<div style="font-size:15px;color:#e8ece4;margin-top:8px;line-height:1.45">{escape(intro)}</div>'
        '</td></tr></table></td></tr>'
        # KPIs
        f'<tr><td style="padding:10px 2px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{"".join(kpis)}</tr></table></td></tr>'
        + "".join(blocks) +
        f'<tr><td style="padding:26px 8px 8px;{FONT};font-size:12px;color:{MUTED};line-height:1.6">{outro_html}</td></tr>'
        '</table></td></tr></table></body></html>')


def send(db: Database, ai: AI | None, settings: Settings, since: int | None = None, preview_for: int | None = None,
         crm_alone: bool = True) -> int:
    """Queue the Monday mails; returns how many were queued. A preview goes to one person and changes nothing."""
    since, newest = _window(db, since)
    projects = _projects(db, since, newest, settings.digest_min_relevance)
    queued = 0
    origin = settings.origin.rstrip("/")
    for person in recipients(db, preview_for):
        mine = set(COUNTRIES) if person["role"] == "inhaber" else set(countries_for(parse_regions(person["regions"])))
        wanted = segments_of(person)
        rows = [p for p in projects if p["country"] in mine and (p["segment"] or "sport") in wanted]
        crm = _crm(db, person["id"])
        if not rows and (not crm or not crm_alone) and preview_for is None:
            continue  # nothing new (follow-ups alone only on Mondays): no mail
        lang = person["language"] if person["language"] in TEXTS["subject"] else "de"
        texts = [p["title"] for p in rows[:LIMIT]] + [p["title"] for p in crm] + [p["contact_role"] for p in rows[:LIMIT] if p["contact_role"]]
        if ai and ai.configured() and settings.translate and lang != "de":
            try:
                translate.translate(ai, db, settings.translate_model, texts, lang)
            except AIError as e:
                log.warning("digest translation failed: %s", e)
        cache = translate.lookup(db, texts, lang)
        subject, text, html = compose(person, rows, crm, since, origin, cache)
        if preview_for is not None:
            subject = _t("preview", lang) + subject
        notify.enqueue(db, person["email"], subject, text, html=html)
        queued += 1
    if preview_for is None:
        with db.tx() as conn:
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('digest:last', ?)", (json.dumps(max(newest, since)),))
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('digest:sent', ?)", (json.dumps(now()),))
    return queued


def last_sent(db: Database) -> int:
    row = db.one("SELECT value FROM settings WHERE key='digest:sent'")
    return int(json.loads(row["value"])) if row else 0
