"""
DwarvenDash logo.

One job: the mark's geometry, in one place. An anvil with a gauge dial above
it: the dial's track, the lit part of the dial, the needle and the anvil.
The dashboard header and the sign-in page draw it inline so it takes the
theme's colours (svg(prefix) names each part prefix-track, prefix-lit,
prefix-needle and prefix-anvil for the page's own CSS); favicon() is the
same mark on a dark tile in fixed colours, for static/favicon.svg. The test
in tests/test_logo.py keeps the three copies identical.
"""

VIEWBOX = "8 8 48 48"
TRACK = "M32 12 A16 16 0 0 1 48 28"
LIT = "M16 28 A16 16 0 0 1 32 12"
NEEDLE = "M32 28 L41 19"
ANVIL = "M10 36 H54 L50 42 H42 L44 50 H48 V54 H16 V50 H20 L22 42 H14 Z"

INK = "#cfd6d9"
ACCENT = "#7fd1d6"
DIM = "#3a4448"
TILE = "#101214"


def _parts(prefix):
    return (
        f'<path class="{prefix}-track" d="{TRACK}"/>'
        f'<path class="{prefix}-lit" d="{LIT}"/>'
        f'<path class="{prefix}-needle" d="{NEEDLE}"/>'
        f'<path class="{prefix}-anvil" d="{ANVIL}"/>'
    )


def svg(prefix, extra=""):
    """The mark as an inline <svg> whose parts carry the classes prefix-track, -lit, -needle and -anvil."""
    return f'<svg {extra}viewBox="{VIEWBOX}" aria-hidden="true">{_parts(prefix)}</svg>'


def favicon():
    """The mark on a rounded dark tile, in fixed colours."""
    stroke = 'fill="none" stroke-width="4" stroke-linecap="round"'
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">\n'
        f'  <rect width="64" height="64" rx="12" fill="{TILE}"/>\n'
        f'  <path d="{TRACK}" {stroke} stroke="{DIM}"/>\n'
        f'  <path d="{LIT}" {stroke} stroke="{ACCENT}"/>\n'
        f'  <path d="{NEEDLE}" fill="none" stroke-width="3" stroke-linecap="round" stroke="{INK}"/>\n'
        f'  <path d="{ANVIL}" fill="{INK}"/>\n'
        '</svg>\n'
    )


if __name__ == "__main__":
    print(favicon(), end="")
