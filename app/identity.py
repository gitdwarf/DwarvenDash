"""
Who is making this request? Proven by their own credentials, never by a header.

One job: turn the credentials nginx forwards (the session cookie, or an
Authorization: Basic header) into a verified username, by asking the login
helper (authcheck.py, root, loopback).

Why not trust the X-Authenticated-User header nginx sets? Because nginx is
not the only thing that can reach this server. Any account on the machine can
open a connection to its port and write whatever header it likes, and so could
become any user: read their config, change it, add or remove their apps. The
credentials cannot be forged that way. A caller has to know the password, or
hold a session token that only the helper can hand out.

The dashboard process is not root and cannot check a password itself, so the
check is a call to authcheck.py's /check, the same one nginx's auth_request
makes. A successful answer is remembered for a short while, keyed by a hash of
the credentials (a password or token itself is never stored), so a page load
does not cost one check per file. Failures are never remembered. The downside
of the cache is that a logout, or removing someone from the group, takes up to
the cache time to bite here. nginx asks the helper afresh on every request and
stops them first, so this only matters to something that reaches this server
without going through nginx, and that has to hold the credentials anyway.
"""

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request

AUTHCHECK_BASE = os.environ.get("DWARVENDASH_AUTHCHECK_URL", "http://127.0.0.1:8091")
CACHE_SECONDS = float(os.environ.get("DWARVENDASH_AUTH_CACHE_SECONDS", "30"))
CACHE_LIMIT = 512

# The only request headers that carry proof of identity.
CREDENTIAL_HEADERS = ("Authorization", "Cookie")

_cache = {}  # sha256 of the credential headers -> (username, expires)
_lock = threading.Lock()


def credential_headers(headers):
    """Just the identity-proving headers of a request, for passing on to the helper."""
    headers = headers or {}
    return {name: headers.get(name) for name in CREDENTIAL_HEADERS if headers.get(name)}


def verified_user(headers):
    """The username these request headers prove, or None."""
    creds = credential_headers(headers)
    if not creds:
        return None

    key = hashlib.sha256(json.dumps(creds, sort_keys=True).encode("utf-8", "replace")).hexdigest()
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and hit[1] > now:
            return hit[0]

    request = urllib.request.Request(AUTHCHECK_BASE + "/check", headers=creds)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            username = response.headers.get("X-Authenticated-User")
    except (urllib.error.URLError, OSError):
        return None
    if not username:
        return None

    with _lock:
        if len(_cache) >= CACHE_LIMIT:
            for stale in [k for k, (_, expires) in _cache.items() if expires <= now]:
                del _cache[stale]
            if len(_cache) >= CACHE_LIMIT:
                _cache.clear()
        _cache[key] = (username, now + CACHE_SECONDS)
    return username
