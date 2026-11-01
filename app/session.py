"""
Login sessions: who is signed in, proved by a cookie instead of a password.

One job: hand out unguessable tokens after a successful login, say who a
token belongs to, and forget it on logout or expiry. Nothing here checks a
password or knows about HTTP beyond reading one cookie out of a header.

Why sessions at all: HTTP Basic sends the system password with every
request in the Authorization header, which is the one header apps also use
for their own tokens (Jellyfin's web app, most notes apps). Two things
fighting over one header cannot both work. A session cookie leaves the
header to the app, keeps the password off every later request, and can be
ended on the server (logout) instead of living in the browser until it closes.

The store is in memory, in the root helper's process. Restarting the helper
signs everyone out, which is the right behaviour after an upgrade, and there
is no file of live tokens to protect. A token lives for a fixed time from
login (SESSION_HOURS, default 24), the same number the cookie is given, so
the browser and the server never disagree about when it ends.
"""

import os
import secrets
import threading
import time

COOKIE_NAME = "dwd_session"
SESSION_SECONDS = float(os.environ.get("DWARVENDASH_SESSION_HOURS", "24")) * 3600
PER_USER_LIMIT = 20


class SessionStore:
    def __init__(self, ttl_seconds=SESSION_SECONDS, clock=time.time, per_user_limit=PER_USER_LIMIT):
        self.ttl = ttl_seconds
        self._clock = clock
        self._limit = per_user_limit
        self._sessions = {}  # token -> (username, expires)
        self._lock = threading.Lock()

    def create(self, username):
        """A new token for a user whose password was just checked."""
        token = secrets.token_urlsafe(32)
        now = self._clock()
        with self._lock:
            self._drop_expired(now)
            # Dict order is creation order. A person logging in forever from
            # new browsers cannot grow this without bound: past the limit the
            # oldest of theirs is forgotten.
            mine = [t for t, (u, _) in self._sessions.items() if u == username]
            for old in mine[: max(0, len(mine) - self._limit + 1)]:
                del self._sessions[old]
            self._sessions[token] = (username, now + self.ttl)
        return token

    def lookup(self, token):
        """The username this token belongs to, or None (unknown, expired, empty)."""
        if not token:
            return None
        now = self._clock()
        with self._lock:
            hit = self._sessions.get(token)
            if hit is None:
                return None
            if hit[1] <= now:
                del self._sessions[token]
                return None
            return hit[0]

    def revoke(self, token):
        with self._lock:
            self._sessions.pop(token, None)

    def count(self):
        with self._lock:
            self._drop_expired(self._clock())
            return len(self._sessions)

    def _drop_expired(self, now):
        for token in [t for t, (_, exp) in self._sessions.items() if exp <= now]:
            del self._sessions[token]


def token_from_cookie_header(cookie_header, name=COOKIE_NAME):
    """
    The value of one named cookie from a Cookie header, or None. Written by
    hand rather than with http.cookies, which raises on the sort of malformed
    header anyone can send.
    """
    if not cookie_header:
        return None
    for part in cookie_header.split(";"):
        key, sep, value = part.strip().partition("=")
        if sep and key == name:
            return value or None
    return None


def set_cookie_header(token, ttl_seconds, secure):
    """
    The Set-Cookie value for a new session. HttpOnly keeps scripts in a page
    (or in an app behind the proxy) from reading it, SameSite=Lax keeps other
    sites from making the browser send it on a form post, Secure keeps it off
    plain HTTP when the dashboard is served over HTTPS.
    """
    parts = [f"{COOKIE_NAME}={token}", "Path=/", f"Max-Age={int(ttl_seconds)}", "HttpOnly", "SameSite=Lax"]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def clear_cookie_header(secure):
    parts = [f"{COOKIE_NAME}=", "Path=/", "Max-Age=0", "HttpOnly", "SameSite=Lax"]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def safe_next(target, default="/"):
    """
    Where to send someone after login, but only ever somewhere on this site.
    A login link that could carry a person to another site afterwards is the
    classic way to make a phishing page look trustworthy. Anything that is not
    a plain path on this host, and anything that would loop back into the login
    itself, becomes the default.
    """
    if not isinstance(target, str) or not target.startswith("/") or len(target) > 2048:
        return default
    if target.startswith("//") or "\\" in target or any(ord(c) < 32 or ord(c) == 127 for c in target):
        return default
    path = target.split("?", 1)[0].split("#", 1)[0]
    if path in ("/login", "/logout"):
        return default
    return target
