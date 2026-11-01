#!/usr/bin/env python3
"""
DwarvenDash server. Stdlib only: http.server for routing and SSE,
json/os for everything else. No Flask, no psutil, no pip install at all.

Mantra #6: perfection = nothing left to take away. This is deliberately
as thin as it can be while still working.
"""

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import appicon
import appprovision
import appstatus
import gpu
import hostinfo
import identity
import stats
import themes
import userconfig
import version

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

SAMPLE_INTERVAL_SECONDS = 1.5

# Where /proc and /sys are read from. Always "/" on a real host, the tests
# point it at a fake tree because their machine has no swap or sensors.
HOST_ROOT = os.environ.get("DWARVENDASH_HOST_ROOT", "/")

# Shared monitors: single dashboard, single set of counters. If you ever
# want multi-client independent polling intervals, these would need to
# move to per-connection state instead of module-level globals.
_cpu_monitor = stats.CPUMonitor()
_net_monitor = stats.NetMonitor()

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}


def build_snapshot(config, username=None):
    snapshot = {
        "timestamp": time.time(),
        "cpu": _cpu_monitor.sample(),
        "mem": stats.mem_stats(HOST_ROOT),
        "disk": stats.disk_stats(HOST_ROOT),
        "net": dict(_net_monitor.sample(), **({"link_bytes_per_sec": link} if (link := stats.link_capacity(HOST_ROOT)) else {})),
        "load": stats.load_avg(),
        "host": hostinfo.host_facts(HOST_ROOT),
    }
    # Hardware readings exist only on machines that expose them, so a key is
    # present only when something was read. The frontend offers what is there.
    for key, reader in (("cpufreq", hostinfo.cpu_freq), ("temps", hostinfo.temperatures), ("fans", hostinfo.fans)):
        reading = reader(HOST_ROOT)
        if reading:
            snapshot[key] = reading
    gpus = gpu.readings(HOST_ROOT)
    if gpus:
        snapshot["gpu"] = gpus
    # Only when the user switched app status on, otherwise no connections are made at all.
    if username and config.get("app_status") is True:
        snapshot["apps"] = appstatus.instance_status(username)
    return snapshot


class Handler(BaseHTTPRequestHandler):
    server_version = f"DwarvenDash/{version.get_version()}"

    def log_message(self, fmt, *args):
        # Default logs every SSE keepalive to stderr, drowns out anything
        # useful. Quiet by default; uncomment below if debugging routing.
        pass

    def _get_username(self):
        # Proven by the caller's own credentials, never read from a header
        # someone could simply write. See identity.py for why.
        return identity.verified_user(self.headers)

    def _refuse_unauthenticated(self):
        self.send_response(401)
        # Behind nginx a browser is sent to the login form before it gets
        # here. Asking for Basic credentials again would put a native login
        # box over a page whose session just ended, so only someone who
        # brought no session at all (curl, a script) is offered the challenge.
        if not self.headers.get("Cookie"):
            self.send_header("WWW-Authenticate", 'Basic realm="DwarvenDash"')
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        username = self._get_username()
        if username is None:
            self._refuse_unauthenticated()
            return

        if self.path == "/events":
            self._handle_sse(username)
        elif self.path == "/config.json":
            config = userconfig.load_config_for_user(username)
            self._serve_bytes(json.dumps(config).encode(), "application/json")
        elif self.path == "/available-apps":
            apps = []
            if username:
                config = userconfig.load_config_for_user(username)
                # Checking launcher membership rather than the port map
                # directly: they're kept in lockstep by
                # _handle_deprovision_app (real teardown happens first,
                # the launcher entry only comes off after it succeeds),
                # so in the normal case these agree. Checking the
                # launcher is still the more honest source of truth for
                # "what does this user see as added", since it's what
                # actually drives the dashboard.
                linked_urls = {
                    link.get("url")
                    for group in config.get("launcher", [])
                    for link in group.get("links", [])
                }
                for app in appprovision.list_registered_apps():
                    policy = appprovision.get_app_policy(app)
                    if policy and policy["url_prefix"] not in linked_urls:
                        apps.append({"app": app, "url_prefix": policy["url_prefix"]})
            self._serve_bytes(json.dumps(apps).encode(), "application/json")
        elif self.path == "/themes":
            self._handle_theme_list(username)
        elif self.path.split("?", 1)[0] == "/theme.css":
            self._handle_theme_css(username)
        elif self.path == "/version.json":
            self._serve_bytes(json.dumps({"version": version.get_version()}).encode(), "application/json")
        elif self.path.startswith("/app-icon/"):
            self._handle_app_icon(username)
        elif self.path == "/" or self.path == "/index.html":
            self._serve_file("index.html")
        else:
            # anything else maps directly to a file in static/
            self._serve_file(self.path.lstrip("/"))

    def do_POST(self):
        username = self._get_username()
        if username is None:
            self._refuse_unauthenticated()
            return

        if self.path == "/provision-app":
            self._handle_provision_app(username)
            return

        if self.path == "/deprovision-app":
            self._handle_deprovision_app(username)
            return

        if self.path == "/add-bookmark":
            self._handle_add_bookmark(username)
            return

        if self.path == "/theme":
            self._handle_theme_choose(username)
            return

        if self.path != "/config.json":
            self.send_error(404, "Not found")
            return

        if not username:
            self.send_error(400, "No authenticated user, cannot save config")
            return

        length = int(self.headers.get("Content-Length", 0))
        try:
            new_config = json.loads(self.rfile.read(length))
        except json.JSONDecodeError:
            self.send_error(400, "Invalid JSON")
            return

        try:
            userconfig.save_config_for_user(username, new_config)
        except ValueError as e:
            self.send_error(400, str(e))
            return

        self._serve_bytes(b'{"ok": true}', "application/json")

    def _handle_theme_list(self, username):
        # Scanned each time it is asked (the dashboard asks when Modify is
        # opened), so a theme file dropped in the directory shows up at once
        # and a broken one never does.
        available = themes.load_themes_for(userconfig.user_theme_dir(username))
        saved = userconfig.load_config_for_user(username).get("theme")
        body = {"themes": themes.theme_list(available), "active": themes.normalize_choice(saved, available)}
        self._serve_bytes(json.dumps(body).encode(), "application/json")

    def _handle_theme_css(self, username):
        css = userconfig.load_theme_css_for_user(username)
        if css is None:
            # First visit since themes became files, or a new user: write what
            # their saved choice (or the default) comes to, so it is theirs from now on.
            css = themes.render_css(themes.load_themes_for(userconfig.user_theme_dir(username)), userconfig.load_config_for_user(username).get("theme"))
            if css:
                try:
                    userconfig.save_theme_css_for_user(username, css)
                except (OSError, ValueError):
                    pass
        self._serve_bytes(css.encode(), "text/css; charset=utf-8", headers={"Cache-Control": "no-store"})

    def _handle_theme_choose(self, username):
        length = int(self.headers.get("Content-Length", 0))
        try:
            choice = json.loads(self.rfile.read(min(length, 1024))).get("theme")
        except (json.JSONDecodeError, AttributeError):
            self.send_error(400, "Invalid request")
            return
        available = themes.load_themes_for(userconfig.user_theme_dir(username))
        if choice != themes.SYSTEM and choice not in available:
            self.send_error(400, "No such theme")
            return
        try:
            userconfig.save_theme_css_for_user(username, themes.render_css(available, choice))
            config = userconfig.load_config_for_user(username)
            config["theme"] = choice
            userconfig.save_config_for_user(username, config)
        except (OSError, ValueError) as e:
            self.send_error(500, f"Could not save the theme: {e}")
            return
        self._serve_bytes(json.dumps({"ok": True, "theme": choice}).encode(), "application/json")

    def _handle_provision_app(self, username):
        if not username:
            self.send_error(400, "No authenticated user")
            return

        length = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(length))
            app = body["app"]
        except (json.JSONDecodeError, KeyError):
            self.send_error(400, "Invalid request")
            return

        # The actual provisioning needs root (writes to /etc/systemd,
        # /etc/nginx, etc), this process deliberately isn't root, so the
        # real work happens in authcheck.py, which already is, same
        # privilege-separation shape as the login check itself.
        req = urllib.request.Request(
            identity.AUTHCHECK_BASE + "/provision-app",
            data=json.dumps({"app": app}).encode(),
            headers={"Content-Type": "application/json", **identity.credential_headers(self.headers)},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                result = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            self.send_response(e.code)
            self.send_header("Content-Type", "application/json")
            body = e.read()
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        except urllib.error.URLError as e:
            self.send_error(502, f"Could not reach provisioning helper: {e}")
            return

        # One click, both provisioned AND visible as a launcher button,
        # not two separate steps someone has to know to do. Idempotent:
        # if this app's already got a launcher entry (re-add, double
        # click, whatever), don't duplicate it.
        config = userconfig.load_config_for_user(username)
        config.setdefault("launcher", [])
        if not config["launcher"]:
            config["launcher"].append({"group": "Apps", "links": []})
        config["launcher"][0].setdefault("links", [])

        already_linked = any(
            link.get("url") == result["url_prefix"]
            for group in config["launcher"]
            for link in group.get("links", [])
        )
        if not already_linked:
            config["launcher"][0]["links"].append({
                "title": app,
                "url": result["url_prefix"],
                # Explicit from here on, distinguishes a real
                # DwarvenDash-provisioned instance (backed by a real
                # process, correctly torn down via /deprovision-app)
                # from a free-form bookmark (no backing process at all,
                # a plain config edit either way). Entries from before
                # this field existed have neither, treated as "app" by
                # removal logic since that's the only kind that existed
                # then.
                "type": "app",
            })
            userconfig.save_config_for_user(username, config)

        self._serve_bytes(json.dumps(result).encode(), "application/json")

    def _handle_deprovision_app(self, username):
        """
        Real removal, not cosmetic: forwards to authcheck.py (root) to
        actually stop the process and delete the per-user service
        file, THEN removes the launcher shortcut, in that order, on
        purpose. If the underlying teardown fails, the launcher entry
        stays put, an app still listed on the dashboard is still
        genuinely running, never a stale button pointing at nothing.
        """
        if not username:
            self.send_error(400, "No authenticated user")
            return

        length = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(length))
            app = body["app"]
        except (json.JSONDecodeError, KeyError):
            self.send_error(400, "Invalid request")
            return

        req = urllib.request.Request(
            identity.AUTHCHECK_BASE + "/deprovision-app",
            data=json.dumps({"app": app}).encode(),
            headers={"Content-Type": "application/json", **identity.credential_headers(self.headers)},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                result = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            self.send_response(e.code)
            self.send_header("Content-Type", "application/json")
            body = e.read()
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        except urllib.error.URLError as e:
            self.send_error(502, f"Could not reach provisioning helper: {e}")
            return

        # Only now, after the real teardown succeeded, drop the
        # launcher shortcut. Matches every link whose url points at
        # this app, in case of a future rename/duplicate edge case,
        # not just the first one found.
        config = userconfig.load_config_for_user(username)
        for group in config.get("launcher", []):
            group["links"] = [
                link for link in group.get("links", [])
                if link.get("url") != result.get("url_prefix")
            ]
        userconfig.save_config_for_user(username, config)

        self._serve_bytes(json.dumps(result).encode(), "application/json")

    def _handle_app_icon(self, username):
        """
        The icon of the authenticated user's own running instance of an
        app. The port comes from the port map for THAT user, never from
        the request, so this cannot be pointed at anything else. 204
        means "no icon", which the page answers with a letter tile.
        """
        app = urllib.parse.unquote(self.path[len("/app-icon/"):].split("?")[0])
        port = None
        if username and re.fullmatch(r"[A-Za-z0-9._-]+", app):
            port = appprovision.load_port_map(app).get(username)
        icon = appicon.get_app_icon(app, port) if port else None
        if not icon:
            self.send_response(204)
            self.send_header("Cache-Control", "private, max-age=300")
            self.end_headers()
            return
        data, mime = icon
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, max-age=3600")
        self.end_headers()
        self.wfile.write(data)

    def _handle_add_bookmark(self, username):
        """
        A free-form URL someone wants on their own dashboard, nothing
        backing it, no process, no privilege needed at all: this is
        purely a config edit, authcheck.py (root) is never involved,
        unlike every app-provisioning path above. Kept in their own
        "Bookmarks" group, separate from "Apps", so it's obvious at a
        glance (to a human reading the raw config, and to the removal
        logic) which entries are real provisioned instances and which
        are just links someone typed in. http(s) only: a bookmark
        renders as a plain link on someone's own dashboard, no reason
        to accept a javascript: or data: URL there, cheap to reject,
        real (if minor) upside.
        """
        if not username:
            self.send_error(400, "No authenticated user")
            return

        length = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(length))
            title = body["title"].strip()
            url = body["url"].strip()
        except (json.JSONDecodeError, KeyError, AttributeError):
            self.send_error(400, "Invalid request")
            return

        if not title:
            self._serve_bytes(json.dumps({"error": "Title can't be empty"}).encode(),
                               "application/json", status=400)
            return

        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            self._serve_bytes(
                json.dumps({"error": "URL must start with http:// or https://"}).encode(),
                "application/json", status=400)
            return

        config = userconfig.load_config_for_user(username)
        config.setdefault("launcher", [])
        bookmarks_group = next(
            (g for g in config["launcher"] if g.get("group") == "Bookmarks"), None
        )
        if bookmarks_group is None:
            bookmarks_group = {"group": "Bookmarks", "links": []}
            config["launcher"].append(bookmarks_group)
        bookmarks_group.setdefault("links", [])

        bookmarks_group["links"].append({
            "title": title, "url": url, "type": "bookmark",
        })
        userconfig.save_config_for_user(username, config)

        self._serve_bytes(json.dumps(config).encode(), "application/json")

    def _serve_file(self, relative_path):
        safe_path = os.path.normpath(os.path.join(STATIC_DIR, relative_path))
        if safe_path != STATIC_DIR and not safe_path.startswith(STATIC_DIR + os.sep):
            self.send_error(403, "Forbidden")
            return
        if not os.path.isfile(safe_path):
            self.send_error(404, "Not found")
            return
        ext = os.path.splitext(safe_path)[1]
        mime = MIME_TYPES.get(ext, "application/octet-stream")
        with open(safe_path, "rb") as f:
            # Revalidated on every load: a page after an update never runs a stale script.
            self._serve_bytes(f.read(), mime, headers={"Cache-Control": "no-cache"})

    def _serve_bytes(self, data, mime, status=200, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _handle_sse(self, username):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        try:
            while True:
                config = userconfig.load_config_for_user(username)
                snapshot = build_snapshot(config, username)
                payload = f"data: {json.dumps(snapshot)}\n\n"
                self.wfile.write(payload.encode())
                self.wfile.flush()
                time.sleep(SAMPLE_INTERVAL_SECONDS)
        except (BrokenPipeError, ConnectionResetError):
            # Tab closed or navigated away, not an error worth logging.
            pass


def main():
    host = os.environ.get("DWARVENDASH_HOST", "127.0.0.1")
    port = int(os.environ.get("DWARVENDASH_PORT", "8090"))
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"DwarvenDash serving on {host}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        httpd.shutdown()


if __name__ == "__main__":
    main()
