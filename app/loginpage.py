"""
The sign-in page.

One job: turn "where were they going" and "did the last try fail" into the
HTML of the login form. No logic about passwords or sessions lives here, and
no JavaScript runs on the page, so it is safe to serve to anyone.

The look follows the dashboard's default theme, and the light scheme when the
browser asks for it. The form fields carry the usual autocomplete names so a
password manager fills them, which the browser's own Basic login box never
allowed properly.
"""

import html

import logo
import spelling

# Sent with the page. Nothing may be loaded from anywhere, the form may only
# post back here, and the page may not be framed (clickjacking a login form).
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}

_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark light">
<title>Sign in - DwarvenDash</title>
<style>
:root { --bg:#101214; --panel:#181b1e; --border:#2a2f33; --text:#cfd6d9; --dim:#7d888d; --chrome:#7fd1d6; --input:#20242a; --bad:#d1605f; }
@media (prefers-color-scheme: light) {
  :root { --bg:#eef1f2; --panel:#fbfcfc; --border:#c9d1d4; --text:#22292c; --dim:#5d6a70; --chrome:#1f8a93; --input:#e4e9eb; --bad:#b03a39; }
}
* { box-sizing: border-box; }
body { margin:0; min-height:100vh; display:grid; place-items:center; background:var(--bg); color:var(--text);
       font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size:14px; }
main { width:min(360px, calc(100vw - 32px)); }
.brand { display:flex; align-items:center; gap:10px; justify-content:center; margin-bottom:18px;
         letter-spacing:.3em; font-weight:bold; font-size:15px; }
.brand svg { width:30px; height:30px; fill:none; stroke-width:4; stroke-linecap:round; }
.brand .mark-track { stroke:var(--border); } .brand .mark-lit { stroke:var(--chrome); } .brand .mark-needle { stroke:var(--text); stroke-width:3; } .brand .mark-anvil { fill:var(--text); stroke:none; }
form { background:var(--panel); border:1px solid var(--border); border-radius:4px; padding:18px; display:grid; gap:12px; }
label { display:grid; gap:4px; color:var(--dim); font-size:12px; }
input[type=text], input[type=password] { font:inherit; color:var(--text); background:var(--input); border:1px solid var(--border);
       border-radius:3px; padding:8px 9px; }
input:focus-visible, button:focus-visible { outline:2px solid var(--chrome); outline-offset:1px; }
button { font:inherit; font-weight:bold; color:var(--bg); background:var(--chrome); border:0; border-radius:3px; padding:9px; cursor:pointer; }
.error { color:var(--bad); font-size:13px; margin:0; }
.note { color:var(--dim); font-size:12px; text-align:center; margin:12px 0 0; }
</style>
</head>
<body>
<main>
  <div class="brand">
    __LOGO__
    DWARVENDASH
  </div>
  <form method="post" action="/login" id="login-form">
    __ERROR__
    <label>Username
      <input type="text" name="username" id="username" autocomplete="username" autocapitalize="none" spellcheck="false" required autofocus>
    </label>
    <label>Password
      <input type="password" name="password" id="password" autocomplete="current-password" required>
    </label>
    <input type="hidden" name="next" value="__NEXT__">
    <button type="submit">Sign in</button>
  </form>
  <p class="note">__NOTE__ accounts only</p>
</main>
</body>
</html>
"""


def render(next_path="/", failed=False, accept_language=""):
    """The login page as bytes. next_path is escaped, it came from a URL; accept_language picks Authorised or Authorized."""
    error = '<p class="error" id="login-error" role="alert">Sign in failed. Check the username and password.</p>' if failed else ""
    page = _PAGE.replace("__LOGO__", logo.svg("mark")).replace("__NOTE__", spelling.spell(accept_language, "Authorised", "Authorized", ize=True)).replace("__ERROR__", error).replace("__NEXT__", html.escape(next_path, quote=True))
    return page.encode("utf-8")
