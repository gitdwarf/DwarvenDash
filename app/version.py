"""
The DwarvenDash version, from one place: the VERSION file next to this
module (semantic versioning, MAJOR.MINOR.PATCH). Everything that shows
or reports a version reads it through here, nothing hardcodes one.
"""

import os

VERSION_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "VERSION")


def get_version():
    try:
        with open(VERSION_FILE) as f:
            return f.read().strip() or "unknown"
    except OSError:
        return "unknown"
