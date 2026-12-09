"""Reading contact pages ourselves: free, and the proof that an address really stands there.

Claude finds out *who* is involved in a project. Reading the office's imprint, contact and team pages
and checking that an e-mail address or phone number really appears on its source page needs no AI:
plain HTTP plus a few patterns. That saves tokens and keeps invented addresses out of personal mails.
"""
from dataclasses import dataclass
from html.parser import HTMLParser
import ipaddress
import json
import logging
import re
import socket
from urllib.parse import urljoin, urlsplit, unquote

import httpx

log = logging.getLogger(__name__)

MAX_BYTES = 1_500_000
MAX_PAGES = 5
OFFICE_CACHE_DAYS = 120
USER_AGENT = "Mozilla/5.0 (compatible; JSCAN-Kontaktpruefung/1.0)"
# link text or path of pages that name people and addresses (de, en, es, pt, da)
CONTACT_LINK = re.compile(
    r"impressum|imprint|kontakt|contact|team|b(ü|ue)ro|office|about|(ü|ue)ber.?uns|wir|people|personen|mitarbeit|"
    r"partner|inhaber|aviso.?legal|contacto|equipo|nosotros|quem.?somos|equipe|contato|om.?os|medarbejdere",
    re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?:\+|00)?\(?\d[\d\s/().-]{6,}\d")
GENERIC_LOCAL = {"info", "kontakt", "contact", "office", "buero", "post", "mail", "hallo", "hello", "service",
                 "zentrale", "poststelle", "verwaltung", "empfang", "anfrage", "contacto", "contato", "admin", "team"}


@dataclass
class Page:
    url: str
    text: str


class _Reader(HTMLParser):
    """Visible text plus links; mailto:/tel: targets are written into the text so they count as 'on the page'."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.links, self._skip, self._href, self._anchor = [], [], 0, None, []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self._skip += 1
        elif tag == "a":
            href = dict(attrs).get("href") or ""
            low = href.lower()
            if low.startswith("mailto:"):
                self.parts.append(" " + unquote(href[7:].split("?")[0]) + " ")
            elif low.startswith("tel:"):
                self.parts.append(" " + unquote(href[4:]) + " ")
            self._href, self._anchor = href, []
        elif tag in ("br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "section", "footer"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg") and self._skip:
            self._skip -= 1
        elif tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join(self._anchor).strip()))
            self._href = None

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)
            if self._href is not None:
                self._anchor.append(data.strip())


def _public(host: str) -> bool:
    """Only public internet hosts: URLs come from web pages and Claude, never fetch into the server's own network."""
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global or ip.is_multicast:
            return False
    return bool(infos)


def _http_get(url: str) -> tuple[str, str] | None:
    """(final URL, HTML) or None. Follows up to 4 redirects, each checked to be a public host."""
    try:
        with httpx.Client(timeout=12, follow_redirects=False, headers={"User-Agent": USER_AGENT}) as client:
            for _ in range(5):
                parts = urlsplit(url)
                if parts.scheme not in ("http", "https") or not parts.hostname or not _public(parts.hostname):
                    return None
                with client.stream("GET", url) as r:
                    if r.is_redirect and r.headers.get("location"):
                        url = urljoin(url, r.headers["location"])
                        continue
                    if r.status_code != 200 or "html" not in r.headers.get("content-type", "html"):
                        return None
                    body = b""
                    for chunk in r.iter_bytes():
                        body += chunk
                        if len(body) > MAX_BYTES:
                            break
                    return str(r.url), body.decode(r.encoding or "utf-8", errors="replace")
    except (httpx.HTTPError, ValueError) as e:
        log.info("Seite nicht lesbar: %s (%s)", url, e)
    return None


fetch = _http_get  # tests replace this


def read(url: str) -> tuple[Page, list[tuple[str, str]]] | None:
    got = fetch(url)
    if not got:
        return None
    final, html = got
    reader = _Reader()
    try:
        reader.feed(html)
    except Exception:  # broken HTML: whatever was read so far
        pass
    text = re.sub(r"[ \t\r\f\v]+", " ", "".join(reader.parts))
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return Page(final, text), reader.links


def deobfuscate(text: str) -> str:
    """'name [at] buero [dot] de', 'name(at)buero.de', 'name @ buero . de' → name@buero.de"""
    t = re.sub(r"\s*[\[\(\{]\s*(?:at|ät|@)\s*[\]\)\}]\s*", "@", text, flags=re.I)
    t = re.sub(r"\s*[\[\(\{]\s*(?:dot|punkt|\.)\s*[\]\)\}]\s*", ".", t, flags=re.I)
    return re.sub(r"(\w)\s*@\s*(\w)", r"\1@\2", t)


def emails_in(text: str) -> set[str]:
    return {e.lower().rstrip(".") for e in EMAIL.findall(deobfuscate(text or ""))}


def digits(phone: str) -> str:
    d = re.sub(r"\D", "", phone or "")
    return d[2:] if d.startswith("00") else d


def _same_number(a: str, b: str) -> bool:
    """Same number written differently: +49 731 123 vs 0731/123. Compares the trailing digits."""
    a, b = digits(a), digits(b)
    if len(a) < 6 or len(b) < 6:
        return False
    n = min(len(a), len(b), 9)
    return a[-n:] == b[-n:]


def phones_in(text: str) -> list[str]:
    return [p.strip() for p in PHONE.findall(text or "") if 7 <= len(digits(p)) <= 15]


def email_on(page_text: str, email: str) -> bool:
    return bool(email) and email.strip().lower() in emails_in(page_text)


def phone_on(page_text: str, phone: str) -> bool:
    return bool(phone) and any(_same_number(phone, p) for p in phones_in(page_text))


def is_personal(email: str) -> bool:
    """firstname.lastname@ rather than info@: a personal mail should reach a person."""
    local = (email or "").split("@")[0].lower()
    return bool(local) and local not in GENERIC_LOCAL


def site_root(url: str) -> str:
    parts = urlsplit((url or "").strip())
    if not parts.hostname:
        parts = urlsplit("https://" + (url or "").strip())
    return f"https://{parts.hostname}/" if parts.hostname else ""


def domain(url: str) -> str:
    host = urlsplit(site_root(url)).hostname or ""
    return host.lower().removeprefix("www.")


def office_pages(website: str, limit: int = MAX_PAGES) -> list[Page]:
    """Home page plus imprint, contact and team pages of one website (same domain only)."""
    root = site_root(website)
    if not root:
        return []
    first = read(root)
    if not first:
        return []
    home, links = first
    own = domain(home.url) or domain(root)
    pages, seen, wanted = [home], {home.url.rstrip("/")}, []
    for href, label in links:
        url = urljoin(home.url, href).split("#")[0]
        if domain(url) != own or url.rstrip("/") in seen:
            continue
        if CONTACT_LINK.search(label) or CONTACT_LINK.search(urlsplit(url).path):
            seen.add(url.rstrip("/"))
            # imprint and contact first: they carry the official address
            wanted.append((0 if re.search(r"impressum|imprint|kontakt|contact|aviso|contacto|contato", url + label, re.I) else 1, url))
    for _, url in sorted(wanted)[: limit - 1]:
        got = read(url)
        if got:
            pages.append(got[0])
    return pages


def cached_office_pages(db, website: str, now_ts: int) -> list[Page]:
    """Office pages, cached per domain: the same architect plans many halls, so most offices are read only once."""
    key = domain(website)
    if not key:
        return []
    row = db.one("SELECT data, checked FROM offices WHERE domain=?", (key,))
    if row and now_ts - row["checked"] < OFFICE_CACHE_DAYS * 86400:
        return [Page(**p) for p in json.loads(row["data"])]
    pages = office_pages(website)
    if pages:
        with db.tx() as conn:
            conn.execute("INSERT OR REPLACE INTO offices (domain, data, checked) VALUES (?,?,?)",
                         (key, json.dumps([{"url": p.url, "text": p.text[:20000]} for p in pages], ensure_ascii=False), now_ts))
    return pages


def excerpt(pages: list[Page], budget: int = 9000) -> str:
    """The part of the pages that matters for contacts: lines around addresses, phone numbers and roles.
    Keeps the extraction prompt small instead of sending whole websites to Claude."""
    roles = re.compile(r"inhaber|geschäftsf|gesch(ä|ae)ftsführ|partner|projektleit|architekt|leitung|leiter|"
                       r"team|kontakt|impressum|telefon|tel\.|fon|e-?mail|owner|director|socio|arquitect|ejecutiv", re.I)
    out, used = [], 0
    for page in pages:
        lines = page.text.splitlines()
        keep = set()
        for i, line in enumerate(lines):
            if EMAIL.search(deobfuscate(line)) or PHONE.search(line) or roles.search(line):
                keep.update(range(max(0, i - 2), min(len(lines), i + 3)))
        body = "\n".join(lines[i] for i in sorted(keep))[:4000]
        if body:
            block = f"### {page.url}\n{body}\n"
            if used + len(block) > budget:
                break
            out.append(block)
            used += len(block)
    return "\n".join(out)
