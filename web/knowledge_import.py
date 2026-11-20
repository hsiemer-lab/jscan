"""Bounded public webpage import; DNS addresses are pinned for every redirect."""
import http.client
import ipaddress
import socket
import ssl
import time
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin
from web.auth import AuthError

ERROR = 'Die Webseite konnte nicht gelesen werden. Nutze eine öffentliche HTML-Seite oder füge den Text manuell ein.'

class PageText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = 0
        self.parts = []
    def handle_starttag(self, tag, attrs):
        if tag in ('script','style','noscript','svg','template'):
            self.hidden += 1
    def handle_endtag(self, tag):
        if tag in ('script','style','noscript','svg','template'):
            self.hidden = max(0, self.hidden-1)
    def handle_data(self, value):
        if not self.hidden and value.strip():
            self.parts.append(value.strip())


def destination(url):
    parsed = urlsplit(url)
    if (parsed.scheme not in ('https','http') or not parsed.hostname or parsed.username or parsed.password
            or parsed.port not in (None, 80 if parsed.scheme == 'http' else 443)):
        raise ValueError('Invalid URL')
    host = parsed.hostname.encode('idna').decode('ascii')
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise ValueError('Non-public destination')
    return parsed, host, port, addresses[0][4][0]


def fetch_page(url):
    deadline = time.monotonic()+25
    try:
        for _ in range(5):
            parsed, host, port, address = destination(url)
            remaining = deadline-time.monotonic()
            if remaining <= 0:
                raise ValueError('Timeout')
            conn = http.client.HTTPConnection(host, port, timeout=min(8, remaining))
            # Connect to the checked numeric address, never resolve the host again.
            conn.sock = socket.create_connection((address, port), timeout=min(8, remaining))
            try:
                if parsed.scheme == 'https':
                    conn.sock = ssl.create_default_context().wrap_socket(conn.sock, server_hostname=host)
                target = parsed.path or '/'
                if parsed.query:
                    target += '?' + parsed.query
                conn.request('GET', target, headers={'User-Agent':'JSCAN-Knowledge/1.0','Accept':'text/html,text/plain','Accept-Encoding':'identity'})
                response = conn.getresponse()
                if response.status in (301,302,303,307,308):
                    url = urljoin(url, response.getheader('Location') or '')
                    continue
                if response.status != 200 or response.headers.get_content_type() not in ('text/html','text/plain'):
                    raise ValueError('Unsupported response')
                if response.getheader('Content-Encoding', 'identity') != 'identity':
                    raise ValueError('Unsupported encoding')
                content = bytearray()
                while len(content) <= 2_000_000:
                    remaining = deadline-time.monotonic()
                    if remaining <= 0:
                        raise ValueError('Timeout')
                    if conn.sock:
                        conn.sock.settimeout(min(8, remaining))
                    chunk = response.read1(min(65536, 2_000_001-len(content)))
                    if not chunk:
                        break
                    content.extend(chunk)
                if len(content)>2_000_000:
                    raise ValueError('Page too large')
                text = content.decode(response.headers.get_content_charset() or 'utf-8', errors='replace')
                if response.headers.get_content_type() == 'text/html':
                    parser = PageText(); parser.feed(text); text = '\n'.join(parser.parts)
                if len(text.strip()) < 100:
                    raise ValueError('No readable text')
                return {'source':url, 'text':text[:45000]}
            finally:
                conn.close()
        raise ValueError('Too many redirects')
    except (OSError, ValueError, http.client.HTTPException, LookupError):
        raise AuthError(400, ERROR) from None
