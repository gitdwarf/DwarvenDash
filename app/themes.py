"""
DwarvenDash themes: check theme XML files, and turn one into CSS.

One job. Each theme is one XML file in the themes directory (shipped with
DwarvenDash, and an admin can drop more files beside them). This module says
which of those files are good themes and what CSS one of them becomes. It
knows nothing about users or HTTP: where the CSS is stored is userconfig.py,
and the routes are in server.py.

The checking follows pip-search-ex's theme loader: parse the file, require
the palette and the four colour groups, report a parseable but wrong theme as an error, and ignore
a bad theme completely, so one broken file never takes the others down.
It is stricter in one way, because these values end up in a stylesheet:
every colour must be a plain hex colour, and only the known colour names are
ever written out. A theme file cannot put anything else into the CSS.
"""

import os
import re
import xml.etree.ElementTree as ET

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
THEME_DIR = os.environ.get("DWARVENDASH_THEME_DIR", os.path.join(BASE_DIR, "themes"))

# A theme file gives colour groups, each a start colour and an end colour (the end is optional and is the start when
# left out). Each runs from the top of what it paints to the bottom, or for texts from the main text colour to the
# dimmer one. Colours are hex, or the name of a colour in the palette, which the file lists first.
#   background, texts, panels, panel-borders   always given
#   controls (buttons, dropdowns, fields), up and down (the green and red status lamps)   worked out when left out
GROUPS = ("background", "texts", "panels", "panel-borders")
OPTIONAL_GROUPS = ("controls", "up", "down")

# What the page's stylesheet is made of. The names are the CSS variable names. Everything that is not a file's own
# choice is worked out from the four groups and the palette, see derive().
REQUIRED_COLOR_KEYS = (
    "bg", "panel-bg", "border", "text", "text-dim", "chrome",
    "input-bg", "input-bg-hover", "track-bg", "ok", "bad",
)

# The palette is an ordered list of colours the displays draw their series in, in turn and starting again at
# the first when they run out, so no theme is tied to a particular set of panels and a new kind of panel needs
# nothing from any theme. Any number from PALETTE_MIN up (the file size limit is the only other bound). Written
# as --palette-1, --palette-2, ...
# A colour's name is also how the rest of the file can refer to it.
PALETTE_MIN = 1

# These are written as a top to bottom gradient (the name with -fill is what backgrounds and borders use). The plain
# colour (the start one) is also written, for the places that need one colour.
GRADIENT_KEYS = ("bg", "panel-bg", "border", "input-bg", "input-bg-hover", "ok", "bad")

MAX_THEME_BYTES = 16 * 1024
NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
COLOR_PATTERN = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")

# A palette colour's name is for people, and for the rest of the file to say which colour it means.
NAME_LABEL = re.compile(r"^[A-Za-z0-9 -]{0,24}$")


def tidy(name):
    """A name as it is compared: capitals and runs of spaces do not matter."""
    return re.sub(r"[\s_]+", "-", (name or "").strip().lower())


DEFAULT_THEME = "mithril"
SYSTEM = "system"
# "system" follows the operating system: the first for dark, the second for light.
SYSTEM_DARK, SYSTEM_LIGHT = "mithril", "chalk"
# Values saved before themes had names.
LEGACY_THEMES = {"dark": "moss", "light": "lichen"}


def parse_theme_file(path):
    """
    Parse and check one theme file.

    Returns (name, {"colors", "bottoms", "palette"}) when it is a good theme, (name, error
    text) when it is readable but wrong, and None when it cannot be read.
    """
    stem = os.path.splitext(os.path.basename(path))[0]
    try:
        if os.path.getsize(path) > MAX_THEME_BYTES:
            return stem, f"larger than {MAX_THEME_BYTES // 1024} KB"
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return None

    # Whitespace is never the author's fault: a byte order mark or blank lines before the XML declaration (which
    # the parser refuses) are dropped.
    raw = raw.lstrip(b"\xef\xbb\xbf \t\r\n")

    # A theme is a few colours. A DTD or entity declaration has no business in
    # one, and refusing them outright closes the entity-expansion tricks.
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        return stem, "DTDs and entities are not allowed"
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        return stem, f"XML parse error: {e}"
    except Exception as e:
        return stem, f"unexpected error: {e}"

    if root.tag != "theme":
        return stem, "the root element must be <theme>"
    # Capitals and spaces in a name are tidied rather than refused: "Deep Sea" is the theme deep-sea.
    name = re.sub(r"\s+", "-", (root.attrib.get("name") or stem).strip().lower())
    if not NAME_PATTERN.match(name):
        return stem, "the theme name must be letters, digits and hyphens, up to 32"

    palette_el = root.find("palette")
    palette, names = [], {}
    if palette_el is not None:
        for child in palette_el:
            if child.tag != "color":
                continue
            given = (child.text or "").strip()
            label = child.attrib.get("name", "")
            if not NAME_LABEL.match(label):
                return name, "a palette colour's name may be letters, digits, spaces and hyphens, up to 24"
            palette.append(given)
            if tidy(label):
                names.setdefault(tidy(label), given)
    if len(palette) < PALETTE_MIN:
        return name, f"<palette> needs at least {PALETTE_MIN} <color> entry, found {len(palette)}"
    for given in palette:
        if not COLOR_PATTERN.match(given):
            return name, f"<palette> colours must be hex colours such as #d98a3d, not '{given[:24]}'"

    def resolve(tag, given):
        """A colour as hex: written as hex, or as the name of a palette colour."""
        given = (given or "").strip()
        if COLOR_PATTERN.match(given):
            return given
        if tidy(given) in names:
            return names[tidy(given)]
        return None

    colors_el = root.find("colors")
    wanted = {}
    if colors_el is not None:
        for child in colors_el:
            if tidy(child.tag) in GROUPS:
                wanted[tidy(child.tag)] = child
    missing = [g for g in GROUPS if g not in wanted]
    if missing:
        return name, f"<colors> is missing: {', '.join('<' + g + '>' for g in missing)}"
    for group in OPTIONAL_GROUPS:
        for child in (colors_el if colors_el is not None else []):
            if tidy(child.tag) == group:
                wanted[group] = child
    ends = {}
    for group in GROUPS + tuple(g for g in OPTIONAL_GROUPS if g in wanted):
        el = wanted[group]
        given = {tidy(c.tag): (c.text or "") for c in el}
        start_text = given.get("start", el.text if not len(el) else "")
        for part, text in (("start", start_text), ("end", given.get("end"))):
            if part == "end" and not (text or "").strip():
                continue
            value = resolve(group, text)
            if value is None:
                return name, f"<{group}> {part} must be a hex colour such as #1d1915 or the name of a palette colour, not '{(text or '').strip()[:24]}'"
            ends.setdefault(group, {})[part] = value
        if "start" not in ends.get(group, {}):
            return name, f"<{group}> needs a <start> colour"
    colors, bottoms = derive(ends, palette)
    return name, {"colors": colors, "bottoms": bottoms, "palette": palette}


def _rgb(color):
    """(r, g, b) of a hex colour in any of the three forms; transparency is dropped."""
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, amount):
    """The colour `amount` (0 to 1) of the way from a to b, as #rrggbb."""
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(_rgb(a), _rgb(b)))


def _light(color):
    r, g, b = _rgb(color)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255 > 0.5


def derive(groups, palette):
    """
    The stylesheet colours from what a file gives: ({css name: colour}, {css name: bottom colour}).
    The text is the texts' start and the dimmer text their end (or the start faded towards the background); the
    accent is the palette's first colour; the controls are the panel colour shifted towards the text (towards white
    on a light theme), the hover a little further towards the text; the tracks are the background's end pushed towards
    black (less on a light theme); up and down are a green and a red that suit the background's lightness. A group
    the file gives replaces what would have been worked out for it.
    """
    start = lambda g: groups[g]["start"]
    end = lambda g: groups[g].get("end", groups[g]["start"])
    bg, panel, text = start("background"), start("panels"), start("texts")
    light = _light(bg)
    control = (lambda c: mix(c, "#ffffff", 0.35)) if light else (lambda c: mix(c, text, 0.06))
    hover = lambda c: mix(c, text, 0.06 if light else 0.07)
    groups = dict(groups)
    groups.setdefault("controls", {"start": control(panel), "end": control(end("panels"))})
    groups.setdefault("up", {"start": "#3f9f5f" if light else "#6fbf6f"})
    groups.setdefault("down", {"start": "#c0504f" if light else "#d1605f"})
    colors = {
        "bg": bg, "panel-bg": panel, "border": start("panel-borders"),
        "text": text, "text-dim": groups["texts"].get("end") or mix(text, bg, 0.45),
        "chrome": palette[0],
        "input-bg": start("controls"), "input-bg-hover": hover(start("controls")),
        "track-bg": mix(end("background"), "#000000", 0.1 if light else 0.3),
        "ok": start("up"), "bad": start("down"),
    }
    bottoms = {"bg": end("background"), "panel-bg": end("panels"), "border": end("panel-borders"),
               "input-bg": end("controls"), "input-bg-hover": hover(end("controls")), "ok": end("up"), "bad": end("down")}
    return colors, bottoms


def validate_theme_file(path):
    """(name, None) for a good theme, (name, error text) for a bad one."""
    result = parse_theme_file(path)
    if result is None:
        return os.path.splitext(os.path.basename(path))[0], "unreadable or empty file"
    name, payload = result
    return name, (payload if isinstance(payload, str) else None)


def load_themes(directory=THEME_DIR, follow_links=True):
    """
    {name: {"colors", "bottoms", "palette"}} for every good theme in the directory, in name
    order. Bad files are left out entirely. When two files give the same name,
    the later file (by file name) wins. follow_links=False leaves out any
    symlink, for a directory somebody other than the administrator controls.
    """
    try:
        files = sorted(f for f in os.listdir(directory) if f.endswith(".xml"))
    except OSError:
        return {}
    found = {}
    for filename in files:
        path = os.path.join(directory, filename)
        if not os.path.isfile(path) or (not follow_links and os.path.islink(path)):
            continue
        result = parse_theme_file(path)
        if result is not None and isinstance(result[1], dict):
            found[result[0]] = result[1]
    return dict(sorted(found.items()))


def load_themes_for(user_dir=None, shared_dir=THEME_DIR):
    """
    The themes one person is offered: the shared ones (the administrator's folder), then their own from
    their own folder, which can replace a shared theme of the same name. Their folder never follows
    symlinks, so a link cannot make the server read some other file as a theme.
    """
    found = load_themes(shared_dir)
    if user_dir:
        found.update(load_themes(user_dir, follow_links=False))
    return dict(sorted(found.items()))


def theme_list(themes):
    """What the dashboard offers: each good theme, then System."""
    items = [{"id": name, "label": name.replace("-", " ").title()} for name in themes]
    items.append({"id": SYSTEM, "label": "System"})
    return items


def normalize_choice(choice, themes):
    """A saved value as one of the offered ids (legacy and unknown values included)."""
    choice = LEGACY_THEMES.get(choice, choice)
    if choice == SYSTEM or choice in themes:
        return choice
    if DEFAULT_THEME in themes:
        return DEFAULT_THEME
    return next(iter(themes), "")


def _fill(colors, bottoms, key):
    """What a background of this colour is: always a top to bottom gradient (of one colour when it has no other end)."""
    return f"linear-gradient(to bottom, {colors[key]}, {bottoms.get(key, colors[key])})"


def _block(theme, indent=""):
    colors, bottoms = theme["colors"], theme.get("bottoms", {})
    lines = "".join(f"{indent}  --{key}: {colors[key]};\n" for key in REQUIRED_COLOR_KEYS)
    lines += "".join(f"{indent}  --palette-{i}: {color};\n" for i, color in enumerate(theme["palette"], 1))
    return lines + "".join(f"{indent}  --{key}-fill: {_fill(colors, bottoms, key)};\n" for key in GRADIENT_KEYS)


def render_css(themes, choice):
    """
    The stylesheet for a choice. "system" is the dark theme, and the light one
    when the browser says it prefers light, so an operating system change needs
    no reload. A choice with nothing to show gives an empty stylesheet.
    """
    choice = normalize_choice(choice, themes)
    if choice == SYSTEM:
        dark = themes.get(SYSTEM_DARK) or themes.get(DEFAULT_THEME) or next(iter(themes.values()), None)
        light = themes.get(SYSTEM_LIGHT)
        if dark is None:
            return ""
        css = f"/* DwarvenDash theme: system */\n:root {{\n{_block(dark)}}}\n"
        if light is not None:
            css += f"@media (prefers-color-scheme: light) {{\n  :root {{\n{_block(light, '  ')}  }}\n}}\n"
        return css
    if choice not in themes:
        return ""
    return f"/* DwarvenDash theme: {choice} */\n:root {{\n{_block(themes[choice])}}}\n"


if __name__ == "__main__":
    # python3 themes.py file.xml ...: say why a theme file is or is not accepted (a bad one is otherwise just never offered).
    import sys
    for given in sys.argv[1:]:
        found_name, found_error = validate_theme_file(given)
        print(f"{given}: " + (f"ok, theme '{found_name}'" if found_error is None else f"NOT USED, {found_error}"))
