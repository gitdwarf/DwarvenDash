"""
App icons: find the icon a web app advertises about itself.

One job: given the loopback port of a user's running instance, return
that app's own favicon as (bytes, content_type), or None. Nothing here
knows about users, ports files or HTTP routing, server.py does that.

Safety: only ever talks to 127.0.0.1 on the one port it is given (the
caller takes that from the port map for the authenticated user), never
follows a redirect off that host and port, and caps both time and size.
So a malicious page cannot steer the fetch at anything else.
"""

import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

MAX_PAGE_BYTES = 256 * 1024
MAX_ICON_BYTES = 256 * 1024
TIMEOUT_SECONDS = 3
HIT_TTL = 3600       # a found icon is reused for an hour
MISS_TTL = 300       # a failed lookup is retried after five minutes

_ICON_RELS = ("icon", "shortcut icon", "apple-touch-icon")
_cache = {}  # (app, port) -> (expires, result)


class _IconLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = []  # (rank, href)

    def handle_starttag(self, tag, attrs):
        if tag != "link":
            return
        a = dict(attrs)
        rel = " ".join((a.get("rel") or "").lower().split())
        if a.get("href") and rel in _ICON_RELS:
            self.found.append((_ICON_RELS.index(rel), a["href"]))


def find_icon_href(html):
    """The best icon link in a page, preferring plain icon over touch icon, or None."""
    parser = _IconLinks()
    try:
        parser.feed(html if isinstance(html, str) else html.decode("utf-8", "replace"))
    except Exception:  # broken markup is not worth failing over
        pass
    return min(parser.found)[1] if parser.found else None


class _SameHostRedirects(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only if it stays on the original host and port."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SameHostRedirects)


def _get(url, limit):
    """(body, content_type) or None. Reads at most limit+1 bytes, over the limit is a failure."""
    try:
        with _opener.open(url, timeout=TIMEOUT_SECONDS) as resp:
            body = resp.read(limit + 1)
            if len(body) > limit:
                return None
            return body, resp.headers.get_content_type(), resp.geturl()
    except (urllib.error.URLError, OSError, ValueError):
        return None


def _looks_like_icon(body, content_type, url):
    if content_type.startswith("image/"):
        return True
    # Plenty of apps serve favicon.ico as octet-stream.
    return url.lower().split("?")[0].endswith(".ico") and body[:4] in (b"\x00\x00\x01\x00", b"\x00\x00\x02\x00")


def _fetch(port):
    base = f"http://127.0.0.1:{port}/"
    candidates = []
    page = _get(base, MAX_PAGE_BYTES)
    if page:
        href = find_icon_href(page[0])
        if href:
            # urljoin handles relative, root-relative and absolute links. An
            # absolute link to anywhere else is dropped by the host check.
            candidates.append(urllib.parse.urljoin(page[2], href))
    candidates.append(base + "favicon.ico")

    for url in candidates:
        if urllib.parse.urlsplit(url).netloc != f"127.0.0.1:{port}":
            continue
        got = _get(url, MAX_ICON_BYTES)
        if got and got[0] and _looks_like_icon(got[0], got[1], got[2]):
            ctype = got[1] if got[1].startswith("image/") else "image/x-icon"
            return got[0], ctype
    return None


def get_app_icon(app, port, now=time.time):
    """Cached lookup. Misses are cached too, so a down instance is not hammered."""
    key = (app, port)
    hit = _cache.get(key)
    if hit and hit[0] > now():
        return hit[1]
    result = _fetch(port)
    _cache[key] = (now() + (HIT_TTL if result else MISS_TTL), result)
    return result
