"""Invitations and password links as premium mails, sent by the server.

Team invitations come from the main mailbox, Court Member invitations from the Court Buddy mailbox.
Replies go to the person who sent the invitation (Reply-To). Without a mailbox the link is only
returned, so the UI can fall back to copying it.
"""
from . import auth, notify
from .config import Settings
from .db import Database
from .mailtemplate import premium
from .regions import REGIONS, parse_regions, region_name

TEXTS = {
    "team_subject": {"de": "Deine Einladung zu JSCAN", "en": "Your invitation to JSCAN", "da": "Din invitation til JSCAN"},
    "team_headline": {"de": "Willkommen bei JSCAN, {name}", "en": "Welcome to JSCAN, {name}", "da": "Velkommen til JSCAN, {name}"},
    "team_body": {
        "de": ["{inviter} lädt dich zu JSCAN ein – der Projektsuche von Junckers für Sport, Wohnungsbau und Gewerbe.",
               "Du findest dort neue Projekte in deiner Region, zu jedem Projekt den passenden Ansprechpartner, "
               "fertige Erstkontakt-Mails und dein eigenes CRM. Morgens bekommst du eine E-Mail, sobald es in deiner Region neue Projekte gibt."],
        "en": ["{inviter} invites you to JSCAN – Junckers' project search for sports, residential and commercial buildings.",
               "There you find new projects in your region, the right contact for each project, ready-made first-contact "
               "e-mails and your own CRM. Every morning you receive an e-mail as soon as there are new projects in your region."],
        "da": ["{inviter} inviterer dig til JSCAN – Junckers' projektsøgning for sport, boligbyggeri og erhverv.",
               "Her finder du nye projekter i din region, den rette kontaktperson til hvert projekt, færdige mails til "
               "første kontakt og dit eget CRM. Hver morgen får du en mail, så snart der er nye projekter i din region."]},
    "court_subject": {"de": "Willkommen im Junckers Owners Club", "en": "Welcome to the Junckers Owners Club",
                      "da": "Velkommen i Junckers Owners Club"},
    "court_headline": {"de": "Willkommen bei COURT-MEMBER, {name}", "en": "Welcome to COURT-MEMBER, {name}",
                       "da": "Velkommen til COURT-MEMBER, {name}"},
    "court_body": {
        "de": ["{inviter} lädt dich in den COURT-MEMBER-Bereich von Junckers ein – dein persönlicher Zugang rund um deinen Sportboden.",
               "Dort findest du deine Courts mit Dokumenten und Fotos, bestellst Pflegeprodukte im J-SHOP, stellst Serviceanfragen "
               "und erreichst deinen Court Buddy mit einem Klick."],
        "en": ["{inviter} invites you to the Junckers COURT-MEMBER area – your personal access to everything about your sports floor.",
               "There you find your courts with documents and photos, order care products in the J-SHOP, send service requests "
               "and reach your Court Buddy with one click."],
        "da": ["{inviter} inviterer dig til Junckers' COURT-MEMBER-område – din personlige adgang til alt om dit sportsgulv.",
               "Her finder du dine baner med dokumenter og fotos, bestiller plejeprodukter i J-SHOP, sender serviceanmodninger "
               "og når din Court Buddy med ét klik."]},
    "court_signin": {"de": "Danach meldest du dich auf der Anmeldeseite unten im Bereich COURT-MEMBER an.",
                     "en": "Afterwards you sign in on the sign-in page below in the COURT-MEMBER area.",
                     "da": "Derefter logger du ind på login-siden nedenfor i COURT-MEMBER-området."},
    "reset_subject": {"de": "Neues Passwort für {area}", "en": "New password for {area}", "da": "Ny adgangskode til {area}"},
    "reset_headline": {"de": "Neues Passwort festlegen", "en": "Set a new password", "da": "Vælg en ny adgangskode"},
    "reset_body": {"de": ["Hallo {name},", "{inviter} hat dir einen persönlichen Link für ein neues Passwort für {area} geschickt."],
                   "en": ["Hello {name},", "{inviter} has sent you a personal link to set a new password for {area}."],
                   "da": ["Hej {name},", "{inviter} har sendt dig et personligt link til en ny adgangskode til {area}."]},
    "button": {"de": "Passwort festlegen", "en": "Set password", "da": "Vælg adgangskode"},
    "note_invite": {"de": "Der Link ist persönlich und 72 Stunden gültig. Gib ihn bitte nicht weiter.",
                    "en": "The link is personal and valid for 72 hours. Please do not pass it on.",
                    "da": "Linket er personligt og gyldigt i 72 timer. Del det venligst ikke."},
    "note_reset": {"de": "Der Link ist persönlich und 24 Stunden gültig. Wenn du kein neues Passwort brauchst, ignoriere diese Mail.",
                   "en": "The link is personal and valid for 24 hours. If you don't need a new password, ignore this e-mail.",
                   "da": "Linket er personligt og gyldigt i 24 timer. Har du ikke brug for en ny adgangskode, kan du se bort fra denne mail."},
    "login": {"de": "Anmeldung mit", "en": "Sign in with", "da": "Log ind med"},
    "region": {"de": "Region", "en": "Region", "da": "Region"},
    "buddy": {"de": "Dein Court Buddy", "en": "Your Court Buddy", "da": "Din Court Buddy"},
    "invited_by": {"de": "Eingeladen von", "en": "Invited by", "da": "Inviteret af"},
    "footer": {"de": "Fragen? Antworte einfach auf diese E-Mail.", "en": "Questions? Simply reply to this e-mail.",
               "da": "Spørgsmål? Svar blot på denne mail."},
}


def _t(key: str, lang: str, **values):
    value = TEXTS[key].get(lang, TEXTS[key]["de"])
    return [v.format(**values) for v in value] if isinstance(value, list) else value.format(**values)


def _lang(user: dict) -> str:
    return user["language"] if user["language"] in ("de", "en", "da") else "de"


def send_team(db: Database, settings: Settings, user_id: int, inviter: dict, reset: bool = False) -> dict:
    """Invite a colleague (or send them a password link); returns the link and whether it was mailed."""
    user = db.one("SELECT id, name, email, role, regions, language FROM users WHERE id=?", (user_id,))
    seconds = 24 * 3600 if reset else auth.INVITE_SECONDS
    token = auth.create_invite(db, user_id, seconds)
    link = f"{settings.origin.rstrip('/')}/#{'passwort' if reset else 'einladung'}={token}"
    lang = _lang(user)
    first = user["name"].split()[0] if user["name"] else ""
    if reset:
        subject = _t("reset_subject", lang, area="JSCAN")
        paragraphs = _t("reset_body", lang, name=first, inviter=inviter["name"], area="JSCAN")
        headline, note, facts = _t("reset_headline", lang), _t("note_reset", lang), [(_t("login", lang), user["email"])]
    else:
        subject = _t("team_subject", lang)
        paragraphs = _t("team_body", lang, inviter=inviter["name"])
        headline, note = _t("team_headline", lang, name=first), _t("note_invite", lang)
        regions = ", ".join(region_name(r, lang) for r in parse_regions(user["regions"]) if r in REGIONS)
        facts = [(_t("login", lang), user["email"]), (_t("region", lang), regions), (_t("invited_by", lang), inviter["name"])]
    return _queue(db, settings, user, subject, "JUNCKERS · JSCAN", headline, paragraphs, link, facts, note, lang, inviter, "")


def send_court(db: Database, settings: Settings, member_id: int, inviter: dict, reset: bool = False) -> dict:
    """Invite a Court Member (or send a password link) from the Court Buddy mailbox."""
    user = db.one("SELECT u.id, u.name, u.email, u.language, b.name AS buddy_name, b.email AS buddy_email, b.phone AS buddy_phone "
                  "FROM users u JOIN court_members m ON m.user_id=u.id LEFT JOIN users b ON b.id=m.buddy_id WHERE u.id=?", (member_id,))
    seconds = 24 * 3600 if reset else auth.INVITE_SECONDS
    token = auth.create_invite(db, member_id, seconds)
    link = f"{settings.origin.rstrip('/')}/#{'passwort' if reset else 'einladung'}={token}"
    lang = _lang(user)
    first = user["name"].split()[0] if user["name"] else ""
    buddy = " · ".join(x for x in (user["buddy_name"] or inviter["name"], user["buddy_email"] or "", user["buddy_phone"] or "") if x)
    if reset:
        subject = _t("reset_subject", lang, area="COURT-MEMBER")
        paragraphs = _t("reset_body", lang, name=first, inviter=inviter["name"], area="COURT-MEMBER")
        headline, note = _t("reset_headline", lang), _t("note_reset", lang)
    else:
        subject = _t("court_subject", lang)
        paragraphs = _t("court_body", lang, inviter=inviter["name"]) + [_t("court_signin", lang)]
        headline, note = _t("court_headline", lang, name=first), _t("note_invite", lang)
    facts = [(_t("login", lang), user["email"]), (_t("buddy", lang), buddy)]
    return _queue(db, settings, user, subject, "JUNCKERS · OWNERS CLUB", headline, paragraphs, link, facts, note, lang, inviter,
                  notify.COURT)


def _queue(db, settings, user, subject, eyebrow, headline, paragraphs, link, facts, note, lang, inviter, account) -> dict:
    button = _t("button", lang)
    footer = _t("footer", lang)
    text = "\n\n".join([headline, *paragraphs, f"{button}: {link}",
                        "\n".join(f"{k}: {v}" for k, v in facts if v), note, footer])
    html = premium(eyebrow, headline, paragraphs, button, link, facts, note, footer)
    sent = notify.configured(settings, account)
    if sent:
        notify.enqueue(db, user["email"], subject, text, account=account, html=html, reply_to=inviter.get("email", ""))
    return {"link": link, "sent": sent, "to": user["email"], "name": user["name"], "email": user["email"], "language": lang}


def styled(subject: str, text: str, link: str, lang: str, court: bool = False) -> str:
    """Premium HTML for an existing plain system mail (approval, forgotten password): same words, same link."""
    paragraphs = [p.strip().rstrip(":").strip() for p in text.replace(link, "").split("\n\n") if p.strip().rstrip(":").strip()]
    headline = paragraphs.pop(0).rstrip(",") if paragraphs and len(paragraphs[0]) < 60 else subject.split(": ", 1)[-1]
    button = TEXTS["button"] if "#passwort=" in link else {"de": "Zu JSCAN", "en": "Open JSCAN", "da": "Åbn JSCAN"}
    return premium("JUNCKERS · OWNERS CLUB" if court else "JUNCKERS · JSCAN", headline, paragraphs or [subject],
                   button.get(lang, button["de"]), link)
