# Themes

A theme is one XML file. Anyone can add their own; administrators can add themes for everybody.

## Where themes live

| Folder | Who sees it | Who can write it |
|---|---|---|
| `/opt/dwarvendash/themes/` (source tree: `app/themes/`) | Every user | Administrators (root) |
| `~/.config/dwarvendash/themes/` | Only that user | That user |

Shipped themes are Mithril, Forge, Dusk, Moss, Chalk and Lichen, all in the shared folder. `dusk.xml` is the one to copy as a starting point for a gradient theme. Choose one with the **theme:** dropdown in Modify mode; **System** follows the operating system (Mithril for dark, Chalk for light) and changes live.

Rules for both folders:

- Folders are read again each time Modify is opened, so there is nothing to restart. Reopen Modify and the new theme is in the list.
- A user file with the same theme name as a shared one replaces it for that user only.
- Symlinks in the user folder are ignored. A user cannot point the dashboard at a file elsewhere.
- A bad file is skipped completely and never offered, so a typo cannot break the page. To see why one was skipped: `python3 /opt/dwarvendash/themes.py ~/.config/dwarvendash/themes/mine.xml`.

### For a user

```
mkdir -p ~/.config/dwarvendash/themes
cp /opt/dwarvendash/themes/dusk.xml ~/.config/dwarvendash/themes/mine.xml
```

Edit `mine.xml` (change `name="dusk"` to `name="mine"`), open Modify and pick it from the theme dropdown.

### For an administrator

Copy the file into `/opt/dwarvendash/themes/`. It appears for every user. To ship it with the package, put it in `app/themes/` and re-run `install.sh`.

## Format

A theme is a palette, then colour groups. The palette comes first: it is the list of colours the theme uses, each with a name you pick, and every group below can say its colours either as hex or by a palette name. Each group has a `<start>` and an `<end>`; the end is optional and is the start when left out.

```
<theme name="forge">
  <palette>
    <color name="ember">#d98a3d</color>
    <color name="steel">#7fa3a8</color>
    <color name="sand">#c9b48a</color>
    <color name="brick">#c76a5a</color>
    <color name="tan">#b8a07a</color>
  </palette>
  <colors>
    <background>
      <start>#14110e</start>
      <end>#14110e</end>
    </background>
    <texts>
      <start>#ddd2c3</start>
      <end>#8c7e6c</end>
    </texts>
    <panels>
      <start>#1d1915</start>
      <end>#1d1915</end>
    </panels>
    <panel-borders>
      <start>#3a322a</start>
      <end>#3a322a</end>
    </panel-borders>
    <controls>
      <start>#29241f</start>
      <end>#29241f</end>
    </controls>
    <up>
      <start>#6fbf6f</start>
      <end>#6fbf6f</end>
    </up>
    <down>
      <start>#d1605f</start>
      <end>#d1605f</end>
    </down>
  </colors>
</theme>
```

The name on the `<theme>` is letters, digits and hyphens (up to 32; it defaults to the file name, and `Deep Sea` is tidied to `deep-sea`).

### The groups

| Group | Required | Start | End |
|---|---|---|---|
| `background` | yes | The top of the page | The bottom of the page (the page background stays fixed to the window) |
| `texts` | yes | Labels and readings | Secondary, dimmer text (the start faded into the background when left out) |
| `panels` | yes | The top of a panel | The bottom of a panel |
| `panel-borders` | yes | The top of a panel's border | The bottom of it |
| `controls` | no | The top of buttons, dropdowns and fields | The bottom of them |
| `up` | no | The top of the green "healthy" lamps | The bottom of them |
| `down` | no | The top of the red "not healthy" lamps | The bottom of them |

Panels, borders, controls and lamps all run top to bottom, so a group whose start and end differ is a vertical gradient; give the same colour (or leave the end out) for a flat one. Green and red only ever mean healthy and not healthy.

A group is written with `<start>` and `<end>` inside it. A group with only text in it (`<background>#14110e</background>`) is taken as just its start.

### The palette

The palette is also the series colours: a display draws its series in these colours in order (the first series gets the first colour, the second the second, and so on), starting again at the first when there are more series than colours. There is no upper limit, one colour is the least, and five to eight is a good number. Which panel gets which colour depends on how many things are on screen, so a theme never needs a new tag when DwarvenDash learns to show something new.

A palette colour's name is letters, digits, spaces and hyphens (up to 24). Capitals and spaces do not matter when a group refers to it: `ember`, `Ember` and ` EMBER ` are one colour. If two colours share a name the first one is the one a group means.

### What is worked out

What a file leaves out is worked out, so a theme can be four groups and a palette:

- The interface's own accent (the title, active controls) is the first palette colour.
- `controls`, when left out, is the panel colour shifted a little towards the text (towards white on a light theme). A control's hover is its colour a little further towards the text.
- The trough behind bars, strips and the unlit parts of dials is the background's end pushed towards black (less on a light theme).
- `up` and `down`, when left out, are a green and a red that suit the background's lightness.
- The dimmer text, when `texts` has no end, is the main text faded towards the background.

### What is checked

Every file is checked before it is offered. A file is ignored completely, and never offered, when it:

- is not valid XML, or has no `<theme>` root, or is over 16 KB;
- has no palette, or a palette colour that is not hex (`#rgb`, `#rrggbb` or `#rrggbbaa`);
- lacks any of the four required groups, or a group with no start;
- has a colour that is neither hex nor the name of a palette colour;
- has a palette name with anything but letters, digits, spaces and hyphens, or contains a DTD or entity.

Whitespace never counts against a file: blank lines or a byte order mark before the XML, padding around values and capitals in names are all fine. Tags the format does not know are ignored. Only the colours and the palette are ever written to the stylesheet, so a theme file cannot put anything else into it. If two files use one name the later file name wins.

When someone chooses a theme the server writes it as CSS into their own directory (`~/.config/dwarvendash/theme.css`) and the page loads that file. Their copy keeps working if the XML file is later removed or changed, and choosing the theme again refreshes it.

### What `up` and `down` also colour

- The Colours scale (how full a panel is): `up` until half full, sliding to `down` by 90%. The Ring's LED readout uses the same two colours in three bands.
- The flip board's flaps (and the dot matrix's paper and overlay) are the printer's cyan, yellow and magenta (the screen colours as printed), tinted 35% towards the scale colour for their level, with type in the darker of the background and text colours.

### What a theme does not colour

- The sign-in page. It is shown before anyone is known, so it follows the system's dark or light setting with its own two looks.
- The favicon, which is the logo on a fixed dark tile. (The logo in the header and on the sign-in page does follow the colours: text, accent and the trough colour for the dial's track.)
