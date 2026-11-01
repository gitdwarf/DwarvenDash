"""
DwarvenDash spelling.

One job: pick the British or the American spelling of a word from the language a browser asks for, for the pages the
server writes itself (the sign-in page has no JavaScript). static/spelling.js does the same for the dashboard and
keeps the same region lists.

Two habits differ by region. Colour/color (-our or -or) is American only in the United States, the Philippines and
Liberia. Authorised/authorized (-ise or -ize) is American in those and in Canada as well.
"""

AMERICAN_REGIONS = ("US", "PH", "LR")
IZE_REGIONS = AMERICAN_REGIONS + ("CA",)


def region(accept_language):
    """The region of the first language in an Accept-Language header ("en-US,en;q=0.9" gives "US"), or ""."""
    first = (accept_language or "").split(",")[0].split(";")[0].strip().replace("_", "-")
    for part in first.split("-")[1:]:
        if len(part) == 2 and part.isalpha():
            return part.upper()
    return ""


def spell(accept_language, british, american, ize=False):
    """The spelling for this reader: american when their region uses it, else british."""
    return american if region(accept_language) in (IZE_REGIONS if ize else AMERICAN_REGIONS) else british
