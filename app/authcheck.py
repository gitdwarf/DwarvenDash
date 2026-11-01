#!/usr/bin/env python3
"""
DwarvenDash auth-check helper.

Runs as root, on purpose: unix_chkpwd refuses to verify anyone's password
except the caller's own unless the caller is root. This process exists
solely to hold that one privilege in as small and isolated a place as
possible, nginx itself stays unprivileged.

Only ever reachable on 127.0.0.1, never exposed to the internet directly.

Reachable on loopback does not mean trusted: any account on the machine can
connect to it. So every request, the provisioning ones included, proves who it
is on behalf of, and the username in a request body is never believed. There
are two proofs, and this is the one place that tells them apart:

  a session cookie, handed out by the login form (POST /login) and ended by
    logout, see session.py. This is what a browser uses.
  the user's own credentials in an Authorization: Basic header, checked by
    PAM. This is what scripts, CalDAV clients and old browsers use.

A valid cookie wins, and then the Authorization header is none of our
business: it belongs to the app being used, which may keep its own token in
it. The answer says which proof was used (X-Auth-Method) so nginx knows
whether the header may be passed on or must be removed.
"""

import base64
import http.server
import json
import os
import pwd
import threading
import urllib.parse

import appprovision
import loginpage
import session
import userprovision

REQUIRED_GROUP = "dwarvendash"
PAM_SERVICE = "dwarvendash"
MAX_FORM_BYTES = 4096

SESSIONS = session.SessionStore()
_provision_lock = threading.Lock()  # the server is threaded, first-time setup of a folder must not run twice at once


def password_ok(username, password):
    """The one place a password is handed to PAM. Imported late so the rest of this file loads, and is tested, without it."""
    import pam
    return pam.pam().authenticate(username, password, service=PAM_SERVICE)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass  # quiet, this only ever talks to nginx internally

    def _json_response(self, status, payload):
        self._send(status, json.dumps(payload).encode(), "application/json")

    def _authorize(self, username, app):
        """
        Shared gate for both provision and deprovision: same group
        check, same "is this even a registered app" check. One place,
        not two copies drifting apart over time.
        Returns (policy, None) on success, (None, (status, payload)) on
        failure, caller just does `if err: self._json_response(*err)`.
        """
        if not userprovision.user_in_group(username, REQUIRED_GROUP):
            return None, (403, {"error": "not authorized"})
        policy = appprovision.get_app_policy(app)
        if not policy:
            return None, (404, {"error": f"'{app}' is not a registered app"})
        return policy, None

    def _read_app(self):
        length = int(self.headers.get("Content-Length", 0))
        try:
            return json.loads(self.rfile.read(length))["app"]
        except (ValueError, KeyError, TypeError):
            return None

    def do_POST(self):
        if self.path == "/provision-app":
            self._handle_provision_app()
        elif self.path == "/deprovision-app":
            self._handle_deprovision_app()
        elif self.path == "/login":
            self._handle_login_submit()
        elif self.path == "/logout":
            self._handle_logout()
        else:
            self._send(404)

    def _handle_provision_app(self):
        # Acts for the user the credentials prove, nobody else. Any username
        # in the body is ignored, it is not something to believe.
        username = self._authenticate()
        if username is None:
            self._json_response(401, {"error": "not authenticated"})
            return
        app = self._read_app()
        if app is None:
            self._json_response(400, {"error": "invalid request"})
            return

        policy, err = self._authorize(username, app)
        if err:
            self._json_response(*err)
            return

        try:
            pw = pwd.getpwnam(username)
        except KeyError:
            self._json_response(404, {"error": "unknown user"})
            return

        result = appprovision.provision_app_for_user(
            app, policy["base_port_seed"], policy["url_prefix"],
            username, pw.pw_uid, policy["exec_template"],
            start_service=True, prefix_mode=policy.get("prefix_mode", "strip"),
            public_port=policy.get("public_port"),
        )
        self._json_response(200, result)

    def _handle_deprovision_app(self):
        """
        The real removal: stops the actual process, deletes the
        per-user service file, frees the port. Same trust chain and
        same authorization gate as provisioning, this only ever acts
        for the user whose credentials came with the request.
        """
        username = self._authenticate()
        if username is None:
            self._json_response(401, {"error": "not authenticated"})
            return
        app = self._read_app()
        if app is None:
            self._json_response(400, {"error": "invalid request"})
            return

        policy, err = self._authorize(username, app)
        if err:
            self._json_response(*err)
            return

        result = appprovision.deprovision_app_for_user(app, username)
        result["url_prefix"] = policy["url_prefix"]
        self._json_response(200, result)

    # ---- who is calling -------------------------------------------------------

    def _check_password(self, username, password):
        """
        Is this a real, allowed person with the right password? The one
        definition, shared by the Basic header and the login form. On success
        their per-user folders are made ready, which is cheap and idempotent.
        """
        if not username or not userprovision.user_in_group(username, REQUIRED_GROUP):
            return False
        if not password_ok(username, password):
            return False
        with _provision_lock:
            userprovision.ensure_user_provisioned(username)
        return True

    def _from_browser(self):
        """
        True for a request a current browser made (every one sends
        Sec-Fetch-Mode, a script or DAV client does not). A browser proves who
        it is by the session cookie. Its Authorization header belongs to the
        app it is talking to, so it is never tried as a system password: that
        would turn an app's own login into a failed dashboard login, and into a
        fail2ban strike against the person's own address. Claiming to be a
        browser only ever makes this check less willing, so it cannot be used
        to dodge anything.
        """
        return self.headers.get("Sec-Fetch-Mode") is not None

    def _basic_user(self):
        if self._from_browser():
            return None
        auth_header = self.headers.get("Authorization", "")
        if not auth_header.startswith("Basic "):
            return None
        try:
            decoded = base64.b64decode(auth_header[6:]).decode("utf-8")
            username, password = decoded.split(":", 1)
        except Exception:
            return None
        return username if self._check_password(username, password) else None

    def _session_user(self):
        username = SESSIONS.lookup(session.token_from_cookie_header(self.headers.get("Cookie")))
        # Someone taken out of the group, or whose account is gone, is out at
        # once rather than when their session happens to run out.
        if username and userprovision.user_in_group(username, REQUIRED_GROUP):
            return username
        return None

    def _who(self):
        """(username, method) for this request, or (None, None). Cookie first, then Basic (never for a browser)."""
        username = self._session_user()
        if username:
            return username, "cookie"
        username = self._basic_user()
        if username:
            return username, "basic"
        return None, None

    def _authenticate(self):
        """The username this request's credentials prove, or None. Used by both provisioning endpoints."""
        return self._who()[0]

    # ---- plain responses ------------------------------------------------------

    def _send(self, status, body=b"", content_type=None, headers=None):
        self.send_response(status)
        if content_type:
            self.send_header("Content-Type", content_type)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _secure(self):
        return self.headers.get("X-Forwarded-Proto") == "https"

    def _login_page(self, next_path, failed=False):
        headers = dict(loginpage.SECURITY_HEADERS)
        self._send(401 if failed else 200, loginpage.render(next_path, failed, self.headers.get("Accept-Language", "")), "text/html; charset=utf-8", headers)

    @staticmethod
    def _next_from_path(path):
        """
        Where the person was going, from /login?next=... as nginx wrote it. It
        is everything after "next=", because the target has its own ? and &
        and nginx does not encode them. Taken as written, not decoded, so the
        redirect lands exactly where the request was. Never trusted: safe_next.
        """
        _, _, query = path.partition("?")
        if not query.startswith("next="):
            return "/"
        raw = query[len("next="):]
        if not raw.startswith("/"):
            raw = urllib.parse.unquote(raw)
        return session.safe_next(raw)

    # ---- the login form -------------------------------------------------------

    def _handle_login_page(self):
        next_path = self._next_from_path(self.path)
        if self._session_user():
            self._send(303, headers={"Location": next_path})
            return
        self._login_page(next_path)

    def _handle_login_submit(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length > MAX_FORM_BYTES:
            self._send(413)
            return
        form = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8", "replace"), keep_blank_values=True)
        username = (form.get("username") or [""])[0]
        password = (form.get("password") or [""])[0]
        next_path = session.safe_next((form.get("next") or ["/"])[0])

        if not self._check_password(username, password):
            # 401, so the log nginx keeps for fail2ban sees it. One message
            # for every kind of failure, it must not say which part was wrong.
            self._login_page(next_path, failed=True)
            return
        token = SESSIONS.create(username)
        self._send(303, headers={
            "Location": next_path,
            "Set-Cookie": session.set_cookie_header(token, SESSIONS.ttl, self._secure()),
            "Cache-Control": "no-store",
        })

    def _handle_logout(self):
        SESSIONS.revoke(session.token_from_cookie_header(self.headers.get("Cookie")))
        self._send(303, headers={"Location": "/login", "Set-Cookie": session.clear_cookie_header(self._secure())})

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/login":
            self._handle_login_page()
            return
        if path != "/check":
            self._send(404)
            return

        username, method = self._who()
        if username:
            self._send(200, headers={"X-Authenticated-User": username, "X-Auth-Method": method})
        else:
            self._send(401)


def main():
    if os.geteuid() != 0:
        raise SystemExit("This must run as root, see the comment at top of the file for why.")
    # Threaded: a failed login makes PAM wait on purpose, and that must not
    # hold up every other request nginx is asking about.
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 8091), Handler)
    server.daemon_threads = True
    server.serve_forever()


if __name__ == "__main__":
    main()
