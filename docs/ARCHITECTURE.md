# Architecture

## How it fits together

```
browser -> nginx -> auth_request -> authcheck.py (root, 127.0.0.1:8091, PAM, group `dwarvendash`)
                 |
                 +--> server.py (unprivileged `dwarvendash-svc`, :8090)
                 +--> /<app>/ -> that user's own app instance (private port)
```

- **Login** is a real system account checked through PAM. Only members of the `dwarvendash` group get in.
- **nginx** asks `authcheck.py` about every request (`auth_request` to `/check`). The dashboard does not believe the `X-Authenticated-User` header nginx sends: `identity.py` proves who is calling by asking `authcheck.py` about the request's own cookie or credentials.
- **Per-user config** lives in each user's own `~/.config/dwarvendash/config.json`, created on their first login. A dedicated single-purpose service account, `dwarvendash-svc`, reaches it through additive execute-only POSIX ACLs (`g:dwarvendash:x`) on the home directory and on `~/.config`. `~/.config/dwarvendash` is mode 2770, group `dwarvendash`. Permission bits on the home are never touched. A user may also have a `theme.css` and a `themes/` folder of their own there.
- **Per-user app instances** each get a deterministic private port (IANA 49152-65535) unique to the (app, user) pair, their own init artifact (systemd unit, or sysvinit rc script plus an `rc.local` line and a pidfile) and their own nginx routing: one location file for each app, and a line per user in that app's `ports/<app>.map`.
- **State** on the server: `/etc/dwarvendash/app-policies/<app>.json`, `/etc/dwarvendash/ports/<app>.map`, `/etc/nginx/dwarvendash-apps/<app>.conf`, for an own-port app also `/etc/nginx/dwarvendash-ports/<app>.conf`, the shared sign-in wall `/etc/nginx/dwarvendash-gate.conf`, `/etc/nginx/conf.d/dwarvendash-maps.conf`.
- No domain is required. A catch-all nginx config works by IP alone; a real domain gets a proper vhost and SSL detection.

## Directory layout, and where each piece goes on a real server

```
app/                        -> copy entire contents to /opt/dwarvendash/
  VERSION                      the version, plain semver, one line
  version.py                   reads VERSION, the only place that does
  server.py                    the dashboard itself. GET: /events (the SSE
                                 stats stream), /config.json, /available-apps,
                                 /themes, /theme.css, /version.json,
                                 /app-icon/<app>, the static files. POST:
                                 /config.json, /theme, /add-bookmark, and
                                 /provision-app and /deprovision-app, which
                                 it forwards to authcheck.py
  stats.py                     /proc readers, statvfs and /sys/class/net, no psutil, no deps
  hostinfo.py                  host facts, CPU frequency, temperatures, fans, battery
  gpu.py                       GPU load, memory and temperature: NVIDIA through
                                 nvidia-smi, AMD and Intel (i915) from sysfs; every reader returns
                                 nothing when the machine cannot report it
  themes.py                    reads the theme XML files, builds the CSS variables
  appstatus.py                 the app status dots: is each instance accepting connections
  logo.py                      the anvil mark, one source for the login page,
                                 the title bar and favicon.svg
  spelling.py                  Authorised or Authorized by the browser's language
  userconfig.py                per-user config storage, resolves each
                                 real user's own ~/.config/dwarvendash/
  authcheck.py                 root-run login helper: PAM, the /login form, sessions
                                 (GET /login, /check; POST /login, /logout,
                                 /provision-app, /deprovision-app), see the comment
                                 at the top of the file for why it's root
  session.py                   the in-memory session store, cookie parsing and
                                 attributes, and safe_next (no open redirect)
  loginpage.py                 the sign-in page HTML, no script, strict CSP
  identity.py                  proves who is calling: asks authcheck.py /check about the
                               forwarded cookie or Authorization header (30s success-only
                               cache). The X-Authenticated-User header is never believed.
  userprovision.py             just-in-time provisioning, called by
                                 authcheck.py on every successful login,
                                 sets up a user's config dir + ACLs the
                                 first time they log in, no-op after
  appprovision.py              shared app-provisioning core, used by the
                                 admin CLI, authcheck.py's /provision-app
                                 and cleanup, the logic exists once
  appicon.py                   finds an app's own icon on loopback
  appprobe.py                  asks a running app how it wants to be served
                                 (prefix mode, own port, habits that bite)
  cleanup.py                   scan and apply for leftovers of removed
                                 users and apps
  config.json                  bundled default/template, seeded into each
                                 newly provisioned user's own config
  static/                      HTML/CSS/JS frontend, no build step
    app.js                       page wiring: panels, launcher, themes, title bar
    widgets.js                   the views: strip, bars, gauge, ring, steps, number (flip.js has the flip clock and the split-flap board)
    metrics.js                   snapshot -> series, panel config validation
    flip.js                      the flip board: the flip clock and split-flap board, two looks of one view
    dots.js                      the dot matrix display: the 5 by 7 font, the grid a reading becomes, the LCD and paper painter
    scale.js                     the Colours scale, LED and flap colours
    sweep.js                     the startup sweep
    spelling.js                  Colours or Colors by the browser's language
    icons.js                     launcher link icons
    status.js                    app status dots
    layout.js                    where the three sections sit, and the link list style
    titlebar.js                  sizes the hostname to fill the title bar gap
    index.html, style.css, favicon.svg
  themes/                      the shipped themes, one XML file each
nginx/
  dwarvendash-gate.conf        the sign-in wall, one copy, included by the site
                                 config and by every own-port app server
  dwarvendash-https.conf       used automatically if your EXISTING
                                 nginx config already has real
                                 ssl_certificate/ssl_certificate_key
                                 lines pointing at files that actually
                                 exist, whatever tool put them there
                                 (Certbot, acme.sh, manual certs, or
                                 anything else, no assumptions made
                                 about directory conventions)
  dwarvendash-http.conf         used automatically otherwise, plain
                                 HTTP, SSL was never a requirement to
                                 get running, only if you want it
  stock-default-reference.conf  reference copy of the untouched
                                 Debian/Ubuntu default, used only to
                                 detect whether your existing config
                                 has been customized, never installed
                                 itself
  stock-index-reference.html    same idea, for the default index page
                                 -> whichever's picked goes to
                                   /etc/nginx/sites-available/ (or
                                   conf.d/dwarvendash.conf where there
                                   is no sites-available), replace
                                   every instance of your domain name
                                   first (currently __DOMAIN__, a
                                   sentinel token, not a real-looking
                                   placeholder domain, so it can never
                                   collide with anyone's actual content)

systemd/
  dwarvendash.service          -> /etc/systemd/system/
  dwarvendash-authcheck.service -> /etc/systemd/system/
                                   (only if your system runs systemd; the
                                   sysvinit rc scripts are written by
                                   install.sh, and a per-app one by
                                   SYSVINIT_RC_TEMPLATE in appprovision.py)

pam.d/
  dwarvendash                  -> /etc/pam.d/dwarvendash

tools/
  dwarven-provision.py          the actual register/unregister/provision
                                 logic, wrapped by `install.sh register` /
                                 `unregister` / `provision` so there's one
                                 executable for everything, still directly
                                 callable on its own if you ever need to
  nginx-include.py              adds the conf.d include line to nginx.conf
  sensor-probe.sh               reports what the machine's sensors say, for
                                 working out unlabelled temperatures and fans
fail2ban/                       filter and jail for failed logins
install.sh                      installer and admin commands
LICENSE

(tests are a separate repository, see DEVELOPMENT.md)
docs/                       this documentation
CHANGELOG.md                what changed in each version
```

## Design rules worth keeping

- **Two proofs of identity, one place that tells them apart.** `authcheck.py` accepts a session cookie (the form login, what browsers use) or an `Authorization: Basic` header (scripts, DAV clients, browsers too old to say they are navigating). A valid cookie wins and the `Authorization` header is then left to the app, which may keep its own token in it. A request that carries `Sec-Fetch-Mode` came from a browser, which proves itself by cookie only: its `Authorization` header is not tried as a password (`_from_browser`), and the failed-login map in nginx leaves such requests out of the fail2ban log. Both sides use the same header, and claiming to be a browser only makes the check less willing, so it cannot be used to avoid being counted. `/check` reports which proof was used in `X-Auth-Method`, nginx reads it with `auth_request_set`, and the shared maps in the managed maps file turn that into what an app is sent (`$dd_app_authorization`, `$dd_app_cookie`).
- **A request that is not signed in is answered by who is asking.** nginx's `$dd_deny_kind` map reads `Sec-Fetch-Mode` and `Accept`: a page navigation (`Sec-Fetch-Mode: navigate`, or, with no such header, an `Accept` that asks for `text/html`) is redirected to `/login?next=...`, a script running in a page (any other `Sec-Fetch-Mode`) gets a bare 401 (a native password box over a half-working page is worse than a failed call), and anything else (curl, CalDAV) is offered the Basic challenge. The `Accept` rule exists because browsers send `Sec-Fetch-Mode` only over HTTPS or to localhost, never over plain HTTP to an address or a name; the failed-login map and `_from_browser` still rely on the header, so over plain HTTP an app's own Basic login can count as a failed login.
- **Panels are removed and rebuilt, never hidden.** A strip chart measures its canvas only when built and on window resize, so a hidden chart is stuck at 0x0. Never reintroduce hide/show for panels.
- **One real teardown.** Removing an instance goes through `appprovision.deprovision_app_for_user` and `remove_init_artifact`, from the dashboard, the CLI and cleanup alike.
- **Nothing guesses.** Where a choice is genuinely ambiguous (which port flag, whether to overwrite a customized nginx config), it asks, and with no terminal it takes the safest option.
- **Cleanup never deletes user data.** Only DwarvenDash's own artifacts.

## Lessons built into the design (real bugs, found and fixed)

**A security bug.** The first version of the per-app location template
gated "you haven't been provisioned for this app" with
`if ($app_port = 0) { return 403; }`, which reads as reasonable and is
actually a hole: `return`, `if`, and `rewrite` all execute in nginx's
early rewrite phase, which runs BEFORE the access phase where
`auth_request` lives, and `return` finalizes the response immediately,
skipping every access-phase module entirely, auth wall included.
Tested directly: a request with zero credentials got a clean `200`
through a location built that way. Fixed by never gating with an early
`return` at all, an unmapped port is left to fail naturally at
`proxy_pass` (a real content-phase event, which only happens after
`auth_request` has already correctly run), and `error_page` turns that
failure into a clean message, the same pattern already proven safe for
the auth wall's own 401 response. Verified across all four cases: no
credentials, wrong credentials, valid login without access to that
specific app, and valid login with access, each producing the correct
result with nothing bypassed.

**A process-detachment bug.** Self-service provisioning calls into
`authcheck.py` (root), which spawns the app's rc script as its own
subprocess. The rc script backgrounds the actual app with plain `&`,
which keeps it in the same session as whatever spawned it, so once
that parent process tree gets cleaned up, the "backgrounded" app died
with it, "started": true in the response, dead moments later, not
appearing in `ps` at all. Fixed with `setsid`, confirmed by checking
the running process's actual session ID and parent PID afterward: PPID
`1` (reparented to init), session ID matching its own PID, the correct
signature of a properly detached daemon, immune to its original
parent's lifecycle. Applied the same fix to `install.sh`'s own rc
script templates too, same latent fragility, just not yet triggered
there since those are normally started directly rather than spawned
as a subprocess of another already-running process.

**A duplication bug.** Calling `/provision-app` twice for the same app
(re-add, double click, whatever) appended a second identical launcher
entry, the underlying provisioning itself was already safely
idempotent (same port, same files, nothing duplicated there), but the
launcher-config update wasn't checking before appending. Fixed by
checking for an existing entry with the same URL before adding one.
