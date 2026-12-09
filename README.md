# DwarvenDash

**A one-page Linux system dashboard and per-user app launcher. Part of the [DwarvenSuite](https://github.com/gitdwarf).**

Live stats on top, your apps below. Stdlib Python, plain nginx, a vanilla JavaScript frontend with no build step, and real system accounts for login.

## Philosophy

- **Real accounts** -- you log in with your system account, in one group. No separate user database to administer
- **Read-only until you say so** -- all editing sits behind one Modify button. Outside it the page has no editing controls at all
- **No build step, few dependencies** -- stdlib Python, plain nginx, vanilla JavaScript. Nothing to compile, bundle or keep updated
- **Self-service, not tickets** -- an admin makes an app available once. Everyone adds their own instance, no admin action per person
- **Repairable by humans at 2am** -- plain files in plain places, every generated launcher file says what made it, and cleanup removes only what DwarvenDash created

## What it does

Install it, add people to a group, and each of them gets a dashboard of their own: live system stats, their own layout and theme, and a launcher for links, bookmarks and private instances of apps like qBittorrent and Jackett.

- **Live stats** -- CPU (composite and per core), memory (RAM and swap), network, disk and load, streamed live
- **Host panels** -- uptime, hostname, OS and kernel, CPU model, CPU frequency, temperatures, fans, battery and GPU load. Each is offered only where the machine can report it, and nothing needs installing except `nvidia-smi` for an NVIDIA card
- **App launcher** -- links, bookmarks and your own instances of apps, each with its own icon
- **Per-user everything** -- each person has their own layout, theme and app instances
- **Works on systemd and sysvinit** -- including Slackware, no domain required
- **Cleanup** -- leftovers of removed users and apps, without ever touching user data

All editing happens behind the **Modify** button at the top right of the title bar, beside **Log out**.

## Screenshots

Panels are freely mixed: any view for any panel, in any theme. A few examples (the names and numbers are from a test machine).

**Strip charts, the default view.** Strip charts for CPU, memory and network, with disk usage as bars.
<img width="1300" height="916" alt="01-strip-default" src="https://github.com/user-attachments/assets/e5d00d46-697f-4b0d-8f34-c65e2526267b" />

**Gauges.** A small gauge per core, with GPU and temperatures.
<img width="1300" height="916" alt="02-gauges" src="https://github.com/user-attachments/assets/586f77d1-0b3f-4c8e-96e2-ddbfd584e03c" />

**Segmented LED rings.** Rings for each core, the GPU, load and CPU frequency.
<img width="1300" height="1562" alt="03-rings" src="https://github.com/user-attachments/assets/3091ce48-fba9-4830-940a-acf1f7bb57b0" />

**Stepped bars.** Signal-style stepped bars per core and for the GPU.
<img width="1300" height="916" alt="04-steps" src="https://github.com/user-attachments/assets/5dd8b3a1-6fcd-4c52-9ecc-5489191a4c8e" />

**Flip clock.** Flip board in its flip clock (numbers) form.
<img width="1300" height="916" alt="05-flip-numbers" src="https://github.com/user-attachments/assets/d8904837-6993-4e05-95c5-05284d0dd96a" />

**Split-flap board.** Flip board in its airport split-flap (numbers and letters) form.
<img width="1300" height="916" alt="06-flip-letters" src="https://github.com/user-attachments/assets/02e3a6e5-e594-4d29-8e67-b3342e84995e" />

**Dot matrix, LCD.** Square-pixel LCD dot matrix.
<img width="1300" height="916" alt="07-dots-lcd" src="https://github.com/user-attachments/assets/bf74358b-e279-46dd-86cd-7c3ec43aadd3" />

**Dot matrix, printer paper.** Round-dot printer paper dot matrix, coloured in cyan, yellow and magenta.
<img width="1300" height="916" alt="08-dots-printer" src="https://github.com/user-attachments/assets/c2b0db78-d57e-40b4-a106-b9197b57e1fe" />

**Dot matrix, no colour.** The LCD dot matrix with Colours turned off.
<img width="1300" height="916" alt="09-dots-mono" src="https://github.com/user-attachments/assets/a0e9d954-a416-41b7-9098-fafdc191dbc1" />

**Big numbers.** The big number view for cores, temperatures and fans.
<img width="1300" height="916" alt="10-numbers" src="https://github.com/user-attachments/assets/37350048-9cde-46ed-a704-fc095585cbc8" />

**Hardware panels.** Temperatures, fans, GPU and cores as bars, with the host panel.
<img width="1300" height="916" alt="11-bars-hardware" src="https://github.com/user-attachments/assets/a2b04ef9-1235-4c36-89c5-841ae2947c52" />

**Forge theme, mixed views.** Different views side by side in the Forge theme.
<img width="1300" height="916" alt="12-forge-mixed" src="https://github.com/user-attachments/assets/510f682d-5a52-43b2-b6e3-17e6292e7d74" />

**Chalk theme, mixed views.** The same idea in the light Chalk theme.
<img width="1300" height="916" alt="13-chalk-mixed" src="https://github.com/user-attachments/assets/c0aa1c82-3479-46e0-afb5-2d8dd88e45ff" />

**Dusk theme, mixed views.** Strip, ring, number, gauge and bars in the Dusk theme.
<img width="1300" height="916" alt="14-dusk-mixed" src="https://github.com/user-attachments/assets/18d2b4b3-7790-4c57-b36a-fdeca5cd6aa6" />

**Column layout.** Sections set in columns, in the Moss theme.
<img width="1300" height="916" alt="15-columns" src="https://github.com/user-attachments/assets/bfad3e73-b9b8-44ac-8ba4-9e420c21cb82" />

**Phone width.** The same dashboard on a narrow screen.

<img width="420" height="1243" alt="16-phone" src="https://github.com/user-attachments/assets/13cb8bfc-c78b-47d6-9094-02a2320bc471" />

## Features

- **Eight views per panel** -- strip chart, bars, a multi-needle gauge, a segmented LED ring, signal-style stepped bars, a flip board (a flip clock for numbers, or an airport split-flap board for numbers and letters), a dot matrix display (square-pixel LCD or round-dot printer paper), or a big number. Colours on the flip board and the dot matrix are the printer's cyan, yellow and magenta
- **Merge or separate** -- parts of a panel (cores, memory and swap, rx and tx, disks) share one display overlaid, or each get their own: a small gauge per core, a chart per series
- **Startup sweep** -- an optional car-dash wake-up: stages for coloured panels, then needles run up, down and to the real values; simultaneous or one panel after another
- **Panel sizes** -- full, half, third or quarter width, on a 12-column grid
- **Capacity readings** -- MEM, DISK and GPU memory: choose % used / free / both, size used / free / both, and the total independently; gauge, strip, bars and number lay them out as name-and-total, picture, reading
- **Colours by level** -- one switch for the whole dashboard: green through amber to red as the value climbs, for every panel that has a ceiling to grade against
- **Layout** -- stack the three sections (panels, apps, bookmarks) or set them in columns, in any order, and show apps and bookmarks as a flow or one per line. Columns fall back to a stack on narrow windows
- **Themes** -- one XML file each (Mithril, Forge, Dusk, Moss, Chalk, Lichen ship with it, gradients allowed, drop in more, see [docs/THEMES.md](docs/THEMES.md)), or System, which follows your OS light or dark setting
- **Title bar** -- the version under the name, this machine's hostname in the middle if you turn it on, Modify and Log out on the right
- **App icons** -- each provisioned app shows its own icon, taken from the app itself
- **Temperature unit** -- Auto, C or F
- **Show lists** -- choose which disks, fans and temperature sensors a panel shows, and rename a sensor the machine labels badly
- **App status** -- optional dots showing whether each of your instances is accepting connections. Off by default, and while off nothing checks whether your apps are up (icon lookups still connect to them). Lamps or text letters, for anyone who cannot tell red from green
- **Bookmarks** -- any `http` or `https` URL, checked on the server
- **Drag to reorder** -- panels and launcher links
- **Per-user config** -- saved in `~/.config/dwarvendash/config.json`, in your own home
- **Careful installer** -- it never overwrites a customised nginx config without asking
- **Versioned** -- `./install.sh version` and `--version` on the provisioning tool

## Installation

    sudo sh install.sh --domain <your.domain.com>     # --domain is optional
    sudo usermod -aG dwarvendash <username>           # anyone in this group can log in

It checks what it needs and tells you what is missing. There is no `--user` flag. The step-by-step and by-hand routes are in [docs/INSTALL.md](docs/INSTALL.md).

## Usage

Open the site and log in with your system account. Click **Modify** to change anything: add, remove, reorder and restyle panels, pick a theme and a layout, add bookmarks, add your own instance of any app an admin has made available. Click **Done** to lock it again. The full tour is in [docs/USING.md](docs/USING.md).

### Admin commands

All through the one script you already ran:

    sudo ./install.sh register --app qbittorrent-nox   # make an app available to the group
    sudo ./install.sh unregister --app qbittorrent-nox # remove it, and everyone's instance
    sudo ./install.sh register --app jupyter --prefix-mode keep --exec-template '...'   # for apps told their own base URL
    sudo ./install.sh provision --app <app> --user <u> --uid <n>
    sudo ./install.sh cleanup                          # leftovers of removed users and apps
    sudo ./install.sh probe --app <app> --probe-port <n>   # ask a running app how it wants to be served
    sudo ./install.sh uninstall                        # remove DwarvenDash completely, asks first
    sudo ./install.sh version
    sudo ./install.sh --help

Registering, provisioning and removal are covered in [docs/APPS.md](docs/APPS.md), including how each app is placed under its `/<app>/` address (`--prefix-mode`), and a list of the apps tested with the commands that worked.

## Apps tested

Each of these was run for real behind DwarvenDash (real nginx, real accounts) and loaded in a browser. The commands and exact measurements are in [docs/APPS.md](docs/APPS.md). The mode is how the app is placed under its address (`--prefix-mode`); `own-port` gives the app a port of its own behind the same sign-in wall, for apps that insist on living at the root of a site.

| App | What it is | Mode | Result |
|-----|-----------|------|--------|
| qBittorrent (nox) | Torrent client | strip | Used daily by the author |
| Jackett | Indexer proxy | strip | Used daily by the author |
| Radicale | Calendar and contacts | script-name | Works, each user's own calendars |
| Baikal 0.12.1 | CalDAV and CardDAV | own-port | Install wizard, admin, CalDAV with the system password |
| DokuWiki | Wiki and notes | script-name | Works, a private wiki each |
| Jupyter Notebook | Notebooks | keep | Works, base URL set in the app |
| Node-RED | Flows and dashboard | keep | Editor, its WebSocket and the dashboard work |
| Transmission | Torrent client | strip | Works |
| Syncthing | File sync | strip | Works |
| WeeWX | Weather station | strip | Pages, charts and tabs work |
| yarr | Feed reader | strip | Works, a feed added and read |
| FreshRSS 1.30.1 | Feed reader | strip | Loads clean; feed refresh not tested offline |
| Memos 0.31 | Notes | own-port | Works completely (it cannot run under a prefix) |
| Home Assistant 2026.2.3 | Home automation | own-port | Sign-in, onboarding, bearer API and WebSocket work; the browser frontend boots slowly on the test machine |

Not tested: Jellyfin, the Starr apps (Sonarr, Radarr and friends) and Navidrome, which are not reachable from the test machine (Jupyter stands in for the way they are configured); Etherpad (the one release available crashes on the test machine's Node), Tiny Tiny RSS and DAViCal (need a database per user). The proxy behaviours (WebSockets, large uploads, stopping a whole process tree, an app that answers 401) were also tested with small stand-in apps. Firefox: the dashboard, the app launcher and the proxied apps work in it (the author uses Firefox daily). Safari has not been run.

Not sure what a new app needs? `sudo ./install.sh register --app NAME` asks a running copy, and `sudo ./install.sh probe` can ask any running app.

## Security model

- Login is PAM against real system accounts, and only members of the `dwarvendash` group get in. A browser signs in on a form at `/login` and gets a session cookie (HttpOnly, SameSite=Lax, Secure over HTTPS, 24 hours by default, ended on the server by Log out). Scripts, CalDAV clients and old browsers can still send HTTP Basic credentials.
- The dashboard server believes credentials, not headers: it checks each request's cookie or login with the helper, so another account on the same machine cannot pose as you by writing a header at its port.
- Each user's layout, theme and app instances are separate from other users'. Settings live in the user's own home directory, and nginx sends each login to that user's own instances. Tested end to end with real nginx and PAM, including a local account attacking the dashboard's own ports directly.
- Apps never receive the login. The session cookie is removed from what an app sees, after a Basic login the `Authorization` header (the system password) is removed too, and the verified user name is passed in `X-Remote-User` and `X-Forwarded-User` for apps that can trust a proxy. After a cookie login an app's own `Authorization` header (a bearer token, its own Basic) passes through untouched.
- Each instance runs as the user it belongs to, on its own private port, with its own start-up file.

Limits to know about:

- DwarvenDash does not lock out repeated failed logins itself. It writes an exact failed-login log for fail2ban and ships a tested filter and jail in `fail2ban/` (see [docs/INSTALL.md](docs/INSTALL.md)). If the site is reachable from outside, use it.
- A user removed from the group loses a cookie session at once (the helper checks the group on every request), but the dashboard server remembers a good answer for up to 30 seconds, so a page that is already open can keep working that long.
- Sessions are in the login helper's memory, so restarting it (an upgrade, a reboot) signs everyone out. That is deliberate: there is no file of live sessions to protect.
- Browsers send `Sec-Fetch-Mode` only over HTTPS or to localhost, not over plain HTTP to an address or a name (measured with Chromium). Over plain HTTP a page navigation is still recognised, because it asks for `text/html`, and gets the sign-in form. What is lost is the rule that a browser's own `Authorization` header is never tried as a system password: over plain HTTP, if an app that uses HTTP Basic itself has a page open when the session ends, its next requests can be counted as failed logins. Use HTTPS if you run such an app.
- DwarvenDash assigns each instance a private port and puts the login in front of it through nginx, but it does not control which network interface the app itself listens on. An app that listens on every interface can be reached directly on its port, around the login. Where the app allows it, bind it to `127.0.0.1`, or block the dynamic port range (49152 to 65535) from outside with a firewall.
- Even on `127.0.0.1`, an instance's port can be reached by any account on the same machine. The separation is enforced by nginx for everyone who comes through it, not against other local accounts. Details and a firewall answer are in [docs/APPS.md](docs/APPS.md).
- An app that uses HTTP Basic or a bearer token of its own works after a cookie login. If the session ends while a page of such an app is open, its next requests are refused until the page is reloaded and signed in again, but they are never counted as failed logins: a browser's `Authorization` header belongs to the app, so DwarvenDash does not try it as a system password and fail2ban does not see it. See "What works behind DwarvenDash" in [docs/APPS.md](docs/APPS.md).

## Requirements

- Linux with systemd or sysvinit
- nginx
- python3, python-pam and six
- setfacl (the `acl` package)

## Directory layout

```
dwarvendash/
  install.sh                   Installer and admin commands
  app/
    server.py                  The dashboard: stats stream, config, app icons
    config.json                The default config, copied to each user on their first login
    stats.py                   /proc readers, no psutil
    hostinfo.py                Host facts and sensors from /proc and /sys, each optional
    gpu.py                     NVIDIA (nvidia-smi), AMD and Intel (sysfs) GPU load, memory, optional
    authcheck.py               Root-run PAM login helper
    identity.py                Proves who is calling, by credentials
    userconfig.py              Per-user config storage
    userprovision.py           First-login setup of a user's config and ACLs
    appprovision.py            App provisioning core, shared by the CLI and the dashboard
    appprobe.py                Probe: how does a running app want to be served
    appicon.py, appstatus.py   App icons and status dots
    themes.py                  Reads the theme XML files
    loginpage.py, session.py   The sign-in page and the session store
    logo.py, spelling.py       The anvil mark, Authorised or Authorized
    cleanup.py                 Leftovers of removed users and apps
    version.py, VERSION        The one version source
    static/                    Frontend, no build step
      app.js                   Page wiring
      widgets.js               The views
      flip.js                  The flip board: the flip clock and split-flap board
      dots.js                  The dot matrix display
      metrics.js               Snapshot to series, panel config
      layout.js                Layout
      titlebar.js              Title bar hostname sizing
      icons.js, status.js      Launcher icons and status dots
      scale.js, sweep.js       Colours scale, startup sweep
      spelling.js              Colours or Colors by language
      index.html, style.css, favicon.svg
    themes/                    Shared themes, one XML file each (installed to /opt/dwarvendash/themes/; users add their own in ~/.config/dwarvendash/themes/, see docs/THEMES.md)
  nginx/                       HTTP and HTTPS configs, the shared sign-in wall, stock references
  fail2ban/                    Filter and jail for failed logins
  systemd/                     Service files
  pam.d/                       PAM service
  tools/                       dwarven-provision.py (provisioning CLI), nginx-include.py, sensor-probe.sh
  docs/                        INSTALL (admins), USING (users), THEMES, APPS, ARCHITECTURE, DEVELOPMENT, build log
    screenshots/               The images the README shows (kept in the GitHub repository only, not in the release package)
  CHANGELOG.md
  LICENSE
```

More on how the pieces fit, and why, is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Tests

The tests are not part of this repository, since most people never need them. They live in their own repository, [DwarvenDash-TestSuite](https://github.com/gitdwarf/DwarvenDash-TestSuite). Clone it into the source folder as `tests/`, so that it sits next to `app/`:

```
git clone https://github.com/gitdwarf/DwarvenDash-TestSuite.git tests
```

Then:

    sudo python3 tests/run.py            # everything
    sudo python3 tests/run.py layout     # one module

`tests/README.md` inside it lists what each module covers and what it needs (root, because it creates and removes a temporary `ddtest` account, plus Python Playwright and a browser, Chromium by default, Firefox with `DD_BROWSER=firefox`). None of it is needed to install or use the dashboard.

## Part of DwarvenSuite

All tools follow the same philosophy: small, fast, correct, as few dependencies as possible.

## Author

thedwarf -- gitdwarf

## Support / Tip Jar

If you find DwarvenDash useful, you can support the project:

[![Donate via PayPal](https://img.shields.io/badge/Donate-PayPal-blue?logo=paypal)](https://www.paypal.com/paypalme/gitdwarf)

## License

GPL-2.0-or-later: the GNU General Public License, version 2 or (at your option) any later version. See the LICENSE file for details.
