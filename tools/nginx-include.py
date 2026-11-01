#!/usr/bin/env python3
"""
DwarvenDash: make sure nginx.conf loads the conf.d directory.

One job. Debian keeps sites in sites-available/ and loads conf.d/*.conf by default. Slackware, Arch and the
nginx.org packages have no sites-available/ and may not load conf.d either (Slackware ships a nginx.conf with
its own server block and no include at all), so a file placed in conf.d does nothing until nginx.conf says
include conf.d/*.conf; inside its http block. install.sh uses this to check for that line and to add it.

  nginx-include.py check <nginx.conf>               prints present, missing or nohttp
  nginx-include.py add <nginx.conf> <include path>  adds "include <path>;" as the last line of the http block,
                                                    prints added, present or nohttp

Nothing else in the file is touched. Comments and quoted strings are skipped when looking for braces, so a
"}" in either does not end the http block early. Standard library only.
"""

import os
import re
import sys
import tempfile

INCLUDES_CONF_D = re.compile(r"(?<![\w./-])include\s+[^;{}]*conf\.d/\*(?:\.conf)?\s*;")


def blank_comments(text):
    """The same text with every comment turned into spaces, so offsets still line up with the original."""
    out = []
    i = 0
    quote = None
    while i < len(text):
        c = text[i]
        if quote:
            out.append(c)
            if c == "\\" and i + 1 < len(text):
                out.append(text[i + 1])
                i += 1
            elif c == quote:
                quote = None
        elif c in "'\"":
            quote = c
            out.append(c)
        elif c == "#":
            while i < len(text) and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        else:
            out.append(c)
        i += 1
    return "".join(out)


def find_http_block(text):
    """(offset of the "{" that opens the http block, offset of the "}" that closes it), or None."""
    bare = blank_comments(text)
    depth = 0
    quote = None
    word_start = 0
    opened = None
    i = 0
    while i < len(bare):
        c = bare[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "{":
            if depth == 0 and opened is None and bare[word_start:i].strip() == "http":
                opened = i
            depth += 1
            word_start = i + 1
        elif c == "}":
            depth -= 1
            if depth == 0 and opened is not None:
                return opened, i
            word_start = i + 1
        elif c == ";":
            word_start = i + 1
        i += 1
    return None


def has_include(text):
    """True when the http block already includes conf.d/*.conf (or conf.d/*)."""
    block = find_http_block(text)
    if block is None:
        return False
    return INCLUDES_CONF_D.search(blank_comments(text)[block[0]:block[1]]) is not None


def add_include(text, path):
    """The text with "include <path>;" added as the last line of the http block. Raises ValueError without one."""
    block = find_http_block(text)
    if block is None:
        raise ValueError("no http block")
    close = block[1]
    line_start = text.rfind("\n", 0, close) + 1
    line = f"    include {path};\n"
    if text[line_start:close].strip() == "":
        return text[:line_start] + line + text[line_start:]
    return text[:close].rstrip(" \t") + "\n" + line + text[close:]


def _write(path, text):
    """Replace the file with the same permissions and owner, never leaving it half written."""
    info = os.stat(path)
    handle, temp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix=".nginx-include-")
    try:
        with os.fdopen(handle, "w") as f:
            f.write(text)
        os.chmod(temp, info.st_mode & 0o7777)
        try:
            os.chown(temp, info.st_uid, info.st_gid)
        except OSError:
            pass
        os.replace(temp, path)
    except BaseException:
        if os.path.exists(temp):
            os.unlink(temp)
        raise


def main(argv):
    if len(argv) == 2 and argv[0] == "check":
        with open(argv[1]) as f:
            text = f.read()
        print("present" if has_include(text) else "missing" if find_http_block(text) else "nohttp")
        return 0
    if len(argv) == 3 and argv[0] == "add":
        with open(argv[1]) as f:
            text = f.read()
        if find_http_block(text) is None:
            print("nohttp")
            return 0
        if has_include(text):
            print("present")
            return 0
        _write(argv[1], add_include(text, argv[2]))
        print("added")
        return 0
    print("usage: nginx-include.py check FILE | add FILE INCLUDE_PATH", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
