"""Bounded fetch of a public web page for the knowledge import.

Every hop (including redirects) is resolved once, checked to be a public
address and then connected to by that exact address, so a page cannot point
the server at internal services.
"""
import http.client
import ipaddress
import socket
import ssl
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

LIMIT = 2_000_000
ERROR = "Die Webseite konnte nicht gelesen werden. Nutze eine öffentliche HTML-Seite oder füge den Text von Hand ein."


class FetchError(Exception):
    pass


class _Text(HTMLParser):
    HIDDEN = {"script", "style", "noscript", "svg", "template"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.hidden += tag in self.HIDDEN

    def handle_endtag(self, tag):
        if tag in self.HIDDEN:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())


def _destination(url: str):
    parts = urlsplit(url)
    default = 443 if parts.scheme == "https" else 80
    if parts.scheme not in ("https", "http") or not parts.hostname or parts.username or parts.password \
            or parts.port not in (None, default):
        raise ValueError("invalid url")
    host = parts.hostname.encode("idna").decode("ascii")
    addresses = socket.getaddrinfo(host, default, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError("non-public destination")
    return parts, host, default, addresses[0][4][0]


def fetch_page(url: str) -> dict:
    deadline = time.monotonic() + 25
    try:
        for _ in range(5):
            parts, host, port, address = _destination(url)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError("timeout")
            conn = http.client.HTTPConnection(host, port, timeout=min(8, remaining))
            conn.sock = socket.create_connection((address, port), timeout=min(8, remaining))
            try:
                if parts.scheme == "https":
                    conn.sock = ssl.create_default_context().wrap_socket(conn.sock, server_hostname=host)
                target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
                conn.request("GET", target, headers={"User-Agent": "Hallenradar-Wissen/3", "Accept": "text/html,text/plain",
                                                     "Accept-Encoding": "identity"})
                response = conn.getresponse()
                if response.status in (301, 302, 303, 307, 308):
                    url = urljoin(url, response.getheader("Location") or "")
                    continue
                ctype = response.headers.get_content_type()
                if response.status != 200 or ctype not in ("text/html", "text/plain") \
                        or response.getheader("Content-Encoding", "identity") != "identity":
                    raise ValueError("unsupported response")
                body = bytearray()
                while len(body) <= LIMIT:
                    if time.monotonic() > deadline:
                        raise ValueError("timeout")
                    chunk = response.read1(65536)
                    if not chunk:
                        break
                    body.extend(chunk)
                if len(body) > LIMIT:
                    raise ValueError("too large")
                text = body.decode(response.headers.get_content_charset() or "utf-8", errors="replace")
                if ctype == "text/html":
                    parser = _Text()
                    parser.feed(text)
                    text = "\n".join(parser.parts)
                if len(text.strip()) < 100:
                    raise ValueError("no text")
                return {"source": url, "text": text[:45000]}
            finally:
                conn.close()
        raise ValueError("too many redirects")
    except (OSError, ValueError, http.client.HTTPException, LookupError):
        raise FetchError(ERROR) from None
