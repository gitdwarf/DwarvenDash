# Using the dashboard

## The Modify button

The Modify/Done button, at the top right of the title bar beside Log out, is the one switch for changing anything. Outside Modify mode the page is read-only: no controls, no editing. Inside it you can reorder, remove and add panels and launcher links, change how each panel looks, add bookmarks, and pick a theme. Everything is saved per user, in `~/.config/dwarvendash/config.json`.

## Bookmarks (free-form URLs, no backing app)

Not everything on a dashboard is a DwarvenDash-provisioned app. Modify
mode also has an "Add a bookmark" box, at the very bottom under your bookmarks:
title, a `http://` or `https://` URL, nothing else. Lands in its own
"Bookmarks" group on the launcher, separate from "Apps", and removes
the same way (the `×` in modify mode), just without ever touching
`authcheck.py` or any real process at all, it's a plain config edit.
No admin step, no registration, anyone adds their own whenever they
want.

Each launcher entry is tagged `"type": "app"` or `"type": "bookmark"`
in `config.json` (entries from before this existed have neither, still
treated as `"app"`, the only kind that used to exist), that tag is what
the remove button actually keys off, not which group it's sitting in.

## Layout (arrangement and list style)

The page has three sections: **Panels** (the stats), **Apps** and **Bookmarks**. In Modify mode you choose how they are laid out. Nothing changes until you do: the default is the single stacked column.

- **Stacked or Columns**, in the options row under the title bar, beside the theme. Stacked is one section under another. Columns puts them side by side, in order, with the panels taking the spare width. Under 900 pixels wide, columns fall back to a stack so a phone or a narrow window stays usable. The order you chose is kept.
- **Order**: each section has a pair of arrows in its own header to move it earlier or later. They point up and down when stacked and left and right in columns.
- **Flow or List**, in the Apps and Bookmarks headers, set separately for each. Flow is the buttons wrapping across the row. List is one per line, the whole line clickable.

Some layouts people ask for, all reachable from those three controls: apps down the left, graphs in the middle and bookmarks down the right (Columns, move Apps left, both lists); graphs, then bookmarks, then apps (Stacked, move Bookmarks up); the original look with only the bookmarks as a list (Stacked, Bookmarks set to List).

Saved per user as `layout` in `config.json`: `{"mode": "stack" or "columns", "order": [...], "apps": "flow" or "list", "bookmarks": "flow" or "list"}`. A missing or invalid value falls back to the default, so older configs look as they always did.

## The title bar

Left: the DwarvenDash name with its version under it. Middle: this machine's hostname, if you turn it on (Modify, then the **Hostname** box in the options row). It is off by default and saved per user, and it helps when you look after more than one machine. Right: **Modify** (**Done** while editing) and **Log out**. The theme, layout and hostname options sit in a row of their own under the title bar while you are in Modify mode. On a phone the hostname drops to a row under the name.

## Themes

Pick one in Modify mode, in the options row under the title bar. It is saved per user.

| Theme | Look |
|---|---|
| **Mithril** | The default. Cool dark stone with a pale silver-teal accent. |
| **Forge** | Warm dark brown-black with an ember-orange accent. |
| **Dusk** | Dark blue slate fading to near black, a gradient theme (see below). |
| **Moss** | The original dark theme, olive-black with a green accent. |
| **Chalk** | Light, cool pale stone with the mithril accent. |
| **Lichen** | The original light theme, pale limestone with a green accent. |
| **System** | Follows the operating system: Mithril when it is dark, Chalk when it is light, and it flips live if the setting changes while the page is open. |

Want one of your own? Put an XML file in `~/.config/dwarvendash/themes/` (make the folder if it is not there), reopen Modify and pick it from the list. Only you see it, and a file with the same name as a shipped theme replaces that theme for you. The format, an example and the rules are in [THEMES.md](THEMES.md).

Older saved values still work: a saved `dark` loads as Moss and `light` as Lichen. Anything unrecognised falls back to Mithril.

## App icons

Each app in the launcher shows the icon the app itself advertises.
`GET /app-icon/<app>` (served by `server.py`, logic in `app/appicon.py`)
fetches the page at the authenticated user's own instance on loopback,
reads its `<link rel="icon">` (falling back to `/favicon.ico`), and
returns the image. The port comes from that user's port map entry, never
from the request, and a fetch never leaves `127.0.0.1:<that port>`:
redirects elsewhere and icon links to other hosts are ignored, and time
and size are capped. Found icons are cached for an hour, misses for five
minutes. No icon gives a 204 and the launcher keeps a letter tile, so a
missing icon never shows as a broken image.

Only provisioned apps (typed `app`) get a real icon. Bookmarks and
untyped links keep the letter tile: fetching a favicon for an arbitrary
URL would either make the visitor's browser contact that site just by
loading the dashboard, or make the server fetch arbitrary addresses on
the visitor's behalf. If you want bookmark icons, say which of those two
you can live with.

`DWARVENDASH_PORT_MAP_DIR` overrides where port maps are read from. It
exists so the test suite can run a real server against a throwaway map
instead of the machine's own `/etc/dwarvendash/ports`.

## Choosing which disks and sensors show

DISK lists every disk the machine has mounted, TEMPS every temperature sensor the kernel reports and FANS every fan. In Modify mode each has a **Show n/m** list: untick a disk or sensor to hide it, tick it to bring it back. The last one ticked stays ticked. The choice is saved with the panel (`"hidden": [...]` in its entry), so there is nothing to edit in a file. Sensors are named in words (CPU, NVMe, Wi-Fi, Ethernet, Chipset, and Motherboard for the firmware's ACPI zone, `acpitz`), and a chip's cores are listed before the sensor that sums them up (the CPU package, AMD's Tctl).

## Capacity readings (MEM, DISK and GPU memory)

In Modify mode, MEM, DISK and the GPU's memory have three more controls, each independent:

- **Percentage**: `% used` (the default), `% free`, `% used+free`, or `no %`.
- **Size**: `no size` (the default), `size used`, `size free`, or `size used+free`. Sizes use binary units (K, M, G, T).
- **Total**: adds the total size of each series.

Any mix works: only the percentage used, only the size free, percentages and sizes together, and so on. Switching both the percentage and the size off falls back to the percentage used.

With the defaults every view looks as it always did. As soon as there is more to say, the layouts change so it fits:

- **Gauge and strip**: a table above the dial or chart with each series' name on the left and its total on the right (Composite CPU shows its core count), and a table below with one reading per line, e.g. `physical:  50% used / 50% free | 3.8G used / 3.8G free`. Separate, each series has its own chart or dial with its own tables; merged, they share one and the lower table names each.
- **Bars**: one block per series: name and total, the bar, then the reading under it.
- **Ring**: a segmented ring that lights up round to the value (clockwise from the bottom left, 30 segments), a seven-segment LED readout in the middle and the name of what it measures under it. One ring per series, always separate, with the same tables as the gauge. The readout draws digits, `.`, `%`, `-`, `G` and `T` as LED segments; any other character is drawn as plain text. With Colours on, the lit segments run from the theme's up colour to its down colour and the LED readout is an old-school LED in three bands (the up colour up to 60%, an amber between, the down colour above 80%, never blended); otherwise the segments take the series colour and the readout follows the text colour.
- **Steps**: ten bars rising left to right like a signal meter, lit up to the value, with the name of what it measures under them (the tables already carry the reading). One set per series, always separate, with the same tables as the gauge. With Colours on the lit bars run green to red, otherwise they take the series colour.
- **Flip board**, with a list beside the View list: **Numbers** is a flip clock, **Letters** is an airport split-flap board. With **Numbers** the reading is a row of cards, and each card that changes folds over to its new character; the name of what it measures is plain text under it. With **Letters** the reading and the name are rows of small flaps, and a changed flap clacks through the alphabet (A to Z, then 0 to 9, `.`, `%`, `-` and `/`) until it shows the new character. The board is always capitals, and a reading that changes faster than the flaps can turn just carries on towards the newest value. Both looks use the same cells, one per series, always separate, with Colours turning the flap faces cyan, yellow or magenta (printer's inks, low to high, each tinted a little towards the theme's up and down colours so they sit in the theme) with dark type. If your system asks for reduced motion they change without the flip.
- **Dot matrix**: the reading drawn in dots, as an LCD module or as dot matrix printer paper, with one row of dots under it lit from the left to show how full the value is. A list beside the View list in Modify mode chooses **LCD** (a pale glass of square pixels, the unlit ones faintly showing) or **Printer** (round dots, only the printed ones, between tractor-feed holes). The dots are always black. With Colours on, the surface takes the printer's process inks for the level, the same cyan, yellow and magenta as the Flip board: coloured paper for Printer, a printed plastic overlay on the glass for LCD, like the overlays on old arcade screens and the Vectrex. Like the Flip board it is one display for each series, so there is no Merge. Saved as `dots` (`lcd` or `printer`); the Flip board's choice is saved as `flip` (`numbers` or `letters`) on the panel.
- Flip board readings are always padded to three digits and a decimal, so `5%` is `005.0%`, `89.1%` is `089.1%` and `100%` is `100.0%`, and the cells never change in number or size as the value moves. The dot matrix pads the same way but leaves the padding zeros blank.
- **Number**: one block per series: name and total, the big number (the percentage, or the size when the percentage is off), then the reading.

### How the displays are laid out

- **Readings under a display** (cores, Backlog horizons, disks) sit side by side from three up, and wrap on a narrow panel; one or two stay a stacked table.
- **Bars with many rows** (eight cores, say) flow across the panel in columns, core 0 | core 1 | core 2, instead of one long stack; a few rows stay in one column.
- **Alignment**: in a row of panels the header text of each sits on one line at the top, the under-text on one line at the bottom, and every dial, ring, chart or number is centred on one line between them, whatever its size.
- **Across by size**: gauges, strips, reading tables, many-row bars and numbers sit 4 across in a full panel, 3 in a half, 2 in a third and 1 in a quarter (2 when the panels section is 600 pixels wide or less), so panels of one size have dials of one size. Numbers are table cells of fixed width, so they do not move as readings change.

Memory is "physical" and "swap", shown separately or merged as described above.

## Colours by level (optional, one switch)

In Modify mode, the options row has one **Colours** switch for the whole dashboard. Off by default; when on, every panel is coloured by how full it is, the theme's up colour until about half, sliding to its down colour by 90%. A strip chart's line takes its colour from its height, bars and numbers from their value, and a gauge gets coloured zones along its dial. NET is graded against the speed of the network link when the machine reports one (the sum of the real network cards' speeds, read from the kernel), so a gigabit link is full at 125 MB/s and ordinary traffic sits low on the scale. When there is no known speed (Wi-Fi, an unplugged cable, a virtual machine) NET is left uncoloured. Beside it is a temperature unit choice: **Auto** (the default) follows the browser's locale, °F for the United States and a few other regions, °C elsewhere; **°C** and **°F** override it. The server always reports Celsius and only the text changes.

## App status (optional)

The **App status** checkbox in Modify mode puts a small dot at the end of each app button: green when that instance is accepting connections, red when it is not, grey until the first check. Only apps DwarvenDash provisioned get a dot, never bookmarks, and it only ever tests your own instances. Off by default, and while off nothing connects to your apps at all. Saved per user as `app_status` in `config.json`.

**Lamps / Text** (next to it in Modify mode) chooses coloured lamps (green running, red not running) or text indicators, **U** for running and **D** for not running, for anyone who cannot tell red from green. Hover either button for the full wording. Saved as `status_letters`.

## Signing in and out

Opening any DwarvenDash address while signed out takes you to a sign-in form (your system username and password) and, once you are in, back to the page you asked for, so a bookmarked app link works. The login is a cookie that lasts 24 hours by default; password managers fill the form. The page says "Authorised accounts only", or "Authorized" when the browser's language is American (the United States, Canada, the Philippines, Liberia); the dashboard's **Colours** switch is spelled the same way by the browser's language (Colors in the United States, the Philippines and Liberia). **Log out** is at the top right of the title bar and ends the session on the server, so a copied cookie stops working too. Scripts and CalDAV clients can still send HTTP Basic credentials instead of using the form. A browser never uses Basic for DwarvenDash itself, so an app's own login box or token keeps working without ever being mistaken for a failed DwarvenDash login.

An app that keeps its own login or token (its own Authorization header) now works behind the dashboard, because the dashboard no longer uses that header for browsers. See docs/APPS.md.

## Panels (views, merge, sizes, remove, re-add, reorder)

The stats section is a list of panels: Composite-CPU, Individual-Cores,
MEM, NET, DISK and Backlog (the load average), plus CPU-Freq, TEMPS, FANS, HOST and GPU (see "Host
panels" below). Like the launcher, it is edited from Modify
mode. Each panel gets a `×` to remove it and can be dragged to a new
position. A removed panel shows up under "Available panels" with an
Add button, and adding it puts it at the bottom, from where it can be
dragged wherever you want it.

Removal is real, not hiding. A removed panel has no DOM node and no
chart instance, and a re-added one is built fresh while visible. This
matters because a strip chart only measures its canvas when it is
constructed and when the window is resized, so a chart hidden with
`display:none` at either of those moments is stuck at 0x0 forever,
even after being shown again. Building panels from scratch avoids that
whole class of bug, which is why panel visibility must not be turned
into hide/show.

### Views, merge and size

Also in Modify mode, each panel has three more controls next to the `×`
(none of them exist outside Modify mode):

- **View**: Strip, Bars, Gauge, Ring, Steps, Flip board, Dot matrix or Number (named in the singular when the panel has one series and the plural when it has several). Any metric can use any view,
  except HOST, which is a plain list and has no choice.
  Defaults reproduce the old look: strips for CPU, MEM and NET, bars for
  Individual-Cores and DISK, numbers for Backlog.
- **Merge** (Individual-Cores, MEM, NET, DISK, CPU-Freq, TEMPS, FANS, GPU): Merged lays the parts over each
  other on one display (every core as a needle on one dial, every disk as a bar in a stack, and on a strip one chart per
  series in a stack, the ECG lines one above the other: names above, then the bars or charts, then the readings below). Separate, the default, gives each part a
  display of its own: one small gauge per core, one bar per disk, and on a strip the same rows as bars with a chart in place of the bar (name, chart, reading). A number view is always separate,
  numbers laid over each other cannot be read, so it has no Merge button. Backlog has no merge: its
  three time horizons are always on one dial or chart, and listed on bars and numbers.
- **Size**: Full, Half, Third or Quarter of the row width. Panels sit in a
  12 column grid, so they pack across, and stack down when they do not
  fit. On a narrow screen everything stacks full width.

Gauges and numbers are scaled, never stretched: the gauge is an SVG with
a fixed aspect ratio (capped at 320px wide) and numbers size from the
width of their panel. Gauge full scale is 100% for percentages, the
core count for Backlog, and for NET the highest rate seen since the panel
was drawn.

Code layout: `static/widgets.js` draws (no knowledge of CPUs or disks),
`static/metrics.js` turns a snapshot into series and validates the saved
config, `static/app.js` wires it to the page.

### Host panels

MEM shows RAM and swap as two series, like the per-core CPU panel (a machine
with no swap shows RAM alone). Five more panels report on the machine itself.
They read `/proc` and `/sys` directly, need nothing installed, and **only
exist where the machine can report them**: a panel the host cannot feed is not
offered under Available panels, so a VPS is not shown empty gauges.

- **HOST**: hostname, OS, kernel and architecture, CPU model and thread count,
  uptime, running and total tasks, and battery charge and state (laptops). Each line appears only if it could
  be read. Always available, every machine has a hostname.
- **CPU-Freq**: current frequency per core against that core's maximum, from
  the Linux CPUFreq interface. Many VPS kernels and some boards do not expose
  it, then the panel is not offered.
- **GPU**: each NVIDIA, AMD or Intel graphics card's load, memory and temperature in one panel, one series each ("load", "mem", "temp" for one card, "gpu0 load", "gpu1 mem" and so on for several). Load, Memory and Temp are switches on the panel in Modify mode (at least one stays on), and the percentage, size and total choices apply to the memory. NVIDIA cards are read with `nvidia-smi`, so they need the NVIDIA driver and the service account must be able to run `nvidia-smi` (it is found on the service's PATH, or set `DWARVENDASH_NVIDIA_SMI` to its full path in the service's environment). AMD cards are read from the amdgpu driver's sysfs files (`gpu_busy_percent` and the vram counters), which need nothing installed; an AMD card's temperature (its amdgpu hwmon sensor) is the Temp row here and is left out of TEMPS. The panel is offered only while a card is present. Intel graphics (the `i915` driver) are read from the RC6 sleep counter in sysfs (`rc6_residency_ms`), which anyone may read: the "load" is the share of time since the last reading that the GPU was awake. That is how busy the GPU keeps itself, not engine utilisation: a light load can keep it awake, so it reads higher than `intel_gpu_top` would for the same work (measured on an Alder Lake-N: about 2% idle, about 26% playing full-screen video while a window was dragged). An integrated GPU has no memory or sensor of its own, so Intel cards show load only (the Memory and Temp switches are dimmed and cannot be turned on for them, and the CPU package temperature is in TEMPS). The `xe` driver is not read yet. Nothing needs installing, and the kernel's own performance counters, which would give true engine load, need a privilege the service does not have.
- **FANS**: each fan's speed in rpm, one series per fan (named like the TEMPS sensors, "ThinkPad fan"). The bar is the speed against the fan's own top speed when its chip states one, otherwise against the fastest speed seen since the panel was drawn. A fan reading 0 rpm says "stopped" and one whose chip reports a fault says "fault". Offered only on a machine whose kernel exposes fan speeds, and it has the same Show list as DISK and TEMPS.
- **TEMPS**: every plausible temperature the kernel exposes (CPU package and
  cores, NVMe, AMD GPU, board sensors; an NVIDIA GPU is in the GPU panel), each scaled to its own critical mark when
  the chip states one, otherwise to 100 degrees C. The Colours switch turns
  the bars green to red as they heat. Readings that are obviously a missing
  sensor (zero, or 127 and over, which is what an input with nothing wired to it reads) are dropped. They are listed the CPU's cores first (in numeric order), then
  the CPU as a whole (package, Tctl), then the board's own sensors (the firmware's ACPI zone as "Motherboard", a
  Super I/O chip such as an ITE or Nuvoton as "Unknown board temp N"), then everything else. A board chip rarely says
  what its inputs are, so they are called unknown until you name them: open the Show list in Modify mode and press
  **rename** beside one (Enter keeps the name, Escape drops the edit, an empty name puts the original back). Only
  these unlabelled board inputs, in TEMPS and in FANS ("Unknown board fan N"), can be renamed; the name is saved with
  the panel in your own config, and hiding a sensor still goes by its original name. To find out what
  each one is, run `sh tools/sensor-probe.sh` (from the source tree, as any user): it keeps every core busy for 20
  seconds and prints which inputs rose with the CPU, which stayed put and which read an impossible 127C or more.

These five are off by default, add them in Modify mode.

### Saved format

A panel is saved as `{"id": "net", "view": "gauge", "merge": true,
"pct": "used", "amount": "off", "total": false, "size": 6}`. Unknown ids, repeated ids
and invalid fields are dropped or reset to defaults.

The saved order is the `panels` array in `config.json`, using the ids
`cpu-composite`, `cpu-cores`, `mem`, `net`, `disk`, `load`, `cpu-freq`,
`temps`, `fans`, `host` and `gpu`. A config
without that field (anything from before this existed) gets the
default set: `cpu-composite`, `mem`, `net`, `disk`. Backlog (`load`), Individual-
Cores, CPU-Freq, TEMPS, FANS, HOST and GPU are off by default and appear under
Available panels.

## Startup sweep (optional)

In Modify mode, **Startup sweep** makes the dashboard wake up like a car dash when the page opens, and again for any panel whose view you change. Off by default. Strips, gauges, rings, steps, flip boards, bars and numbers run from empty to full, back to empty, and up to their real readings (a strip draws its line from the left edge across, then settles on its history). The dot matrix has a startup sequence of its own, like an old handheld game or a printer: the **LCD** starts with every dot off, then every dot on, then (with Colours) each plastic overlay in turn over the lit screen (cyan, yellow, magenta), then off, then the reading. The **printer** starts on white paper, then prints every row, one at a time, to full coverage on each colour of paper (cyan, yellow, magenta; one sheet of plain paper without Colours), then white paper, then the reading.

With **Colours** on a panel wakes in stages first: blank and at zero, then the header data (core count, totals) appears, then the display comes alive in colour, then the footer readings light up, then the run. Without Colours a panel just does the run.

With the sweep on, the status dots wake first (off, green, red, off, then the real state; with Text: off, U, D, off, then the real state), then the panels.

**Tapping** a status lamp or a panel's display starts it over, like tapping a real gauge: the live connection is reopened, the display is rebuilt from nothing on the latest reading (this clears one that got stuck, say after a network drop), and with the startup sweep on it then runs its startup sequence. It works whether or not the sweep is on. The lamp is a cell of its own after the app's button (in a list the lamps line up down the right, like the remove cross), so tapping it never opens the app. Panel taps are ignored in Modify mode.

The box beside the switch chooses **Simultaneous** (every panel at once, the default) or **Sequential** (one after another, in page order; with several panels this takes a while). Sequential also runs the parts of one panel in turn, merged or not: each core, disk or memory part runs while the others wait at zero.

## Hover tips

Every button, menu, toggle and field in Modify mode has a hover tip that spells out what it does, including the short ones (Lamps, Text, Flow, List, Add).
