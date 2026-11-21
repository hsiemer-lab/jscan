"""System mails from the server's own mailboxes (approvals, password links, notices, Monday mail).

Two mailboxes: the main one, and the Court Buddy mailbox for everything in the COURT-MEMBER area
(falls back to the main one when it is not set up). Mails to contacts never go through here;
those open in Outlook in the browser.
Messages are queued in the outbox and retried, so a mail server hiccup loses nothing.
"""
from email.message import EmailMessage
from email.utils import make_msgid
import logging
import smtplib
import ssl

from .config import Settings
from .db import Database, now

log = logging.getLogger(__name__)
RETRY = (60, 300, 1800, 3600, 6 * 3600)


TEXTS = {
    "request_subject": {"de": "JSCAN: Freigabe für {name}", "en": "JSCAN: approval for {name}",
                        "da": "JSCAN: godkendelse af {name}"},
    "request_body": {
        "de": "Neue Registrierung in JSCAN:\n\nName: {name}\nE-Mail: {email}\nRegion: {region}\n\n"
              "Bitte prüfen und freigeben oder ablehnen:\n{link}\n\nOhne deine Freigabe kann sich die Person nicht anmelden.",
        "en": "New registration in JSCAN:\n\nName: {name}\nE-mail: {email}\nRegion: {region}\n\n"
              "Please review and approve or reject:\n{link}\n\nWithout your approval this person cannot sign in.",
        "da": "Ny registrering i JSCAN:\n\nNavn: {name}\nE-mail: {email}\nRegion: {region}\n\n"
              "Kontrollér og godkend eller afvis:\n{link}\n\nUden din godkendelse kan personen ikke logge ind."},
    "approved_subject": {"de": "Dein JSCAN-Zugang ist freigegeben", "en": "Your JSCAN access has been approved",
                         "da": "Din adgang til JSCAN er godkendt"},
    "approved_body": {
        "de": "Hallo {name},\n\ndein Zugang zu JSCAN ist freigegeben. Du kannst dich jetzt anmelden:\n{link}\n",
        "en": "Hello {name},\n\nyour access to JSCAN has been approved. You can sign in now:\n{link}\n",
        "da": "Hej {name},\n\ndin adgang til JSCAN er godkendt. Du kan logge ind nu:\n{link}\n"},
    "reset_subject": {"de": "JSCAN: neues Passwort festlegen", "en": "JSCAN: set a new password",
                      "da": "JSCAN: vælg en ny adgangskode"},
    "reset_body": {
        "de": "Hallo {name},\n\nfür dein JSCAN-Konto wurde ein neues Passwort angefordert. Über diesen Link legst du es fest "
              "(gültig für eine Stunde):\n{link}\n\nWenn du das nicht warst, ignoriere diese E-Mail. Dein bisheriges Passwort bleibt dann gültig.\n",
        "en": "Hello {name},\n\na new password was requested for your JSCAN account. Use this link to set it "
              "(valid for one hour):\n{link}\n\nIf this wasn't you, ignore this e-mail. Your current password stays valid.\n",
        "da": "Hej {name},\n\nder er anmodet om en ny adgangskode til din JSCAN-konto. Brug dette link til at vælge den "
              "(gyldigt i en time):\n{link}\n\nHvis det ikke var dig, kan du se bort fra denne e-mail. Din nuværende adgangskode gælder fortsat.\n"},
}


def _text(key: str, language: str, **values) -> str:
    return TEXTS[key].get(language, TEXTS[key]["de"]).format(**values)


def approval_request(language: str, name: str, email: str, region: str, link: str) -> tuple[str, str]:
    return (_text("request_subject", language, name=name[:80]),
            _text("request_body", language, name=name, email=email, region=region, link=link))


def approved(language: str, name: str, link: str) -> tuple[str, str]:
    return _text("approved_subject", language), _text("approved_body", language, name=name, link=link)


def reset(language: str, name: str, link: str) -> tuple[str, str]:
    return _text("reset_subject", language), _text("reset_body", language, name=name, link=link)


COURT = "court"


def _profile(settings: Settings, account: str = "") -> dict | None:
    """SMTP settings for one mailbox, or None when it is not set up."""
    if account == COURT:
        court = {"host": settings.court_smtp_host, "port": settings.court_smtp_port, "user": settings.court_smtp_user,
                 "password": settings.court_smtp_password, "from": settings.court_smtp_from}
        if all(court.values()):
            return court
    main = {"host": settings.smtp_host, "port": settings.smtp_port, "user": settings.smtp_user,
            "password": settings.smtp_password, "from": settings.smtp_from}
    return main if all(main.values()) else None


def configured(settings: Settings, account: str = "") -> bool:
    return _profile(settings, account) is not None


def court_mailbox(settings: Settings) -> str:
    """Sender address of the Court Buddy mailbox (empty when it is not set up; then the main one is used)."""
    court = (settings.court_smtp_host, settings.court_smtp_user, settings.court_smtp_password, settings.court_smtp_from)
    return settings.court_smtp_from if all(court) else ""


def enqueue(db: Database, recipient: str, subject: str, body: str, account: str = "", html: str = "", reply_to: str = ""):
    if not recipient or any(c in recipient + subject + reply_to for c in "\r\n"):
        return
    with db.tx() as conn:
        conn.execute("INSERT INTO outbox (recipient, subject, body, created, account, html, reply_to) VALUES (?,?,?,?,?,?,?)",
                     (recipient, subject, body, now(), account, html, reply_to))


def owner_address(db: Database, settings: Settings) -> str:
    if settings.notify_to:
        return settings.notify_to
    row = db.one("SELECT email FROM users WHERE role='inhaber'")
    return row["email"] if row else ""


def _send(profile: dict, recipient: str, subject: str, body: str, html: str = "", reply_to: str = ""):
    message = EmailMessage()
    message["From"] = profile["from"]
    message["To"] = recipient
    message["Subject"] = subject
    if reply_to:
        message["Reply-To"] = reply_to
    # domain from the sender address: no hostname lookup, which can hang on servers with slow DNS
    message["Message-ID"] = make_msgid(domain=profile["from"].rsplit("@", 1)[-1] or "localhost")
    message.set_content(body)
    if html:  # plain text stays as the fallback part
        message.add_alternative(html, subtype="html")
    context = ssl.create_default_context()
    if profile["port"] == 465:
        with smtplib.SMTP_SSL(profile["host"], 465, context=context, timeout=30) as smtp:
            smtp.login(profile["user"], profile["password"])
            smtp.send_message(message)
    else:
        with smtplib.SMTP(profile["host"], profile["port"], timeout=30) as smtp:
            smtp.starttls(context=context)
            smtp.login(profile["user"], profile["password"])
            smtp.send_message(message)


def deliver(db: Database, settings: Settings, sender=None) -> int:
    """Send due outbox mails; returns how many were sent."""
    sent = 0
    for mail in db.all("SELECT * FROM outbox WHERE next_attempt<=? ORDER BY id LIMIT 20", (now(),)):
        profile = _profile(settings, mail["account"])
        if profile is None and sender is None:
            continue  # mailbox not set up yet: the mail waits in the outbox
        try:
            if (mail["html"] or mail["reply_to"]) and sender is None:
                _send(profile, mail["recipient"], mail["subject"], mail["body"], mail["html"], mail["reply_to"])
            else:
                (sender or _send)(profile, mail["recipient"], mail["subject"], mail["body"])
        except (smtplib.SMTPException, OSError) as e:
            attempts = mail["attempts"] + 1
            with db.tx() as conn:
                if attempts > len(RETRY):
                    log.error("giving up on system mail %s: %s", mail["id"], e)
                    conn.execute("DELETE FROM outbox WHERE id=?", (mail["id"],))
                else:
                    conn.execute("UPDATE outbox SET attempts=?, next_attempt=?, last_error=? WHERE id=?",
                                 (attempts, now() + RETRY[attempts - 1], type(e).__name__, mail["id"]))
            continue
        with db.tx() as conn:
            conn.execute("DELETE FROM outbox WHERE id=?", (mail["id"],))
        sent += 1
    return sent
