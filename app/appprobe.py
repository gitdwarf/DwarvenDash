"""
DwarvenDash app probe: ask a running app how it wants to be served.

One job: look at an app that is already listening on a local port and say
which prefix mode it needs (strip, keep, script-name or own-port), plus the
other awkward habits that bite later (listening on every interface, checking
the Host header, wanting its own HTTP login, cookies on the whole site).

Every finding comes from asking the app, never from a list of known apps. The
questions are the ones that, measured, separated the apps that worked under
/<app>/ from the ones that did not:

  * Where does the page send the browser? Links, scripts, forms and redirects
    that start with "/" ignore the prefix (Memos, Home Assistant, Baikal's
    absolute <base>). Relative ones follow it (qBittorrent, yarr).
  * If told its mount point in X-Script-Name, does it write prefixed links?
    (Radicale)
  * If asked for /<prefix>/ directly, does it answer there with prefixed links?
    (Jupyter, Sonarr, Jellyfin once their base URL is set)

It reads HTML and the first few scripts and stylesheets only. It cannot see a
link a script builds at run time, so "strip" is a strong hint, not a proof:
open the app once in a browser. The pure analysis (refs_in, classify,
decide) takes text and answers, so it is tested without a network.
"""

import http.client
import re
import socket
from urllib.parse import urljoin

PROBE_PREFIX = "/ddprobe"
MAX_BODY = 600_000
MAX_ASSETS = 10
SCRIPT_HITS_MIN = 3  # fewer root paths in scripts than this is noise (an example, a comment)
TIMEOUT = 6

MODES = ("strip", "script-name", "keep", "own-port")

# Cookie names every web framework uses. Two apps setting one on the same
# site fight over it, because cookies ignore paths we do not control and ports.
GENERIC_COOKIES = {"session", "sessionid", "sid", "csrftoken", "csrf", "phpsessid",
                   "jsessionid", "connect.sid", "token", "auth", "xsrf-token"}

# A link, script, form or stylesheet target in HTML.
_ATTR = re.compile(r"""<(\w+)\b[^<>]*?\b(?:src|href|action|data-src|poster)\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
_META_REFRESH = re.compile(r"""http-equiv\s*=\s*["']?refresh["']?[^>]*content\s*=\s*["'][^"']*url=([^"'>\s]+)""", re.I)
_BASE = re.compile(r"""<base\b[^>]*\bhref\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
# What a script or stylesheet does with a root-absolute path. Only forms that
# are surely a request, so a regex or a plain string does not count.
_JS_ROOTED = re.compile(
    r"""(?:fetch\(|import\(|new\s+URL\(|\.open\(\s*["'][A-Z]+["']\s*,|url\()\s*[`"']?(/[A-Za-z0-9_.~-][^"'`)\s]*)""")
_JS_ASSET_LITERAL = re.compile(r"""["'`](/(?:assets|static|api|build|dist|_next|js|css|images)/[^"'`\s]*)""")
_WEBSOCKET = re.compile(r"""new\s+WebSocket\(|EventSource\(|socket\.io""")


def refs_in(html):
    """
    Every URL an HTML page points the browser at, as (kind, value): kind is
    "attr" for what loads with the page (script, stylesheet, image, form), "link"
    for an <a href> the person has to click, "base" for <base href>, "refresh"
    for a meta refresh.
    """
    found = []
    for m in _BASE.finditer(html):
        found.append(("base", m.group(1) or m.group(2) or ""))
    for m in _ATTR.finditer(html):
        if m.group(1).lower() == "base":
            continue  # already taken above, as "base"
        value = m.group(2) if m.group(2) is not None else (m.group(3) or "")
        # A link the person clicks (<a>) only matters when clicked; everything else loads with the page.
        found.append(("link" if m.group(1).lower() == "a" else "attr", value))
    for m in _META_REFRESH.finditer(html):
        found.append(("refresh", m.group(1)))
    return found


def classify(value, own_hosts=("127.0.0.1", "localhost")):
    """
    "rooted" for a path that starts with one "/" (ignores any prefix), "absolute"
    for a full URL to this machine (also ignores the prefix, and carries a
    host the proxy does not use), "relative" for the rest that stay under the
    prefix, and "other" for what does not matter (other sites, data:, #, mailto:).
    """
    v = value.strip()
    if not v or v.startswith(("#", "data:", "mailto:", "javascript:", "tel:", "blob:")):
        return "other"
    if v.startswith("//"):
        return "other"
    if v.startswith("/"):
        return "rooted"
    m = re.match(r"^[a-z][a-z0-9+.-]*://([^/:?#]+)", v, re.I)
    if m:
        return "absolute" if m.group(1).lower() in own_hosts else "other"
    return "relative"


def rooted_refs(html, own_hosts=("127.0.0.1", "localhost"), clicked=False):
    """
    The references in a page that do not follow a prefix. Links the person
    has to click are left out unless clicked=True: one stray link does not
    decide how an app is served, and Syncthing has one.
    """
    out = []
    for kind, value in refs_in(html):
        if kind == "link" and not clicked:
            continue
        if classify(value, own_hosts) in ("rooted", "absolute"):
            out.append(value)
    return out


def rooted_in_script(text):
    """Root-absolute request targets a script or stylesheet contains."""
    found = set(m.group(1) for m in _JS_ROOTED.finditer(text))
    found.update(m.group(1) for m in _JS_ASSET_LITERAL.finditer(text))
    return sorted(found)


def prefixed(refs, prefix):
    """How many of these references already sit under the prefix."""
    p = prefix.rstrip("/") + "/"
    return sum(1 for r in refs if r.startswith(p))


def decide(plain_rooted, plain_redirect_rooted, script_rooted, script_prefixed,
           keep_status, keep_rooted, keep_prefixed):
    """
    The mode, from the measurements:

      plain_rooted           root-absolute links in the page asked for as "/"
      plain_redirect_rooted  its redirect (if any) points at a root path
      script_rooted/prefixed the same page asked with X-Script-Name set
      keep_status            status of GET <prefix>/ asked directly
      keep_rooted/prefixed   its links
    Returns (mode, reason).
    """
    if not plain_rooted and not plain_redirect_rooted:
        return "strip", "every link and redirect in the page is relative"
    if script_prefixed and script_prefixed == len(script_rooted):
        return "script-name", "told its mount point in X-Script-Name it writes prefixed links"
    if keep_status == 200 and keep_prefixed and keep_prefixed == len(keep_rooted):
        return "keep", "answers at the prefix itself and its links stay under it"
    return "own-port", "its links and redirects start at the site root and it cannot be told otherwise"


# ---------------------------------------------------------------------
# Asking the app
# ---------------------------------------------------------------------

def _get(port, path, headers=None, method="GET", host="127.0.0.1"):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=TIMEOUT)
    h = {"Host": host, "Accept": "text/html,*/*", "User-Agent": "dwarvendash-probe", "Accept-Encoding": "identity"}
    h.update(headers or {})
    try:
        conn.request(method, path, headers=h)
        r = conn.getresponse()
        body = r.read(MAX_BODY)
        return {"status": r.status, "headers": {k.lower(): v for k, v in r.getheaders()},
                "set_cookies": [v for k, v in r.getheaders() if k.lower() == "set-cookie"],
                "body": body.decode("utf-8", "replace")}
    except (OSError, http.client.HTTPException) as err:
        return {"status": 0, "headers": {}, "set_cookies": [], "body": "", "error": str(err)}
    finally:
        conn.close()


def _page_refs(page):
    """(rooted refs, redirect target if rooted, status)."""
    rooted = rooted_refs(page["body"]) if "html" in page["headers"].get("content-type", "html") else []
    loc = page["headers"].get("location", "")
    redirect = [loc] if loc and classify(loc) in ("rooted", "absolute") else []
    return rooted, redirect


def _assets(port, page, base_path="/"):
    """Text of the first few same-origin scripts and stylesheets a page names."""
    seen, texts = set(), []
    for kind, value in refs_in(page["body"]):
        v = value.split("#")[0].split("?")[0]
        if kind != "attr" or not v.endswith((".js", ".mjs", ".css")) or classify(v) not in ("rooted", "relative"):
            continue
        if v in seen:
            continue
        seen.add(v)
        got = _get(port, urljoin(base_path, v))
        if got["status"] == 200:
            texts.append(got["body"])
        if len(seen) >= MAX_ASSETS:
            break
    return texts


def local_addresses():
    """This machine's addresses other than loopback."""
    addrs = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                addrs.add(ip)
    except OSError:
        pass
    return sorted(addrs)


def reachable_on(ip, port):
    try:
        with socket.create_connection((ip, port), timeout=2):
            return True
    except OSError:
        return False


def probe(port, path="/"):
    """
    Ask the app listening on 127.0.0.1:<port>, starting at `path` ("/" unless the app answers
    nothing there). Returns a dict:
      mode, reason, evidence (the numbers behind the choice), warnings (list of
      text), notes (list), reachable (False when nothing answered).
    """
    plain = _get(port, path)
    if plain["status"] == 0:
        return {"reachable": False, "error": plain.get("error", "no answer"), "mode": None,
                "reason": "", "evidence": {}, "warnings": [], "notes": []}

    warnings, notes = [], []
    base_path = None
    if plain["status"] >= 400 and not refs_in(plain["body"]):
        return {"reachable": True, "mode": None,
                "reason": f"it answers HTTP {plain['status']} at / and shows no links, so there is nothing to judge. "
                          "An app set up for a base path (Node-RED's httpRoot) does this: probe the path it lives at.",
                "evidence": {"status": plain["status"]}, "warnings": [], "notes": []}
    rooted, redirect = _page_refs(plain)
    assets = _assets(port, plain, path)
    script_hits = sorted({r for text in assets for r in rooted_in_script(text)})

    scripted = _get(port, path, {"X-Script-Name": PROBE_PREFIX, "X-Forwarded-Prefix": PROBE_PREFIX})
    s_rooted, s_redirect = _page_refs(scripted)
    s_all = s_rooted + s_redirect
    kept = _get(port, PROBE_PREFIX + "/")
    k_rooted, k_redirect = _page_refs(kept)
    k_all = k_rooted + k_redirect
    # A page that has references only counts as "following the prefix" if they
    # are not all identical to the plain ones (an app ignoring the header).
    s_prefixed = prefixed(s_all, PROBE_PREFIX) if sorted(s_all) != sorted(rooted + redirect) else 0
    k_prefixed = prefixed(k_all, PROBE_PREFIX)

    mode, reason = decide(
        plain_rooted=rooted, plain_redirect_rooted=redirect,
        script_rooted=s_all, script_prefixed=s_prefixed,
        keep_status=kept["status"], keep_rooted=k_all, keep_prefixed=k_prefixed,
    )
    if path != "/" and plain["status"] < 400:
        mode = "keep"
        base_path = path
        reason = f"it answers at {path}, so it was told a base path and needs the prefix kept"
        notes.append(f"Register with --url-prefix {path} so the dashboard path matches the app's base path.")
    elif mode == "own-port":
        base = _own_base_path(port, rooted + redirect)
        if base:
            mode = "keep"
            base_path = base
            reason = f"it is already set up for the base path {base} and everything it serves stays under it"
            notes.append(f"Register with --url-prefix {base} so the dashboard path matches the app's base path.")
    if mode == "strip" and len(script_hits) >= SCRIPT_HITS_MIN:
        mode = "own-port"
        reason = ("the page is relative but its scripts request root paths (%s), which a prefix breaks"
                  % ", ".join(script_hits[:3]))
    elif mode == "strip":
        if script_hits:
            notes.append("A script mentions a root path (%s), probably an example or a rarely used call." % ", ".join(script_hits[:2]))
        notes.append("Only the page and %d script or stylesheet files were read. A link a script builds "
                     "at run time cannot be seen from here, so open the app once through DwarvenDash to confirm." % len(assets))

    # Habits that bite later, whatever the mode.
    for ip in local_addresses():
        if reachable_on(ip, port):
            warnings.append(f"It also answers on {ip}:{port}, not only on 127.0.0.1. Anyone who can reach that "
                            "address skips the sign-in wall. Bind it to 127.0.0.1.")
            break
    wrong_host = _get(port, path, host="probe.invalid")
    if wrong_host["status"] in (400, 403, 421) and plain["status"] not in (400, 403, 421):
        warnings.append(f"It refuses an unknown Host header (HTTP {wrong_host['status']}). Add this server's "
                        "public name to the app's allowed hosts, or every request through nginx fails.")
    www = plain["headers"].get("www-authenticate", "")
    if plain["status"] == 401 and www:
        notes.append(f"It asks for its own HTTP login ({www.split(',')[0]}). DwarvenDash removes the system "
                     "password before the app sees it, so give the app a trusted-proxy login on X-Remote-User if it has one.")
    for cookie in plain["set_cookies"] + scripted["set_cookies"]:
        name = cookie.split("=", 1)[0].strip().lower()
        if name in GENERIC_COOKIES:
            warnings.append(f"It sets a cookie named '{name}'. Another app on this site may use the same name, "
                            "and cookies are shared by every app on the host (and by every port).")
            break
    blob = plain["body"] + " ".join(assets)
    if _WEBSOCKET.search(blob):
        notes.append("It uses WebSockets or server-sent events. DwarvenDash passes both.")

    return {
        "reachable": True, "mode": mode, "reason": reason, "url_prefix": base_path,
        "evidence": {"status": plain["status"], "rooted_links": rooted[:8], "rooted_redirect": redirect,
                     "script_rooted": script_hits[:8], "script_name_prefixed": s_prefixed,
                     "keep_status": kept["status"], "keep_prefixed": k_prefixed, "assets_read": len(assets)},
        "warnings": warnings, "notes": notes,
    }


def _first_segment(ref):
    path = re.sub(r"^[a-z][a-z0-9+.-]*://[^/]+", "", ref).split("?")[0].split("#")[0]
    parts = [p for p in path.split("/") if p]
    return parts[0] if len(parts) > 1 or (parts and path.endswith("/")) else None


def _own_base_path(port, refs):
    """
    "/seg/" when every root path the app uses starts with the same directory and
    asking for that directory gives a real page whose own links stay under it:
    the app was told a base path (Jupyter's base_url) and is not a root-lover.
    """
    segs = {_first_segment(r) for r in refs}
    if len(segs) != 1 or None in segs:
        return None
    base = "/" + segs.pop() + "/"
    there = _get(port, base)
    inner_rooted, inner_redirect = _page_refs(there)
    inner = inner_rooted + inner_redirect
    ok = there["status"] in (200, 301, 302, 303, 307, 308) and (not inner or prefixed(inner, base.rstrip("/")) == len(inner))
    return base if ok else None


def suggest_public_port(taken, start=9441, end=9499):
    """The first port from `start` that is neither registered nor listening."""
    for port in range(start, end + 1):
        if port in taken:
            continue
        try:
            with socket.socket() as s:
                s.settimeout(0.3)
                if s.connect_ex(("127.0.0.1", port)) != 0:
                    return port
        except OSError:
            continue
    return None


def registration_from_probe(result, taken_ports=()):
    """
    What to register, from a probe: {"prefix_mode", "public_port", "url_prefix"}, or None when
    the probe could not decide (nothing answered, or nothing to judge). url_prefix is only
    set when the app has a base path of its own that the dashboard path must match.
    """
    if not result.get("reachable") or not result.get("mode"):
        return None
    out = {"prefix_mode": result["mode"], "public_port": None, "url_prefix": result.get("url_prefix")}
    if result["mode"] == "own-port":
        out["public_port"] = suggest_public_port(set(taken_ports))
        if out["public_port"] is None:
            return None
    return out


def render_report(app, port, result, taken_ports=()):
    """The finding as text for a person, ending with the command to register it."""
    if not result["reachable"]:
        return f"Nothing answered on 127.0.0.1:{port} ({result.get('error', 'no answer')}). Start the app first."
    lines = [f"Probe of {app} on 127.0.0.1:{port}", ""]
    lines.append(f"  Prefix mode:  {result['mode']}")
    lines.append(f"  Because:      {result['reason']}")
    ev = result["evidence"]
    if ev["rooted_links"]:
        lines.append(f"  Root links:   {', '.join(ev['rooted_links'][:4])}")
    if ev["script_rooted"]:
        lines.append(f"  Script paths: {', '.join(ev['script_rooted'][:4])}")
    for w in result["warnings"]:
        lines.append(f"  WARNING:      {w}")
    for n in result["notes"]:
        lines.append(f"  Note:         {n}")
    lines.append("")
    flag = f"--prefix-mode {result['mode']}"
    if result["mode"] == "own-port":
        port_number = suggest_public_port(set(taken_ports))
        flag += f" --public-port {port_number}" if port_number else " --public-port <free port>"
    elif result["mode"] == "strip":
        flag = "(default, no --prefix-mode needed)"
    lines.append(f"  Register with: dwarven-provision.py --app {app} {flag} --exec-template '...' --register-only")
    if result["mode"] == "keep":
        lines.append("                 and tell the app its base URL is /%s/." % app)
    if result["mode"] == "own-port":
        lines.append("                 and open that port in the firewall.")
    return "\n".join(lines)
