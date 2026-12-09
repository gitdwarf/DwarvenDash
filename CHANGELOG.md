# Changelog

Format follows [Keep a Changelog](https://keepachangelog.com/), versions follow
[Semantic Versioning](https://semver.org/). The detailed build log is in
[docs/development-log.md](docs/development-log.md).

## [1.1.1] - 2026-11-27

### Fixed
- The Intel GPU load printed as a long fraction (0.5980267573712%). It is rounded to one decimal at the source, like every other percentage.
- The GPU panel's Memory and Temp switches looked on for a card that cannot report them (an Intel GPU). A part the machine does not report is now dimmed, not lit and not clickable, and Load stays as the one thing on. A saved choice of only Memory or Temp on such a card falls back to showing what exists instead of an empty panel.

## [1.1.0] - 2026-11-26

### Added
- Intel graphics in the GPU panel (the `i915` driver). Load is the share of time since the last reading that the GPU was out of its RC6 sleep state, from `rc6_residency_ms`, which needs no privileges and nothing installed. It is how busy the GPU keeps itself, not engine utilisation (the kernel's performance counters give that and need a privilege the service does not have). Intel cards show load only: an integrated GPU has no memory or sensor of its own. The `xe` driver is not read yet. Measured on an Alder Lake-N laptop: about 2% idle, about 26% with full-screen video and a window being dragged.

## [1.0.4] - 2026-11-26

### Fixed
- Fedora and RHEL leave nginx stopped after installing it, so the installer's reload failed and left you to start it. It now starts nginx (`systemctl restart nginx`, `service nginx restart`, or `rc.nginx restart`) when the reload fails, says so, and, on systemd, tells you that it is not enabled at boot (`systemctl enable nginx`) when that is the case. Uninstall never starts a stopped nginx.

## [1.0.3] - 2026-11-26

### Fixed
- When the installer could not reload nginx it told you to reload it, which cannot work on an nginx that is not running. It now says that is the likely reason and prints how to start it (`systemctl enable --now nginx`), not only how to reload. Superseded by 1.0.4, which starts nginx itself.

## [1.0.2] - 2026-11-26

### Fixed
- Fedora, RHEL, Rocky and Alma: every page was a `500 Internal Server Error`. With SELinux enforcing, nginx may not connect to DwarvenDash's local ports, so its sign-in check to `127.0.0.1:8091` failed with `Permission denied`. The installer now detects an enforcing SELinux with `httpd_can_network_connect` off, explains, and turns it on (`setsebool -P`) after asking, or without asking with the new `--allow-selinux`. With no terminal it changes nothing and prints the command. Uninstall turns it off again only when the installer turned it on.

### Changed
- Uninstall puts back the nginx default site that was there before DwarvenDash, exactly, on Debian and Ubuntu. The installer keeps a copy of the original in `/etc/dwarvendash/original-default` (once, never replaced by a re-run, never our own file). When there is no copy, uninstall writes the plain default site as before. Uninstall now removes the nginx pieces before `/etc/dwarvendash`, which holds that copy.

## [1.0.1] - 2026-11-01

### Docs
- The tests live in their own repository, [DwarvenDash-TestSuite](https://github.com/gitdwarf/DwarvenDash-TestSuite), cloned into the source folder as `tests/`. The README, `docs/DEVELOPMENT.md` and `docs/ARCHITECTURE.md` say so; they described a separate zip download, which was never published.

## [1.0.0] - 2026-11-01

First public release. Functionally complete.

### Tests
- The test suite is its own repository, DwarvenDash-TestSuite, cloned into the source directory as `tests/`, the way DwarvenView does it. The main repository does not carry `tests/`.

### Licence
- GPL-2.0-or-later, with the LICENSE file.

### Other changes
- Tapping a panel no longer makes its row jump. A tap rebuilds the panel's display, and the new display had none of the row's matched text heights until the next reading arrived, so the row shrank by 16px and sprang back (gauges and rings did it too, over a shorter time; the dot matrix showed it most). The rebuild now realigns the row at once.
- The dot matrix has a startup sequence of its own (`dotsSweepFrame`, a pure timetable in dots.js): the LCD goes all dots off, all on, then each plastic overlay (cyan, yellow, magenta, with Colours on) over the lit screen, off, the reading; the printer goes white paper, then on each colour of paper every row printed one at a time to full coverage, white paper, the reading. Without Colours there are no overlays and one plain sheet. The panel still wakes in the usual stages first, and the readings under it are not scaled, because its picture is not a value running up and down.
- Less blank in the text around a dial. The text above and under dials was made the same height across the whole panel, so a lone ring on a second line (the GPU's temperature) was stretched to the memory reading on the line above it, and a label and its reading were pulled apart by the spare height. It is now matched per line of cells, and the spare height is kept at the far edge, so a label sits against its reading. A GPU panel with three rings is a further 58px shorter.
- Less blank above a gauge or ring that has a long reading under it. The dial sat in a grid of two equal outer rows, so both took the height of the taller text and a dial with five lines under it was pushed that far from its own header text (30px here, 77px on your GPU). The rows are now header text, the dial in the band between, under-text; the dial is still centred between the two texts and dials in a row still share one centre line. A GPU panel with three rings is 56px shorter.
- Fixed: text ran out of the panel (MEM and GPU readings like "18.7G used / 4.7G free" past the panel edge, up to 87px, in most views at the narrower sizes). Three causes, each fixed once: a cell was sized from the reading without its " / " and without the indent past its dot (and measured in the wrong font, so it was also too wide in other places); a line had no place to break between two units, so the last ran on (a `<wbr>` after each " / "); and a merged display never counted as a narrow cell, so its table kept two columns. The dial now sits in the middle of the panel between equal rows, with the header text at the top and the under-text at the bottom, so panels in a row keep one centre line however many lines each one's text takes. A new `overflow` test measures every view, merged and separate, at half, third and quarter size.
- Flip and Board are one view, **Flip board**, with a list beside the View list: **Numbers** (the flip clock) or **Letters** (the split-flap board). Saved as `flip` on the panel. A panel saved with the old `board` view falls back to the default view.
- Dot matrix: the LCD's dots are square pixels, the printer's are round. A panel's look list is now one mechanism (`VIEW_STYLES`) shared by the Flip board and the dot matrix.
- New view: Dot matrix (`app/static/dots.js`), the reading in a 5 by 7 dot font with a row of dots under it showing how full the value is. A style list beside the View list chooses LCD or Printer (printer paper with tractor-feed holes). The dots are always black; with Colours on the surface takes the same cyan, yellow and magenta process inks as the Flip board (`flapFace`): coloured paper for Printer, a printed plastic overlay over a neutral glass for LCD. Padding zeros are blank. One display per series like the Flip board; saved as `dots` on the panel.
- On plain HTTP the sign-in form was replaced by the browser's own password box. Browsers send `Sec-Fetch-Mode` only over HTTPS or to localhost (measured with Chromium: none to an IP address), so the deny map saw no header and chose the Basic challenge. It now also reads `Accept`: no `Sec-Fetch-Mode` plus an `Accept` asking for `text/html` is a page navigation and gets the form. curl and DAV clients are unchanged. Tested in a real nginx. Limit, in the README: over plain HTTP the "a browser's Authorization header is never counted" rule cannot apply.
- The installer checks for nginx up front and says so (it was listed as a requirement but not checked).
- Uninstall now puts back a default nginx site that serves the welcome page (the stock reference file is a PHP site, which showed nothing), over HTTPS as well with the same certificate when DwarvenDash was on HTTPS, writes the stock welcome page back if the web root has no index, removes every nginx file named `dwarvendash*` (including the copy it used to keep, and the alongside config and link), and leaves no copy of the DwarvenDash config.
- `install.sh uninstall [--yes]`: takes everyone out of the `dwarvendash` group, runs cleanup (which then removes every instance, ACL and launcher button), removes both services, `/opt/dwarvendash`, `/etc/dwarvendash`, the PAM file and logs, puts the default nginx site back (or removes the conf.d file) and deletes DwarvenDash's nginx files, then deletes the service account and the group. It shows the plan and asks you to type `uninstall`; with no terminal it changes nothing unless `--yes` is given. Home directories and each person's `~/.config/dwarvendash` are never touched. An nginx config you edited that still includes DwarvenDash's files is left alone, together with those files. The whole run is tested against a fake root with stand-in system commands on both init systems; a run on a real machine has not been measured.
- The Firefox scroll jump on editing a panel is reported fixed.
- Editing a panel (a Show list, a different display, size, merge) no longer moves the page. The panel area keeps its height for a second while the panels settle, and the panel being edited is held at the same place on the screen (scrolling or typing by the reader ends the hold). Reported in Firefox as a jump up or down; the first release of this (height held for two frames) was much better, this adds the hold. Not reproducible in Chromium, so the tests check the result there rather than the cause.
- An unlabelled board-chip input is named "Unknown board temp N" ("Unknown board fan N" in FANS) and can be renamed from the Show list; only those can be. The name is kept in the panel's `names` in the user's config, by the original name.
- TEMPS drops a reading of 127C or more (an unwired board-chip input reads exactly that) instead of 150C or more.
- `tools/sensor-probe.sh`: loads the CPU and reports which temperature inputs of a board chip follow it, which stay steady and which read an impossible 127C or more.
- The sign-in page says "Authorised accounts only" ("Authorized" for American browsers) instead of "Your system account." The dashboard's Colours switch is spelled Colors the same way (`app/spelling.py` on the server, `static/spelling.js` in the page).
- TEMPS order: the CPU's cores, the CPU as a whole, the board's sensors, the rest. Chips and sensors are counted numerically (core 10 after core 9, hwmon10 after hwmon9). ITE and Nuvoton Super I/O chips (it8628, nct6798 and the like) are named "Board" rather than their chip number.
- New logo: an anvil with a gauge dial. It takes the theme's colours in the header and on the sign-in page; one geometry in `app/logo.py`, checked by a test against the favicon and both pages.
- LOAD is renamed Backlog (its id is still `load`, saved layouts are untouched). The tooltip says what it adds to CPU: CPU is how busy the cores are now, the backlog is how much work is queued for them, and 1 min against 15 min shows whether it is building or draining.
- The Colours scale, the Ring's LED and the flip board's flaps are worked out from the theme's `up` and `down` colours (new `static/scale.js`); the flaps stay the printer's cyan, yellow and magenta, each a third of the way towards the theme's colour for its band, with ink that is the darker of the theme's page and text colours. Changing theme rebuilds the panels so the dials follow.
- The palette has no upper limit (it was sixteen). docs/THEMES.md is rewritten for the new format, with what is worked out, what is checked and what a theme does not colour.
- New FANS panel: each fan's speed in rpm (against its own top speed when the chip states one, otherwise the fastest seen), named like the temperature sensors, "stopped" at 0 rpm and "fault" when the chip reports one, with the same Show list as DISK and TEMPS. Fans left the HOST list.
- Themes are a palette (first, each colour with a name) and groups, `background`, `texts`, `panels` and `panel-borders` (required) and `controls` (buttons, dropdowns, fields), `up` and `down` (the green and red lamps) (optional), each with a start and an optional end; a colour is hex or the name of a palette colour. The accent, the tracks and whatever optional group is left out are worked out from the rest and the palette (the old eleven colour tags are gone, so a theme in that shape is not offered). Every group is a top to bottom gradient, borders included. The shipped themes are converted.
- One rule for colour: every series in a display takes the next colour of the theme's palette (each metric only says where it starts), so merged DISK needles, TEMPS, cores and the rest can always be told apart. Hiding a disk or sensor does not recolour the others.
- Readings wrap by one rule everywhere (`setReading`): the percentage and the size are separate lines, a line breaks only at " / " ("1.4T used /" then "452.2G free", never inside a figure), a name sits beside its reading when both fit and the reading goes under the name, indented past its dot, when they do not. A cell is never narrower than its longest unbreakable piece, so neighbours no longer run into each other, and a long name is cut with an ellipsis.
- Fixed: readings under a dial or number (long disk names, "1.4T used / 452.2G free") ran out of the panel. They now wrap inside it. Separate bars and strips were also wider than a panel narrower than 240px, and a ring's long name ran past its drawing; both stay inside now.
- DISK and TEMPS have a Show list in Modify mode to hide or show each disk or sensor. The `mountpoints` setting is gone: DISK always reads every mounted disk, so an old config.json carrying a one-disk list no longer limits it.
- TEMPS names sensors in words (CPU, NVMe, Wi-Fi, Ethernet, Chipset, ThinkPad, and Motherboard for acpitz, the firmware's ACPI thermal zone, which is kept) and lists a chip's cores before the sensor that sums them up (the CPU package, Tctl, Tdie).
- NET is graded against the link speed with Colours on when the kernel reports one (new `link_capacity` in stats.py, `link_bytes_per_sec` in the snapshot); with no known speed it stays uncoloured. Temperature unit is Auto (follows the browser locale), C or F. An AMD card's temperature is a row in its GPU panel, not in TEMPS. LOAD is no longer in the default panels (still available).
- install.sh on systems without Debian's `sites-available/` (Slackware and others): the site config goes to `conf.d/dwarvendash.conf`, and `nginx.conf` is checked for an `include conf.d/*.conf;` inside `http` and, on a yes (or `--edit-nginx-conf`), gets one, backed up first and restored if nginx rejects it (new `tools/nginx-include.py`). Before this the nginx step crashed on the missing `sites-available/default`. The reload also tries `service`, `/etc/rc.d/rc.nginx` and `nginx -s reload`, and says so instead of failing when none work.
- install.sh offers to install python-pam and six with pip when they are missing (`--install-deps` to say yes in advance).
- install.sh never ends silently: a command that fails without an explanation now prints "stopped unexpectedly (exit N) after: <the last step>" and how to find the failing command (`sh -x`). Stops the installer chooses and explains go through `stop()` and add nothing.
- Fixed: install.sh stopped silently after "Checking for python-pam" when python-pam was missing (a failing command substitution under `set -e`), so the explanation and the pip commands never printed. It now explains and, with no terminal to ask, cancels clearly.
- ARM: the CPU name now prefers the board ("Raspberry Pi 4 Model B") to the generic core name, and falls back to the device tree's model when /proc/cpuinfo says nothing. Everything else was already architecture independent (it reads /proc and /sys).
- NVIDIA GPUs: a GPU panel with each card's load, memory and temperature, switched on and off with Load, Memory and Temp buttons on the panel (the percentage, size and total choices apply to the memory). Read with `nvidia-smi` (new `app/gpu.py`), shared between open pages for a second, offered only when a card is present. AMD cards are read from the amdgpu sysfs files (tested against a fake tree, not real hardware). Intel is not read, the kernel has no plain file for its load.
- Fixed: TEMPS on a machine with many sensors. A merged gauge had no legend past six sensors and every needle was one colour; separate strips and bars were crushed to nothing (a track of 0 pixels under long sensor names, text printed over text). Rows now flow no narrower than 240px a cell, names shrink before tracks do, and a legend lists every series.
- Colours is one switch for the whole dashboard (Modify options row) instead of a button on each panel. New temperature unit choice.
- Themes: the theme list is a "theme:" dropdown. Parsing forgives whitespace (a byte order mark or blank lines before the XML, padded values, capitals or spaces in a name). Palette colours can carry a name for people editing the file. `python3 themes.py file.xml` says why a theme is not used. THEMES.md no longer asks for a chmod.
- install.sh prints the group reminder as the very last thing, after the app and fail2ban notes, so it cannot scroll away.
- Flip board flaps, with Colours on, are printed-card colours: the printer's cyan, yellow and magenta (never RGB) for the low, middle and high bands, with dark type. With Colours off they stay the plain dark flap.
- Flip board readings are always padded to xxx.x so the cells never jump as a value goes between 0 and 100 (there is no option for it, it only matters to the flip board, and the dot matrix pads the same way and blanks the zeros). The Letters look's flaps turn at 80ms, so a walk to a new character finishes inside one sample.
- Themes: the five hard-coded `<accent-cpu>`, `<accent-mem>`, `<accent-net-rx>`, `<accent-net-tx>` and `<accent-disk>` tags are replaced by one ordered `<palette>` of colours (any number) that displays draw their series in, starting again at the first when they run out. A theme no longer has to know which panels exist. The shipped themes are converted; a theme in the old format has no palette and is not offered. The remove button on a launcher link now uses the theme's `bad` colour.
- New view: Flip board (a flip clock, or an airport split-flap board as its Letters look), built from one flipping cell in the new `static/flip.js`. The clock folds a changed character over; the board clacks it through the alphabet. Readings that change faster than the cells flip skip ahead to the newest one. Swept at startup and reset on tap like the others, instant under reduced motion.
- Steps no longer repeats the reading under the bars and is lower.
- The Ring is capped at the height of the gauge (204px wide, was 260).
- New view: Steps. Ten stepped bars rising like a signal meter, lit to the value, with the reading and name under them. One per series, always separate, swept at startup and reset on tap.
- Panels in a row now line up on a centreline: header text pinned to the top, under-text pinned to the bottom (each the height of the tallest in the row), and every dial, ring, chart or number centred in the space between. Numbers follow the same rule.
- Dials are sized against others of their kind in panels holding the same number of them: a panel with a single ring or gauge fills its width, and the two rings of MEM share theirs.
- The Ring's LED readout takes an old-school pure colour when Colours is on (green, yellow, red by level), and the theme text colour when off. Dials are sized against their own kind only: a lone gauge is no longer shrunk to the size of the rings beside it.
- Gauges and rings in one panel row now share the size of the smallest and the heights of their tables, so they start, centre and end together (Disk's single ring no longer dwarfs Mem's two). The LED readout draws unit letter B as plain text, since a seven-segment B reads as 6.
- New view: Ring. A 30-segment ring that lights round to the value with a seven-segment LED readout in the middle and the measured name under it. One per series, always separate, swept at startup and reset on tap like the others. Every entry in the view menu is now singular for one series and plural for several (Strip/Strips, Bar/Bars, Gauge/Gauges, Ring/Rings, Number/Numbers).
- Strips no longer restart at the left after the startup sweep: the line the sweep drew becomes the history, and the real readings carry on from the right edge.
- Numbers across a panel row now line up (the head over each number and the number itself take the tallest height in the row), and a lone number cell no longer sits a few pixels off. Bars and charts sit in the middle of the room a panel is given instead of the top. Memory's first series is named "physical" (was "physical ram").
- Fixed: a number view with one reading (Composite-CPU, a single disk) was laid out as half a row, so its figure was sized from half the panel and came out tiny. It now fills the panel like the other views.
- Users can add their own themes in `~/.config/dwarvendash/themes/`. They are offered only to that user, a same-named file overrides the shared theme for them, symlinks and invalid files are ignored. Shared themes stay in `/opt/dwarvendash/themes/`.
- New `docs/THEMES.md` (where files go, for users and admins, format, gradients). `docs/USING.md` now points to it.
- Static files are sent with `Cache-Control: no-cache`, so a browser revalidates after an upgrade instead of showing an old script.

### Title bar and themes
- The title bar is now one bar: the name with the version under it on the left, the hostname in the middle (an option in Modify mode, off by default), Modify and Log out on the right. The footer is gone, and Modify is no longer fixed to the screen corner. The modify-mode options (theme, layout, hostname) are in a row of their own beneath.
- Themes are individual XML files in `themes/` (shipped: Mithril, Forge, Moss, Chalk, Lichen). The folder is scanned each time Modify is opened and every file is validated: anything not valid XML, not a `<theme>`, missing a colour, with a value that is not a hex colour, or with a DTD or entity is ignored completely. Choosing a theme writes it as CSS into `~/.config/dwarvendash/theme.css` (a copy that outlives the XML file). The colour blocks are gone from `style.css` and `static/themes.js` is gone. New routes `GET /themes`, `GET /theme.css`, `POST /theme`.

### Panels
- **Merge now means overlaid.** Merged lays every part on one display (cores as needles on one dial, rx and tx as two lines, disks as a layered bar); Separate, the default, gives each part its own: a small gauge per core, a chart per series. This replaces the old sums and averages (rx+tx, average core, ram+swap, all disks, hottest sensor); Composite-CPU still gives the overall figure. Numbers are always separate and have no Merge button.
- Optional startup sweep (Modify mode, off by default): a car-dash wake-up for gauges, bars and numbers, in stages for panels with Colours (blank, header, colour, footer, then up, down, to the real values), simultaneous or sequential, and again for a panel whose view is changed.
- A strip chart starts at the left edge and grows to the right, then scrolls once full; it no longer fills with its first reading and then shows on the right. Strips now take part in the startup sweep (the line draws across the chart).
- Bars: many rows (individual cores) flow across the panel in aligned columns. Merged bars are a stack of one bar per part, names above, bars, readings below (the layered single track is gone).
- The reading table under a gauge, strip or bars sits side by side (core0 | core1 | core2) from three readings up, wrapping when narrow; one or two stay a label and value table.
- Fixed: a lone gauge (the disk) in a third or half panel was squeezed into a share of the width meant for several; cells now share only among as many as there are.
- Panels in one row line their dials up: each top table takes the height of the tallest in the row (an empty one becomes a spacer), so gauges and charts start at the same height.
- Fixed: the startup sweep could be over before the cores existed. The first reading after the server starts has no per-core data, so the sweep planned for nothing; it now waits (a few readings at most) until every swept panel has something to draw, so sequential mode runs each core in turn.
- Long readings in a narrow cell stack under their label and wrap on words instead of a letter to a line.
- Strips use the layout of the bars. Separate is a row per series (name, chart, reading; a block with the name and total above and the reading below for MEM and DISK with sizes shown), merged is a stack of charts with the names above and the readings below. One chart per series, each on its own scale. A strip of a metric that cannot merge (Composite-CPU, LOAD) is unchanged.
- Themes can have gradient backgrounds: `<bg top="#..." bottom="#..."/>` (also `panel-bg`, `input-bg`, `input-bg-hover`, `track-bg`) runs from the top colour to the bottom one, plain colours work as before. New shipped theme Dusk uses it.
- A watchdog opens the live stream again after five silent seconds in a visible page, for the connection that stalls without an error (flaky mobile data).
- Across by panel size: 4 in full, 3 in half, 2 in a third, 1 in a quarter, for separate gauges and strips, the reading tables, many-row bars and numbers. Numbers are fixed-width table cells with borders, so they no longer jump as readings change.
- View menu says Bar when one bar is drawn, Bars when several.
- App status: a **Lamps / Text** choice (text indicators are U for running and D for not running) instead of the red and green lamp, with the full wording on hover. The startup sweep runs the dots off, up, down, off, then the real state.
- Every button, menu, toggle and field now has a hover tip.
- Fixed: a startup sweep could begin after you had already pressed Modify, in the middle of the new panels. Any press or key before it starts now cancels it, and Modify ends a running one first.
- Tapping a status lamp or a panel starts it over: the live stream is reconnected and the display rebuilt from nothing (clears a stuck one), then its startup sequence when the sweep is on. The lamp is a cell of its own after the app's button, lined up down the right in a list, and tapping it never opens the app.
- Sequential startup sweep runs each part of a panel in turn, merged or separate.
- Gauge view reworked: one set of numbers instead of two (the header copy is hidden), a table above the dial (core count for Composite CPU; each series' total for memory and disks) and a table below it with one reading per needle, labels on the left and values on the right.
- MEM and DISK readings are now chosen independently: percentage (used, free, both, none), size (none, used, free, both) and total. Strip, bars and number get the same name-and-total, picture, reading layout once there is more to say (the compact default is unchanged). The strip chart now names each series (physical ram and swap) instead of showing only a merged headline.

### Fixed
- Strip and bar views printed the numbers twice when a panel had readings to show (bold header copy plus the readings); the header copy is now hidden whenever the view already says it, in every view. The big number in the number view sized itself to the whole panel and spilled out of its block for values like 488.3M; it now sizes to its own block.
- Installer: running it again over a DwarvenDash nginx config now asks (overwrite, install alongside, cancel) unless the file is exactly what the install would write. An earlier change had it replace such a file silently, edits and all.
- Gauge zones drew as hairlines instead of a solid coloured strip, and the app status dot had no size so it never showed (their CSS rules were missing). Both are back, and tests now measure what is drawn (stroke width, dot size and colour), not only that the elements exist.
- The hostname in the title bar is bold, uppercase like the brand name, and sized to fill the gap between the brand and the buttons (up to 40px), staying centred on the bar.

### Apps
- New prefix mode `own-port` for apps that insist on living at the root of a site (Memos, Home Assistant, Baikal): the app gets a port of its own behind the same sign-in wall, and `/<app>/` redirects there. `--public-port N` at registration.
- New `install.sh probe` (appprobe.py): asks a running app how it wants to be served and prints the prefix mode and the registration command, with warnings for apps that listen on a public address, refuse unknown Host headers, want their own HTTP login or set generic cookies.
- `install.sh register` with no `--prefix-mode` now asks a running copy of the app (its own service, or `--probe-port`) and registers what it needs, including a free public port and a base path as the url prefix. With nothing running it registers `strip` and says how to probe later.
- The sign-in wall in the nginx config is now one shared file, `/etc/nginx/dwarvendash-gate.conf`, included by the site config and by every own-port server. The installer copies it and replaces a DwarvenDash-written site config (backed up) instead of asking whether it is customised.
- Registering an app again with a changed prefix mode or port now rewrites its nginx files and reloads at once, not when the next person adds the app.
- Baikal, yarr and Home Assistant (on its own port) tested (docs/APPS.md).

### Login
- A sign-in form at `/login` and a session cookie replace the browser's HTTP Basic box. The cookie is HttpOnly, SameSite=Lax, Secure over HTTPS, lasts 24 hours (`DWARVENDASH_SESSION_HOURS`) and is ended on the server by the new Log out link in the footer. Sessions are in the login helper's memory, so restarting it signs everyone out.
- Following an app link while signed out goes to the form and back to that link afterwards (query string included). A script running in a page gets a bare 401 rather than a native password box. HTTP Basic still works for scripts, CalDAV clients and browsers too old to send `Sec-Fetch-Mode`.
- Apps behind DwarvenDash now keep their own `Authorization` header after a cookie login (bearer-token single-page apps, apps using Basic themselves). The DwarvenDash session cookie is removed from what apps see. After a Basic login the header is still removed.
- Leaving the `dwarvendash` group ends a cookie session at once.
- The login helper is threaded, so a slow failed login no longer holds up every other request.
- fail2ban counts a failed form login (`POST /login` answered 401) as well as refused Basic credentials from scripts and DAV clients. The filter has a second pattern.
- A browser's `Authorization` header is never tried as a system password and never counted. Browsers (anything sending `Sec-Fetch-Mode`) sign in by cookie only, so an app page that keeps sending its own Basic credentials after its session ended is refused quietly instead of earning the person's address a ban.
- Redirects from nginx stay relative (`absolute_redirect off`).
- Updating an install: replace the nginx site config and re-register apps so their location files are rewritten, see docs/INSTALL.md.

### Dashboard
- MEM shows RAM and swap as separate series, like the per-core CPU panel, with a merge that combines them. A machine without swap shows RAM alone, as before.
- New HOST panel: hostname, OS, kernel and architecture, CPU model and threads, uptime, running and total tasks, battery, fans.
- New CPU-Freq panel (per-core frequency from CPUFreq) and TEMPS panel (every plausible hwmon or thermal-zone reading, scaled to the chip's own critical mark). Merge gives the average frequency and the hottest sensor.
- Hardware panels are offered under Available panels only when the machine can report them, and unplugged or impossible sensor readings are dropped. All three are off by default.
- Bars rows line up in columns whatever the label length.
- Layout, chosen in Modify mode: stacked or columns, any order of panels, apps and bookmarks, and apps and bookmarks each as a flow or a list. Columns fall back to a stack on narrow windows. Saved per user, default unchanged.
- Page order in Modify mode is panels, apps (with "available to add"), then bookmarks (with "add a bookmark"), so the apps box never splits the bookmarks.
- Live stats over server-sent events: CPU (composite and per core), memory, network, disk, load.
- Every stats panel can be drawn as a strip chart, bars, a gauge (multi-needle) or a big number.
- Merge for multi-series metrics: network as rx+tx, cores as an average, disks as the fullest mount.
- Optional per-panel graduated colours (green to red by level) on strips, bars, gauges and numbers.
- Optional app status dots on the launcher (listening or not), per user, off by default.
- Panel sizes (full, half, third, quarter) in a 12-column grid; gauges and numbers scale without stretching; narrow screens stack.
- Panels can be removed, re-added and reordered. Removal is real DOM removal, never hide/show.
- Five themes (Mithril, Forge, Moss, Chalk, Lichen) plus System, saved per user. Mithril is the default; System uses Mithril or Chalk.
- DwarvenDash mark (a dial drawn as a D) and wordmark in the header and as the favicon.
- Modify button is the single switch for all editing.
- Launcher with groups, drag reorder, bookmarks, letter tiles, and each provisioned app's own icon.
- Version shown in the title bar, `/version.json`, `install.sh version` and `--version`.

### Access and apps
- App links opened without being logged in now ask for a login. An app location's own `error_page` replaced the server's, so a request to an app with no credentials (a bookmark, a new session) got a bare 401 with no `WWW-Authenticate` and the browser never showed a login box. Measured in a real browser.
- Apps are told how to find themselves under their prefix, chosen at registration with `--prefix-mode`: `strip` (default, unchanged), `keep` (the prefix stays, for apps given a base URL: Jupyter, and the same setting in Sonarr, Jellyfin, code-server) and `script-name` (stripped, with `X-Script-Name` and `X-Forwarded-Prefix`, for Radicale and apps that write their own prefixed links). Tested with real apps: Jupyter, Radicale, DokuWiki, Transmission, Syncthing.
- Apps no longer receive the person's login. nginx forwarded the `Authorization` header to every app, which was the system password in a header an app could log or pass on (measured). It is removed before the request reaches the app, and the verified user name goes in `X-Remote-User` and `X-Forwarded-User` for apps that can trust a proxy (Radicale, measured).
- WebSocket apps work. The app location sent no upgrade headers, so any app that used a WebSocket answered 426.
- Uploads work. nginx's 1 MB default also applied to the login check, so any upload over 1 MB was a 413 before the app saw it. Both are lifted for apps, streamed rather than buffered, and the dashboard keeps its own cap.
- `{home}` in a registered start command is the user's home directory, for apps with a system-wide default data folder.
- Existing per-app nginx files are brought up to date when an app is provisioned again, instead of kept as they were.
- Failed logins are written to their own log, `/var/log/nginx/dwarvendash-authfail.log`, exactly: one line per request where credentials were presented and refused. A request without credentials and a 401 from an app itself are not in it, so fail2ban cannot ban someone for either. `fail2ban/` has a filter and a jail, checked with `fail2ban-regex` and `fail2ban-client -t`. DwarvenDash does not rate-limit itself; that is fail2ban's job.
- The dashboard server no longer believes the `X-Authenticated-User` header. Any local account could connect straight to its port, write that header and act as anyone: read and change their config, add or remove their apps. It now takes the `Authorization` header nginx forwards and asks the PAM helper whether it is genuine, remembering a good answer for 30 seconds (a refusal is never remembered). The helper's provisioning endpoints take the user from verified credentials, not from the request body. No new secret, no nginx change, nothing to do on upgrade. A user removed from the group can keep an already open page for up to 30 seconds.
- nginx is reloaded after every port-map change. It reads the maps only at reload, and adding a second user of an app, or removing an instance, changed a map without one, so that user's page went nowhere until nginx restarted. Reload now tries `nginx -s reload` first, so it works without systemd, and reports a real failure instead of a false success. Unregistering and cleanup reload once.
- Removing an app instance stops its whole process tree. It used to signal one process, which left the real program running, orphaned and holding its port, when the app started through a wrapper script (as Jackett's launcher does). A re-add then could not start. The generated start-up file stops the whole tree now, and removal does too, including for files written by older versions.
- Login through PAM with real system accounts, restricted to the `dwarvendash` group.
- Per-user config in `~/.config/dwarvendash/config.json`, provisioned on first login.
- Self-service per-user app instances (qBittorrent, Jackett, anything with a service file) on private deterministic ports, behind per-user nginx routing, on systemd or sysvinit.
- Admin tools through one `install.sh`: install, register, unregister, provision, cleanup.
- Stale system-wide service detection on systemd and sysvinit during registration.
- Cleanup of leftovers from removed users and apps, including stray generated launcher files, never deleting user data.

### Security
- Fixed an auth bypass in the per-app nginx location template (an early `return` ran before `auth_request`).
- Fixed the static file guard so a sibling directory starting with `static` cannot be served.
- Bookmarks accept only `http` and `https` URLs, checked on the server.
- App icon fetches only ever contact the user's own instance on loopback.
- The server now listens on 127.0.0.1 unless told otherwise (it used to default to every interface, which would have exposed the trusted user header if the service file lost its setting).

### Quality
- A browser and unit regression suite (`tests/run.py`) driving real Chromium against a real server, with zero-console-error checks.
