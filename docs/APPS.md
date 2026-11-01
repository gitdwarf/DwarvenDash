# Apps and administration

Everything an admin does with apps and leftovers: registering apps, provisioning on someone's behalf, removing apps, and cleanup. Users add and remove their own instances from the dashboard, see [USING.md](USING.md).

## Adding apps (qBittorrent, Jackett, anything else)

Each user gets their own instance, Swizzin-style, but without Swizzin's
lock-in. Two separate steps, deliberately not one: an admin makes an
app *available*, once, ever; each person who wants it adds their own
instance themselves, whenever they want, no admin involved at that
point.

Removing an instance stops everything it started, not just the first
process. Many apps start through a wrapper script (Jackett's launcher is
one) that runs the real program as a child, so stopping only the wrapper
would leave the program running. Both the generated start-up file and the
removal step stop the whole tree of processes, and removal also does it
for start-up files written by older versions.

Security note: DwarvenDash gives each instance a private port and puts the
login in front of it through nginx. Two things follow from that, and both
were measured.

- It does not control which network interface the app listens on. An app
  that listens on every interface can be reached directly on its port,
  around the login. Where the app allows it, bind it to `127.0.0.1`, or
  block the dynamic port range (49152 to 65535) from outside with a
  firewall.
- Even bound to `127.0.0.1`, an instance's port can be reached by any
  account on the same machine, whether or not it is in the `dwarvendash`
  group. The separation between users is enforced by nginx for everyone
  who comes through it, not against other local accounts. An app that
  trusts a proxy header for who the user is (see below) can be told by such
  an account who they are. Where that matters, restrict loopback traffic to
  the instance's port by user, for example with the firewall's owner match
  (`iptables -m owner --uid-owner`), or leave header-trusting apps out.

## What works behind DwarvenDash

Measured against real apps behind real nginx (a CalDAV calendar server,
a WebSocket app, an app that returns 401, wrapper-launched and Node and
Python servers), not assumed.

- **Per-user data folders.** Some apps default to a system-wide data folder
  a user cannot write (Radicale wants `/var/lib/radicale`). Put
  `{home}` in the registered start command and each user's instance gets
  their own, for example
  `--exec-template '/usr/local/bin/radicale --server-hosts 127.0.0.1:{port} --storage-filesystem-folder={home}/.local/share/radicale'`.
  It is filled in with the real home directory when the instance is made.
- **WebSockets** work. **Large uploads** work: nginx's 1 MB default does not
  apply to apps (each app sets its own limit) and uploads are streamed.
- **Under a path prefix.** Apps are served at `/<app>/`. How an app learns
  that is a property of the app, so it is chosen when the app is registered,
  with `--prefix-mode`, and never guessed:
  - `strip` (the default when no `--prefix-mode` is given and no running copy
    can be asked): the prefix is removed before the request reaches
    the app and its redirects are put back under it. For apps that know
    nothing about where they are served, and use relative links
    (qBittorrent, Jackett, Syncthing, the Transmission web UI).
  - `keep`: the prefix stays on the request and redirects are left alone. For
    an app you have told its own base URL: Jupyter's `base_url`, and the same
    kind of setting in Sonarr (`UrlBase`), Jellyfin (`BaseUrl`) and
    code-server. Stripped, Jupyter answered 404 on its own home page.
  - `script-name`: the prefix is removed, the app is told the mount point in
    `X-Script-Name` and `X-Forwarded-Prefix`, and it writes its own prefixed
    links and redirects, which are left alone (rewriting them would prefix
    twice). For Radicale and other apps that follow the SCRIPT_NAME
    convention, and for an app whose own config can be told its path
    (DokuWiki's `basedir`). Radicale's web UI otherwise asked for `/alice/`
    outside the prefix.

  - `own-port`: for an app that insists on living at the root of a site and has
    no setting for its path (Memos, Home Assistant, Baikal). It gets a port of
    its own, `--public-port N` (1024 to 65535), served by a server block behind the same
    sign-in wall, and `/<app>/` on the main site redirects there. The app sees
    the request exactly as the browser sent it, nothing stripped or rewritten.
    A session cookie works on every port (cookies ignore ports), and the login
    form is served on the port too, so signing in there works. Needs the port
    open in the firewall, uses the same certificate as the main site, and the
    link in the launcher still goes through `/<app>/`. Measured with Memos 0.31:
    page, API calls, first-run setup, creating a memo and reloading all work;
    no credentials gets 401, a wrong one 401 and a line in the fail2ban log, a
    user without an instance 403.

  Not sure which one an app needs? Ask it, see "Probe" below.
- **Who the user is.** A browser signs in on the `/login` form and carries a
  session cookie. The cookie is removed from the request before an app sees
  it. If someone signed in with HTTP Basic instead (a script, a CalDAV
  client), the `Authorization` header is the system password and is removed
  too, so an app never sees it. The verified user name is sent in
  `X-Remote-User` and `X-Forwarded-User`, replacing any copy a client
  sends. An app that can be told to trust a proxy for identity can use it:
  Radicale with `--auth-type=http_x_remote_user` was measured working, two
  users with separate calendars and each refused on the other's. An app
  with its own login screen just keeps using it.
- **Apps that send their own `Authorization` header** (bearer tokens in many
  single-page apps, Jellyfin's web client, apps that use HTTP Basic
  themselves) work after a cookie login, because the header is the app's
  and is passed through untouched. Measured with a stand-in app that echoes
  what it receives: a bearer token and other cookies arrive, the DwarvenDash
  session cookie does not. Not yet run against Jellyfin itself. Two edges:
  a non-browser client that signs in with HTTP Basic cannot also use an app
  that wants Basic (the one header cannot say both), and once a session has
  ended, an open page of such an app is refused until it is reloaded and
  signed in again. That refusal is quiet: a browser (anything that sends
  `Sec-Fetch-Mode`, which browsers do over HTTPS and to localhost but not over
  plain HTTP to an address or a name) proves who it is by the cookie alone, so its
  `Authorization` header is never tried as a system password and never
  counts toward a fail2ban ban. Measured: sixteen polls from an open page
  after its session ended, none logged.

Some apps generate their own redirect Location headers from the Host
header they were given rather than their own bind address (Jackett
does this, confirmed against its real released binary). That's correct
reverse-proxy-aware behavior on their part, but it comes back with no
idea it's being served under a subpath, since the prefix is already
stripped before the request reaches them. Handled automatically for
every app, not just Jackett: the generated nginx location includes a
`proxy_redirect` that puts the app's own prefix back on any redirect
the backend sends, whether it's a full absolute URL or a bare
root-relative path. That applies to `strip` mode only: `keep` and
`script-name` leave redirects alone (the app writes its own prefixed
ones), and `own-port` has no prefix to put back, only a redirect from
`/<app>/` to the app's port. Nothing to configure.

One executable for all of this, `install.sh`, same one you already ran
to set up the dashboard itself. `sudo ./install.sh --help` lists the
commands, and `python3 tools/dwarven-provision.py --help` lists every flag.

**Admin, once per app, registers it for the group.** Requires a real,
pre-existing service file for the app first (`qbittorrent-nox.service`,
say), doesn't need to be active, just needs to exist. On systemd its
`ExecStart=` is read. On sysvinit the file (`/etc/rc.d/rc.<app>`,
`/etc/rc.d/<app>` or `/etc/init.d/<app>`) must exist but is not parsed, so
give `--exec-template` too. A missing service file aborts even with
`--exec-template`, which only replaces the command when the unit has no usable
`ExecStart=` line. That single
requirement does three things at once: it's the actual proof this is
meant to run headless as a background service at all (nobody ships a
systemd unit for a GUI-only program, `qbittorrent-nox` having one,
`qbittorrent`, the desktop build, never would), it's usually where the
port and exec command can be read straight from, and reading it lets
the binary's existence be verified right now rather than failing
confusingly for whoever's unlucky enough to try adding it first.

```bash
sudo ./install.sh register --app qbittorrent-nox
```

If the existing unit's `ExecStart=` has an explicit port in it
(`--webui-port=8099`, say), the port and per-user command template get
derived automatically, nothing else to type. Plenty of real-world units
don't put the port on the command line at all (qBittorrent commonly
keeps it in its own config file instead), in which case the tool checks
the binary's own `--help` for anything port-shaped. If there's exactly
one candidate, that's not really ambiguous, so it just uses it and
registers the app, no further input needed at all (the flag is only
guessed this way when the app is not yet registered and the port cannot be
derived from the unit):

```
$ sudo ./install.sh register --app some-app

'/usr/bin/some-app --help' mentioned exactly one port-shaped flag, used it,
no need to type it back: '/usr/bin/some-app --listen-port={port}'
(base_port_seed 51234 is only ever a hash seed, its exact value doesn't matter, see the code if curious why)
If that's the wrong flag for this app: sudo ./install.sh unregister --app
some-app, then re-register with --port-flag naming the right one explicitly (see the code if curious why).
Registered: ...
```

qBittorrent itself actually has two port-shaped flags (`--webui-port`
and an unrelated `--torrenting-port`), but that's not really ambiguous
either, once you look at it right: only one of them mentions "web", "http"
or "www" in its flag name or description (exactly one candidate must), which
is the actual convention self-hosted daemons use to mark "the port a browser reaches" apart from
everything else, so it gets used automatically too:

```
$ sudo ./install.sh register --app qbittorrent-nox

'/usr/bin/qbittorrent-nox --help' mentioned more than one port-shaped
flag ('--torrenting-port' too), but '--webui-port' is the one that
actually looks web-facing, used that one:
'/usr/bin/qbittorrent-nox --webui-port={port}'
(base_port_seed 51234 is only ever a hash seed, its exact value doesn't matter, see the code if curious why)
If that's the wrong flag for this app: sudo ./install.sh unregister --app
qbittorrent-nox, then re-register with --port-flag naming the right one explicitly (see the code if curious why).
Registered: ...
```

The line that's still never crossed: if TWO candidates both look
web-facing (an app with, say, a main WebUI port and a separate admin
WebUI port), that's a genuine decision again, not something to guess
at, and you'll get the same full-command-per-candidate listing as
always:

```
$ sudo ./install.sh register --app some-app

Checked '/usr/bin/some-app --help', it mentions:

  --web-port  (Set the main web port)
  --admin-web-port  (Set the admin web port)

More than one looks port-shaped, only you know which one
actually reaches the WebUI, not something safe to guess
between. Whichever one's actually right, copy that ONE full
line, not just the flag name on its own:

  sudo ./install.sh register --app some-app \
    --base-port-seed 61211 --port-flag='--web-port={port}'  # Set the main web port

  sudo ./install.sh register --app some-app \
    --base-port-seed 61211 --port-flag='--admin-web-port={port}'  # Set the admin web port
```

With zero candidates at all (the binary's `--help` doesn't mention
anything port-shaped, times out, or doesn't exist), it says so plainly
and asks for the flag directly, still without making you retype the
binary path.

Give it as `--port-flag='--webui-port={port}'`, with the `=` and not a
space: the value starts with `--` too, and a space-separated form is
ambiguous with a second flag.

Registration flags (`--base-port-seed`, `--url-prefix`, `--exec-template`,
`--port-flag`, `--prefix-mode`) are only needed when the app is not
registered yet and the port cannot be derived. Passing any of them for an app
that is already registered replaces its stored policy.

Only if the port genuinely can't just be appended to the end of the
existing command (needs to go in the middle somewhere, or no usable
unit has no usable `ExecStart=` line) is the whole thing overridden instead:

```bash
sudo ./install.sh register --app qbittorrent-nox \
  --base-port-seed 8080 --url-prefix /qbittorrent/ \
  --exec-template '/usr/bin/qbittorrent-nox --webui-port={port}'
```

Nobody gets provisioned an instance by this, it just adds the app to
the group's catalog. Every current and future member of the
`dwarvendash` group can now see it as available to add, straight from
their own dashboard, no further admin action ever needed for anyone.

If the app you're registering already has an old, single, system-wide
instance running from before you started using DwarvenDash for it,
registration notices it (systemd and sysvinit) and offers to stop and disable it:

```
That original service is currently running and enabled at boot as a single,
shared, system-wide instance. Once registered, every real instance
goes through DwarvenDash instead, one per user, this old one becomes
redundant, not something DwarvenDash needs or uses.

Stop and disable it now? [y/N]:
```

`--stop-existing` answers yes without asking (also covered by `--yes`).
With no terminal and neither flag, the old service is left alone and the
command to stop it is printed. Never touches anything else, no per-user instance, nothing you've
already registered elsewhere.

How it decides, on each init system:

- **systemd:** `systemctl is-active` and `is-enabled` on the original
  unit, and `systemctl disable --now` to retire it.
- **sysvinit (Slackware and friends):** "enabled at boot" means the
  script is executable and something at boot names it, a non-comment
  line in `rc.local`, `rc.M`, `rc.S` or `/etc/rc.local`, or an
  `S<NN><name>` link in a runlevel directory. Executable alone is not
  enough, a custom `rc.<app>` nothing mentions never starts at boot.
  DwarvenDash's own `rc.dwarvendash-<app>-<user>` lines in `rc.local`
  are not mistaken for the original. "Currently running" is only
  reported for scripts that declare a `status` handler, because
  running an unknown script with an argument it does not understand
  can start the service instead of reporting on it. A script with no
  `status` handler is still offered for stopping whenever it is
  enabled at boot. Retiring it runs `<script> stop` and then removes
  the executable bit, the usual Slackware way to disable an rc script
  (undo with `chmod +x`). Lines in `rc.local` that still name it are
  listed, not edited, those are your files.

**User, whenever they want it, adds their own instance:**

Shows up automatically in the dashboard's "available to add" list, one
click provisions and starts their own private instance and adds it as
a launcher button, in one action. Under the hood that's a POST to
`/provision-app`, brokered through `authcheck.py` (the only piece of
this that's root, same reasoning as the login check itself, the actual
provisioning writes to `/etc/systemd`, `/etc/nginx`, places an
unprivileged process can't touch).

Each user's instance gets a deterministic, IANA-safe private port,
unique to that (app, user) pair, its own init artifact for whichever
init system is actually running (systemd unit or sysvinit rc script,
the sysvinit rc script detached with `setsid`, the systemd unit
`Type=exec` with `Restart=on-failure`), and its own nginx routing, reaching nobody else's
data, nobody else reaching theirs.

Also self-service from the dashboard directly: the Modify button
lets anyone remove their own instance too, whenever they
want. Real removal, not cosmetic, same teardown as below, just scoped
to one person instead of the whole app.

**Admin can still provision directly for someone too**, skipping the
self-service step, useful for setting things up on someone's behalf:

```bash
sudo ./install.sh provision --app qbittorrent-nox --user <username> --uid <uid>
```

This starts the instance but does not add a launcher button to the user's
dashboard. (`--base-port-seed`/`--url-prefix`/`--exec-template` only need
repeating if the app isn't already registered, otherwise the stored policy is
reused automatically.)

**Admin can remove an app from the catalog entirely**, when nobody
should be able to add it anymore. Real teardown, not a catalog edit:
stops and removes every current user's instance first (same as each of
them clicking remove themselves), also removes the app's launcher button
(any link whose url equals the app's url prefix) from each affected user's
config, then the shared nginx routing and the catalog record itself.

```bash
sudo ./install.sh unregister --app qbittorrent-nox
```

Asks for confirmation (type the app name back) unless `--yes` is given.
Refuses to guess rather than silently doing something destructive if
there's no terminal to ask in.

Base templates have zero app-specific assumptions baked in, nothing to
strip out or edit before adding your own.

## Cleanup (users and apps that have gone away)

Removing someone from the `dwarvendash` group, deleting their account,
uninstalling an app, or removing it from DwarvenDash does not by itself
stop their instances or remove their files. Cleanup does:

```
sudo ./install.sh cleanup          # shows what it found, asks first
sudo ./install.sh cleanup --yes    # no question
```

With no terminal and no `--yes` it only prints the plan and exits 2
without changing anything, so it doubles as a dry run. A second run
right after finds nothing.

What it looks for and does:

- **Instances of users who are gone.** The account was deleted, or is
  no longer in the group. Each instance is stopped, its init script
  (or systemd unit), its `rc.local` entry and pidfile are removed, and
  its port is freed. This uses the same teardown as the dashboard's
  remove button.
- **Apps that are gone.** An app with routing or instances but no
  policy (it was removed from DwarvenDash, or removal was
  interrupted), or a registered app whose executable no longer exists
  on the system (it was uninstalled). Removed completely, the same as
  `unregister`: every user's instance, the nginx routing, the port map
  and the policy.
- **Generated launcher files nothing backs.** Every systemd unit or
  rc script DwarvenDash generated for a user (recognised by its
  "DwarvenDash-managed APP for USER" header, so DwarvenDash's own
  service files are never matched) that has no port map entry behind
  it, from an interrupted removal or a lost port map. Stopped, deleted,
  and its `rc.local` entry and pidfile removed.
- **The group ACL of users who left the group.** The traverse access
  DwarvenDash granted on their home and `~/.config` is revoked. If
  they are added back, their next login grants it again.
- **Launcher buttons that point at nothing.** Only entries DwarvenDash
  itself created (typed `app`). Bookmarks and links with no type are
  never touched.

It never deletes a home directory, a config file or a bookmark, and
never touches an instance belonging to a user who is still in the
group, for an app that still exists.

Things it deliberately does not do: it does not remove a leftover
nginx `map` block that has no matching location file or port map,
since the block's name cannot be turned back into an app name for apps
with hyphens in them. (Launcher files do not have that problem: their
header names the app and user exactly.)

## Apps tested

Each of these was started per user and driven through real nginx and PAM
login (first with HTTP Basic, and again after the cookie login was added: Jupyter,
DokuWiki, Transmission, Syncthing and Radicale's UI all load and work signed in by cookie), for two users, and the web UIs were loaded in a real browser with every
failed request recorded. The registration lines are the ones that worked.

| App | How it was registered | What was checked |
|-----|----------------------|------------------|
| Radicale (calendar) | `--prefix-mode script-name --exec-template '/usr/local/bin/radicale --server-hosts 127.0.0.1:{port} --storage-filesystem-folder={home}/.local/share/radicale --auth-type=http_x_remote_user'` | Web UI signs in (type the system login into its form) and lists calendars; calendar and event created over CalDAV; each user refused on the other's data. |
| Jupyter Notebook | `--prefix-mode keep --exec-template '/usr/local/bin/jupyter-notebook --no-browser --ip=127.0.0.1 --port={port} --ServerApp.token= --ServerApp.password= --ServerApp.base_url=/jupyter/ --ServerApp.root_dir={home}'` | File browser UI; a kernel started over the API and answered over a WebSocket; each user has their own server. |
| DokuWiki (wiki and notes) | `--prefix-mode script-name --exec-template '/path/to/wrapper.sh {port} {home}'`, the wrapper makes a private copy in `{home}`, sets `basedir` and `savedir` in its `local.php` and runs `php -S` | Pages render with every internal link under the prefix; a page edited and saved through the form, stored in that user's own folder, not visible to the other user. |
| Transmission | `--exec-template '/usr/bin/transmission-daemon --foreground --no-auth --allowed 127.0.0.1 --config-dir {home}/.config/transmission-dd --port {port}'` | Web UI loads; the 409 session-id handshake works through the proxy. Its own path is `/transmission/`, so registered as `transmission` it is served at `/transmission/transmission/web/`, which works. |
| Syncthing | `--exec-template '/usr/bin/syncthing serve --no-browser --no-upgrade --home={home}/.config/syncthing-dd --gui-address=127.0.0.1:{port}'` | GUI loads and shows live state; REST with its CSRF token works. It refuses a `Host` that is not an IP or `localhost` ("Host check error"), so on a real domain set `insecureSkipHostcheck` in its GUI settings. |
| WeeWX (weather station) | `--exec-template '/path/to/wrapper.sh {port} {home}'`, the wrapper makes a private station in `{home}` (simulator driver, no hardware), regenerates its report and serves the generated site with `python3 -m http.server`. Default prefix mode (`strip`) | The generated site loads with its styles, scripts and all charts (13 of 13 images), the Day/Week tabs work, sub-pages (`celestial.html`) stay under `/weewx/`, no failed requests. alice and bob each get their own station and data. Needs a first archive record before it has pages, so allow about a minute after the first start. |
| Node-RED (flows and dashboard) | `--prefix-mode keep --exec-template '/path/to/wrapper.sh {port} {home}'`, the wrapper writes a per-user `settings.js` with `httpRoot: "/nodered/"` and `uiHost: "127.0.0.1"`, plus the FlowFuse dashboard | Editor loads and its `/nodered/comms` WebSocket connects, no failed requests. The dashboard's socket.io WebSocket connects and its value updates live. An HTTP-in endpoint receives `X-Remote-User` (alice, bob). Separate instance per user. |
| FreshRSS 1.30.1 (feed reader, PHP) | `--exec-template '/path/to/wrapper.sh {port} {home}'`, the wrapper makes a private SQLite install per user (`--auth-type none`, since DwarvenDash is the login) and runs `php -S` with a per-user data directory. Needs the PHP `gmp` extension. Default prefix mode (`strip`) | Loads under `/freshrss/` with its styles and scripts, no failed requests. Feed refresh could not be tested: FreshRSS refuses local feed addresses and the test machine has no outside network. |
| yarr (feed reader, single binary, 2.9) | `--exec-template '/path/to/wrapper.sh {port} {home}'`, the wrapper runs `yarr -addr 127.0.0.1:{port} -db {home}/yarr-data/yarr.db`. Default prefix mode (`strip`) | Loads at `/yarr/` with no failed requests or page errors. A feed added through its API from the signed-in page, fetched from a local server, shows its two items and opens an article. |
| Baikal (CalDAV and CardDAV, 0.12.1 release zip with `vendor/`) | `--prefix-mode keep --exec-template '/path/to/wrapper.sh {port} {home}'`. The wrapper copies the release tree into `{home}`, symlinks `html/baikal` to `.` so the kept prefix resolves, and runs `php -S` with a one-line prepend file that copies `X-Remote-User` into `REMOTE_USER`. Set `dav_auth_type: Apache` in its `config/baikal.yaml` after the install wizard | The install wizard (settings, database) and the admin login run under `/baikal/` with no failed requests. Baikal works out its own base address from where its script sits, so no `base_uri` is needed. With the Apache auth type a CalDAV client signs in with the system password: principal lookup 207, calendar create 201, event put 201 and listed, another user's calendar refused 403, no or wrong credentials 401, and a forged `X-Remote-User` without credentials 401. A Baikal user must exist with the same name as the system user. |
| Python `http.server`, Node `http-server`, a launcher that runs the real program as a child (Jackett's shape), a WebSocket echo app, an app that returns 401 | positional port, `-p`, `--Port=`, `--port=` | Start as the right user, routing, redirects, stopping the whole tree, WebSockets, 5 MB and 200 MB uploads, no `Authorization` at the app. |

Memos (0.31.0 release binary) cannot be served under `/memos/` (its page asks for `/assets/...` from the
site root, and when the assets are rewritten it navigates itself to `/auth` at the root). Served with
`--prefix-mode own-port --public-port 9441` it works completely.

**Home Assistant** (2026.2.3, installed from pip) cannot be served under `/hass/`: it has no base-path
setting and its pages request `/frontend_latest/...`, `/static/...` and `/api/...` from the site root, so
the page stays blank. On its own port (`--prefix-mode own-port --public-port 9443`, with `http:` set to
`server_host: 127.0.0.1`, `use_x_forwarded_for: true` and `trusted_proxies: [127.0.0.1]` in its
configuration) it works behind the sign-in wall. Measured: signed out is sent to the DwarvenDash login
form on that port; the onboarding page, Home Assistant's own login flow and token request, and a REST call
with its own `Authorization: Bearer` header (passed through; a bad token gets Home Assistant's own 401) all
work; a WebSocket client with the DwarvenDash cookie gets `auth_required`, `auth_ok` and all 8 entities from
`get_states`, and the same WebSocket without the cookie is refused 401. The full frontend loads all its
scripts with no failed request and opens its WebSocket through the port. In this two-core sandbox the
frontend is slow to boot and sometimes still shows "Loading data" after 20 seconds, with and without
DwarvenDash in front (WebSocket opened in 1 of 3 runs through the port and 1 of 3 direct), so that is not
the proxy.

Tried and not testable here: **Etherpad** (the only release on npm, 1.8.14, crashes on this
machine's Node 22 during its own plugin scan, before it listens, so it never reached DwarvenDash),
**Tiny Tiny RSS** and **DAViCal** (packaged in apt but need a database per user, not set up).

qBittorrent and Jackett are confirmed working by David, who runs both
through DwarvenDash day to day (not part of the test-machine runs above). The
Starr apps, Jellyfin and Navidrome are not tested: their downloads are not
reachable from the test machine. Jupyter is the stand-in for the way they are configured: a base URL
set in the app, which is `--prefix-mode keep`.


## Probe: ask an app how it wants to be served

Registering does this for you. `sudo ./install.sh register --app X` with no `--prefix-mode` asks a running copy of the app (its own service on the port in its service file, or `--probe-port N`), uses what it needs (including a free `--public-port` and a base path as the url prefix), and prints what it chose and why. With no running copy it registers `strip` and says how to ask later. Giving `--prefix-mode` skips the question.

```
sudo ./install.sh probe --app memos --probe-port 8081
sudo ./install.sh probe --app yarr --user alice          # an instance DwarvenDash already runs
sudo ./install.sh probe --app nodered --probe-port 1880 --probe-path /nodered/
```

It changes nothing. It asks the running app, over HTTP on 127.0.0.1, the questions that separated the apps that
worked under a prefix from the ones that did not, and prints the prefix mode and the registration to use
(`Register with: dwarven-provision.py --app X <flag> --exec-template '...'
--register-only`; you supply the exec-template; `strip` shows "(default, no
--prefix-mode needed)", `keep` adds "tell the app its base URL is /X/",
`own-port` adds a firewall line):

- What do the page, its scripts and stylesheets, and its redirects point at? Links that start with `/` ignore a
  prefix. Relative ones follow it. A clicked link on its own does not decide anything.
- Told its mount point in `X-Script-Name`, does it write prefixed links? (`script-name`)
- Does it already live under a base path of its own, at `/` or at `--probe-path`? (`keep`, with the `--url-prefix` to use)
- Otherwise `own-port`, with the first free port from 9441 to 9499. A page
  with relative links that still requests three or more scripts or
  stylesheets by root path also becomes `own-port`.

It also warns about habits that bite later: the app answering on a public address as well as 127.0.0.1 (anyone
who reaches it skips the sign-in wall), refusing an unknown Host header, asking for its own HTTP login, and setting a
cookie with a generic name that another app on the site may share. It reads the HTML and the first ten scripts and
stylesheets only, so a link a script builds at run time is invisible to it: "strip" is a strong hint, so open the
app once through DwarvenDash to confirm.

Run against the apps in this document it agreed with what was measured by hand for yarr (strip), Memos (own-port),
Radicale (script-name), Jupyter (keep, base path `/jupyter/`), Node-RED (keep when probed at `/nodered/`, and it says
to probe there when `/` shows nothing), Syncthing and WeeWX (strip). For Baikal and Transmission it chose differently
from the registration used here (own-port instead of the symlink workaround, keep instead of strip), and both work. The Baikal row above is
the keep and symlink registration; the probe's own-port choice is the one the `own-port` list names.
