"""
DwarvenDash app provisioning core.

Mantra #1: one place for this logic, not two. Both the admin-run CLI
tool (tools/dwarven-provision.py) and the automatic self-service
endpoint (authcheck.py's /provision-app) import this rather than each
having their own copy.

Two separate concerns live here, deliberately kept distinct:
  - "Registering" an app: an admin, once, says "this app exists, here's
    how to run an instance of it." No specific user involved yet.
  - "Provisioning" an app for a user: given a registered app and a
    real system account, assign that user their own private port and
    instance, wired into nginx, completely separate from anyone else's.

Registering happens once per app, ever. Provisioning happens once per
(app, user) pair, whenever that specific user actually chooses to add
it from their own dashboard, not automatically for everyone the moment
an app is registered.
"""

import glob
import hashlib
import json
import os
import pwd
import re
import shlex
import shutil
import signal
import stat
import subprocess
import time
import sys

# The environment override exists so the test suite can run a real server against a
# throwaway port map instead of the machine's own.
PORT_MAP_DIR = os.environ.get("DWARVENDASH_PORT_MAP_DIR", "/etc/dwarvendash/ports")
POLICY_DIR = "/etc/dwarvendash/app-policies"
SYSTEMD_UNIT_DIR = "/etc/systemd/system"
SYSVINIT_RC_DIR = "/etc/rc.d"
RC_LOCAL_PATH = "/etc/rc.d/rc.local"
# Files that start things at boot on a sysvinit box. Slackware's rc.M,
# rc.S and rc.local, plus the common non-Slackware rc.local location.
SYSVINIT_BOOT_RUNNERS = ["/etc/rc.d/rc.local", "/etc/rc.d/rc.M",
                         "/etc/rc.d/rc.S", "/etc/rc.local"]
# Runlevel directories holding S<NN><name> start links (Debian-style
# and RedHat-style layouts).
SYSVINIT_RUNLEVEL_DIR_GLOBS = ["/etc/rc?.d", "/etc/rc.d/rc?.d", "/etc/rcS.d"]
NGINX_MAPS_FILE = "/etc/nginx/conf.d/dwarvendash-maps.conf"
NGINX_APPS_DIR = "/etc/nginx/dwarvendash-apps"
NGINX_PORTS_DIR = "/etc/nginx/dwarvendash-ports"
NGINX_GATE_FILE = "/etc/nginx/dwarvendash-gate.conf"
NGINX_SITE_DIRS = ("/etc/nginx/sites-available", "/etc/nginx/conf.d")

# IANA's Dynamic and/or Private Ports range (RFC 6335): the one band
# IANA guarantees is never handed out to any registered service. Every
# other range below 49152 has real, if scattered, assignments in it.
PORT_RANGE_START = 49152
PORT_RANGE_SIZE = 65536 - PORT_RANGE_START  # 16384 ports


def detect_init_system():
    """
    The standard, portable check: systemd creates /run/systemd/system as
    part of its own boot process. Its absence means some other init is
    running the show, sysvinit on Slackware, OpenRC, runit, whatever.
    We don't need to know which, only that it isn't systemd.
    """
    if os.path.isdir("/run/systemd/system"):
        return "systemd"
    return "sysvinit"


# ---------------------------------------------------------------------
# Registration: admin says "this app exists," once, ever, per app.
# ---------------------------------------------------------------------

def unregister_app(app):
    """
    The admin-level, whole-app undo of register_app_policy: not just
    "this app is no longer in the catalog" but a real teardown of
    everything it left behind. Deliberately reuses
    deprovision_app_for_user() for every user who currently has an
    instance, the exact same real teardown the dashboard's own remove
    button uses, so nothing is left silently running just because it's
    no longer listed anywhere. Same principle David corrected the
    per-user version on: unregistered isn't done unless it's actually
    stopped, not just hidden from the catalog.

    Idempotent: safe to call on an app that's partially set up, already
    gone, or was never fully registered in the first place, every step
    tolerates "already gone."
    """
    assignments = load_port_map(app)
    deprovisioned = [
        deprovision_app_for_user(app, username, reload=False) for username in list(assignments)
    ]

    port_map_path = os.path.join(PORT_MAP_DIR, f"{app}.map")
    if os.path.isfile(port_map_path):
        os.remove(port_map_path)

    map_removed = _remove_map_block(app)
    location_removed = _remove_location_block(app)
    nginx_reloaded = True
    if deprovisioned or map_removed or location_removed:
        nginx_reloaded = validate_and_reload_nginx()

    policy_path = os.path.join(POLICY_DIR, f"{app}.json")
    policy_removed = os.path.isfile(policy_path)
    if policy_removed:
        os.remove(policy_path)

    return {
        "app": app,
        "users_deprovisioned": deprovisioned,
        "map_removed": map_removed,
        "location_removed": location_removed,
        "nginx_reloaded": nginx_reloaded,
        "policy_removed": policy_removed,
    }


def _remove_map_block(app):
    """
    Undo of ensure_map_block: strips this app's block back out of the
    shared maps file. Tolerates the file, or this app's block within
    it, already being gone.
    """
    if not os.path.isfile(NGINX_MAPS_FILE):
        return False
    var = nginx_var_name(app)
    with open(NGINX_MAPS_FILE) as f:
        content = f.read()
    pattern = re.compile(
        r"map \$auth_user \$" + re.escape(var) + r"_port \{[^}]*\}\n*"
    )
    new_content, count = pattern.subn("", content)
    if count == 0:
        return False
    with open(NGINX_MAPS_FILE, "w") as f:
        f.write(new_content)
    return True


def _remove_location_block(app):
    """Undo of ensure_location_block. Tolerates already being gone."""
    removed = False
    for directory in (NGINX_APPS_DIR, NGINX_PORTS_DIR):
        path = os.path.join(directory, f"{app}.conf")
        if os.path.isfile(path):
            os.remove(path)
            removed = True
    return removed


PREFIX_MODES = ("strip", "keep", "script-name", "own-port")


def check_public_port(public_port):
    """A port an own-port app can be served on, or a ValueError. Checked everywhere one is used, so a bad one never reaches nginx."""
    if not isinstance(public_port, int) or isinstance(public_port, bool) or not 1024 <= public_port <= 65535:
        raise ValueError("own-port needs a public port between 1024 and 65535")
    return public_port


def register_app_policy(app, base_port_seed, url_prefix, exec_template, prefix_mode="strip", public_port=None):
    """
    Writes the one-time "this app is available to the group" record.
    Idempotent: re-registering the same app just overwrites its policy
    with whatever was just given, no error, no special-casing needed
    for "already registered."
    """
    os.makedirs(POLICY_DIR, exist_ok=True)
    path = os.path.join(POLICY_DIR, f"{app}.json")
    policy = {
        "app": app,
        "base_port_seed": base_port_seed,
        "url_prefix": url_prefix,
        "exec_template": exec_template,
    }
    if prefix_mode not in PREFIX_MODES:
        raise ValueError(f"prefix_mode must be one of {PREFIX_MODES}, not {prefix_mode!r}")
    if prefix_mode != "strip":
        policy["prefix_mode"] = prefix_mode  # only written when not the default, older policies read the same
    if prefix_mode == "own-port":
        policy["public_port"] = check_public_port(public_port)
    with open(path, "w") as f:
        json.dump(policy, f, indent=2)
    return path


def list_registered_apps():
    """Every app an admin has ever registered for the group."""
    if not os.path.isdir(POLICY_DIR):
        return []
    apps = []
    for name in os.listdir(POLICY_DIR):
        if name.endswith(".json"):
            apps.append(name[: -len(".json")])
    return sorted(apps)


def list_port_mapped_apps():
    """Every app that has a port map file, registered or not."""
    if not os.path.isdir(PORT_MAP_DIR):
        return []
    return sorted(n[: -len(".map")] for n in os.listdir(PORT_MAP_DIR) if n.endswith(".map"))


def get_app_policy(app):
    path = os.path.join(POLICY_DIR, f"{app}.json")
    if not os.path.isfile(path):
        return None
    with open(path) as f:
        return json.load(f)


# ---------------------------------------------------------------------
# Requiring a pre-existing service file: the gate that keeps this from
# registering something nonsensical (sshd, cron, anything that isn't
# genuinely meant to run as a standalone background service), and the
# source both the default port and the exec template get derived from
# whenever possible, rather than asking the admin to hand-craft both.
# ---------------------------------------------------------------------

def find_existing_service_file(app):
    """
    Existence alone is the real signal here: nobody ships a systemd
    unit for a GUI-only program, so a service file existing at all
    already means "this was built to run headless as a background
    service," which is exactly what qualifies something to become a
    per-user DwarvenDash app (qbittorrent-nox, for instance, having its
    own unit, versus plain qbittorrent, the desktop GUI build, which
    never would).

    Checks both a flat unit (`{app}.service`) and the systemd
    "template unit" convention (`{app}@.service`, instantiated per
    caller as `{app}@someuser.service`), the latter being how real
    distro packaging actually ships multi-user daemons meant to run
    once per person, not once per system. Confirmed by testing: the
    real Debian/Ubuntu `qbittorrent-nox` package (the very app this
    whole tool uses as its running example) ships ONLY
    `qbittorrent-nox@.service`, no flat unit at all. Before this fix,
    `--register-only --app qbittorrent-nox` failed outright with "no
    service file found" on a completely standard, correctly
    apt-installed box, the single most obvious first thing anyone
    would try.
    """
    if detect_init_system() == "systemd":
        candidates = []
        for directory in ("/etc/systemd/system", "/lib/systemd/system",
                           "/usr/lib/systemd/system"):
            candidates.append(f"{directory}/{app}.service")
            candidates.append(f"{directory}/{app}@.service")
    else:
        candidates = [
            f"/etc/rc.d/rc.{app}",
            f"/etc/rc.d/{app}",
            f"/etc/init.d/{app}",
        ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def sysvinit_boot_references(service_file_path):
    """
    Every place a sysvinit boot runner starts this script: lines in the
    boot runner files (rc.local, rc.M, ...) that name it, plus runlevel
    start links (S<NN><name>). Returns a list of human-readable strings,
    empty when nothing starts it at boot. Read-only, no side effects.

    The name match is bounded on both sides so DwarvenDash's own
    generated per-user scripts (rc.dwarvendash-<app>-<user>, which also
    sit in rc.local) are never mistaken for the original service. An
    init.d name like `qbittorrent-nox` appears INSIDE
    `rc.dwarvendash-qbittorrent-nox-david`, so a plain substring match
    would report the original as enabled the moment any user had an
    instance.
    """
    name = os.path.basename(service_file_path)
    bounded = re.compile(rf"(?<![\w.-]){re.escape(name)}(?![\w.-])")
    refs = []

    for runner in SYSVINIT_BOOT_RUNNERS:
        try:
            with open(runner) as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        for line in lines:
            code = line.strip()
            if code and not code.startswith("#") and bounded.search(code):
                refs.append(f"{runner}: {code}")

    for pattern in SYSVINIT_RUNLEVEL_DIR_GLOBS:
        for directory in glob.glob(pattern):
            try:
                entries = os.listdir(directory)
            except OSError:
                continue
            for entry in entries:
                if re.fullmatch(rf"S\d+{re.escape(name)}", entry):
                    refs.append(f"{directory}/{entry}")
    return sorted(refs)


def _sysvinit_is_enabled(service_file_path):
    """
    Enabled at boot means the script can actually run (executable bit,
    which is also how Slackware's rc.M decides) AND something at boot
    names it. Executable alone is not enough: a custom rc.<app> that no
    runner mentions never starts at boot.
    """
    if not os.access(service_file_path, os.X_OK):
        return False
    return bool(sysvinit_boot_references(service_file_path))


def _sysvinit_is_running(service_file_path):
    """
    Asks the script itself, but only if it declares a `status` handler.
    Running an unknown script with an argument it does not understand
    can start the service instead of reporting on it, so no handler
    means no probe. Exit 0 is the LSB "running" code.
    """
    try:
        with open(service_file_path) as f:
            text = f.read()
    except OSError:
        return False
    if not re.search(r"^\s*status\b[^\n]*\)", text, re.MULTILINE):
        return False
    try:
        result = subprocess.run(
            [service_file_path, "status"], capture_output=True, timeout=10,
            stdin=subprocess.DEVNULL, cwd="/",
        )
    except (subprocess.TimeoutExpired, OSError):
        return False
    return result.returncode == 0


def check_existing_service_running(service_file_path, init_system=None):
    """
    Checks whether the ORIGINAL, pre-DwarvenDash service (the one just
    found by find_existing_service_file, used purely as proof it's
    meant to run headless) is currently active and/or enabled as a
    real, single, shared system service. Once an app is registered
    with DwarvenDash, that original unit is superseded, every real
    instance is per-user from then on, generated separately by
    provision_app_for_user with its own distinct unit name. Left
    running, the old one is redundant at best, actively confusing at
    worst (two processes for the same app, unclear which one anything
    is actually talking to). Purely informational here, deciding
    whether to touch it is the caller's call, not this function's.

    systemd: `systemctl is-active` / `is-enabled`.
    sysvinit: see _sysvinit_is_enabled and _sysvinit_is_running. The
    enabled check is static file inspection. The running check only
    probes scripts that declare a `status` handler, so a script without
    one reports not running even if it is, and the caller still offers
    to stop it whenever it is enabled at boot.

    Returns (is_active, is_enabled), both False if this can't be
    determined (systemctl unavailable, or genuinely inactive/disabled).
    """
    if init_system is None:
        init_system = detect_init_system()
    if init_system != "systemd":
        return _sysvinit_is_running(service_file_path), _sysvinit_is_enabled(service_file_path)

    unit_name = os.path.basename(service_file_path)
    try:
        active_result = subprocess.run(
            ["systemctl", "is-active", unit_name],
            capture_output=True, text=True, timeout=10,
        )
        enabled_result = subprocess.run(
            ["systemctl", "is-enabled", unit_name],
            capture_output=True, text=True, timeout=10,
        )
    except (subprocess.TimeoutExpired, OSError):
        return False, False

    is_active = active_result.stdout.strip() == "active"
    is_enabled = enabled_result.stdout.strip() == "enabled"
    return is_active, is_enabled


def stop_and_disable_existing_service(service_file_path, init_system=None):
    """
    The actual undo, once the admin's confirmed it. Only ever touches
    the one service named, never anything per-user, never anything this
    app's own DwarvenDash-generated instances use.

    systemd: `systemctl disable --now`, same as used throughout this
    file for DwarvenDash's own generated units.

    sysvinit: runs `<script> stop`, then removes the executable bit,
    the standard Slackware way to disable an rc script and reversible
    with chmod +x. A non-zero exit from `stop` is tolerated (a script
    that is already stopped often exits non-zero), a timeout or an
    unrunnable script is not. The script is left in place, and any boot
    runner line still naming it is left for the admin, those are their
    own files.
    """
    if init_system is None:
        init_system = detect_init_system()

    if init_system == "systemd":
        unit_name = os.path.basename(service_file_path)
        result = subprocess.run(
            ["systemctl", "disable", "--now", unit_name],
            capture_output=True, text=True, timeout=15,
        )
        return result.returncode == 0

    try:
        subprocess.run([service_file_path, "stop"], capture_output=True,
                       timeout=30, stdin=subprocess.DEVNULL, cwd="/")
        mode = os.stat(service_file_path).st_mode
        os.chmod(service_file_path, mode & ~(stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))
    except (subprocess.TimeoutExpired, OSError):
        return False
    return True


def parse_exec_start(service_file_path):
    """
    Only reliable for systemd units, ExecStart= is a documented,
    standard key. sysvinit has no equivalent convention (scripts vary
    too much to reliably find "the" invocation line), the file's
    existence is still required there, but its content isn't parsed,
    --exec-template must be given explicitly on non-systemd boxes.
    """
    with open(service_file_path) as f:
        for line in f:
            line = line.strip()
            if line.startswith("ExecStart="):
                return line[len("ExecStart="):].strip()
    return None


def derive_port_and_template(exec_start):
    """
    Looks for exactly one standalone numeric token in a plausible port
    range within the command line. Real qbittorrent-nox units, for
    instance, commonly look like:
      ExecStart=/usr/bin/qbittorrent-nox --webui-port=8099 -d
    but just as commonly carry no port at all:
      ExecStart=/usr/bin/qbittorrent-nox
    with the port configured in the app's own persisted config file
    instead. Only the first shape can be auto-derived, returns
    (None, None) honestly rather than guessing when there's nothing
    reliable to find, or when more than one candidate makes the actual
    port ambiguous.
    """
    matches = re.findall(r"\b(\d{2,5})\b", exec_start)
    plausible = [int(m) for m in matches if 1 <= int(m) <= 65535]
    if len(plausible) != 1:
        return None, None
    port = plausible[0]
    template = re.sub(rf"\b{port}\b", "{port}", exec_start, count=1)
    return port, template


def build_exec_template_from_existing(exec_start, port_flag):
    """
    Builds a full exec_template by reusing the REAL, already-read
    ExecStart= from the app's own existing service file, only asking
    the operator for the one piece that genuinely can't be derived:
    how this particular binary takes a port. Deliberately does not ask
    for the binary path again, it's already sitting right there in a
    file DwarvenDash already found and is about to verify exists,
    retyping it by hand is a real opportunity for a typo to silently
    register a DIFFERENT binary than the one actually installed and
    proven to run, exactly the class of mistake reading the real
    service file in the first place was supposed to prevent.
    """
    return f"{exec_start} {port_flag}".strip()


def compute_base_port_seed(app):
    """
    Only ever used as a hash seed (see compute_port), never a literal
    bind port for anyone, its actual value has zero functional meaning
    on its own, same reasoning as compute_port itself, just one level
    up: existing purely so re-registering the same app, even on a
    different box, deterministically lands on the same seed both
    times, not because that specific number needs to mean anything.
    """
    digest = hashlib.sha256(app.encode("utf-8")).digest()
    offset = int.from_bytes(digest[:4], "big") % PORT_RANGE_SIZE
    return PORT_RANGE_START + offset


def prefer_web_facing(candidates):
    """
    Second-pass tiebreaker over an already port-shaped candidate list:
    when more than one flag looks like it sets A port, but only one of
    them ALSO looks like it's the one a browser would actually reach
    (its flag name or description mentions "web", "http", or "www"),
    that's not really a coin flip anymore. Self-hosted daemons that
    expose both a WebUI and something else (a torrenting port, a debug
    port, a metrics port) overwhelmingly name the browser-facing one
    with exactly this kind of token, precisely because that's the
    established convention for telling them apart in their own --help
    text, the same text this is reading. Only acts when it narrows to
    EXACTLY one: if two candidates both look web-facing, that's still
    a genuine decision, not something to guess at, same principle as
    everywhere else here, just applied a second time with a sharper
    signal than "mentions port" alone.
    """
    web_word = re.compile(r"web|http|www", re.IGNORECASE)
    matches = [
        c for c in candidates
        if web_word.search(c[0]) or web_word.search(c[1])
    ]
    return matches[0] if len(matches) == 1 else None


def suggest_port_flags(exec_start, timeout=5):
    """
    Runs the REAL command's own --help and scrapes it for flags that
    look like they set a port, so the operator is picking from what
    the software itself actually says, not composing a flag from
    memory or a guess. Deliberately suggestion-only, never auto-
    applied: some binaries have more than one port-shaped flag (a
    WebUI port and a separate torrenting/data port are common, telling
    them apart is a judgment call about what "the port DwarvenDash
    should route browsers to" actually means for THIS app, not
    something safe to guess between silently).

    Takes the FULL exec_start, not just its first token, and appends
    --help to the WHOLE thing rather than running only the first word
    with --help. This matters for any service launched through a
    wrapper script, not a rare case: Jackett's own officially-
    documented systemd unit is `/bin/sh /path/jackett_launcher.sh`,
    confirmed for real against the actual released binary that running
    only `sh --help` fails outright (generic shell usage, an error even),
    while running the full `sh jackett_launcher.sh --help` correctly
    forwards through the wrapper (which passes "$@" straight through)
    and reaches Jackett's own real --help output.

    Returns a list of (flag, description) tuples, in the order --help
    printed them, empty if the command doesn't support --help, doesn't
    exit promptly, or genuinely doesn't mention anything port-shaped.
    A short timeout and a hard kill on expiry are both deliberate: this
    executes a real, foreign command as part of registration, --help
    should be side-effect-free and return instantly by convention, but
    that's a convention, not a guarantee, for something this tool
    didn't write. Timing out and returning nothing is the safe failure
    mode, not hanging registration indefinitely.
    """
    try:
        tokens = shlex.split(exec_start) + ["--help"]
        result = subprocess.run(
            tokens,
            capture_output=True, text=True, timeout=timeout,
        )
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return []

    output = (result.stdout or "") + (result.stderr or "")
    port_word = re.compile(r"\bport\b", re.IGNORECASE)
    candidates = []
    seen = set()
    for line in output.splitlines():
        stripped = line.strip()
        if not stripped.startswith("-"):
            continue
        # A leading run of one or more flag tokens, comma-separated,
        # e.g. "-p, --Port", "--webui-port=<port>", "-h, --help". Many
        # real --help implementations (CommandLine.dll, the one
        # Jackett's own real binary uses, confirmed by testing against
        # it directly, is one of many) print a short AND a long form
        # together on one line, not just a single flag. Only checking
        # the first token, as an earlier version of this did, silently
        # missed the long form entirely (it ends up sitting in the
        # "description" half instead), which is exactly the one that
        # actually matters here, --port-flag wants the descriptive
        # long form, not a bare "-p" that means nothing out of context.
        match = re.match(
            r"((?:-{1,2}[a-zA-Z][a-zA-Z0-9-]*(?:=?<[^>]*>)?,?\s*)+)(.*)",
            stripped,
        )
        if not match:
            continue
        flags_part, description = match.group(1), match.group(2).strip()
        flag_tokens = [
            re.split(r"[=<]", token, 1)[0].strip()
            for token in re.split(r",\s*", flags_part)
            if token.strip()
        ]
        # Checked against FLAG NAMES only, not the description text.
        # Confirmed by testing before relying on this: a flag like
        # "--log-level" whose description happens to mention "port" in
        # unrelated prose ("useful when debugging port conflicts") is
        # not itself a port flag, matching the description text would
        # have wrongly pulled it in as a candidate.
        port_flags = [f for f in flag_tokens if port_word.search(f)]
        if not port_flags:
            continue
        # Prefer the longest form found (typically the long, self-
        # documenting one, "--Port" over "-p") as the one actually
        # worth suggesting, a bare short flag means nothing to
        # someone reading the suggestion out of context.
        flag = max(port_flags, key=len)
        if flag in seen:
            continue
        seen.add(flag)
        candidates.append((flag, description))
    return candidates


_SHELL_INTERPRETERS = {"sh", "bash", "dash", "zsh", "ksh"}


def verify_binary_exists(exec_start):
    """
    First whitespace-separated token in the command line is normally
    the actual executable, confirmed before registering anything,
    catching a typo or a missing install right here, rather than
    letting it surface later as a confusing failure for whichever user
    tries to add it.

    When that first token is a shell interpreter, checking it is
    nearly meaningless, /bin/sh always exists on any real box. Plenty
    of real, official services are launched this way, not a Jackett
    quirk: Jackett's OWN officially-documented, install-script-
    generated systemd unit uses exactly this shape
    (`/bin/sh /opt/Jackett/jackett_launcher.sh`), and confirmed by
    downloading the real release and reading its real install script.
    The thing actually worth confirming exists there is the SCRIPT
    being run, not the interpreter running it.
    """
    if not exec_start:
        return False
    tokens = shlex.split(exec_start)
    if not tokens:
        return False
    binary = tokens[0]
    if os.path.basename(binary) in _SHELL_INTERPRETERS and len(tokens) > 1:
        target = tokens[1]
        return os.path.isfile(target) and os.access(target, os.R_OK)
    if os.path.isfile(binary) and os.access(binary, os.X_OK):
        return True
    return shutil.which(binary) is not None


# ---------------------------------------------------------------------
# Port assignment: one deterministic, collision-checked port per
# (app, user) pair.
# ---------------------------------------------------------------------

def compute_port(app, base_port_seed, uid, username):
    """
    Deterministic, not random: same (app, base_port_seed, uid, username)
    always produces the same port, so this can be re-run idempotently
    without needing to consult prior state to know what it should
    produce. Muxing in base_port_seed, uid, AND username means guessing
    the output requires knowing all three, not just one.
    """
    key = f"{app}:{base_port_seed}:{uid}:{username}".encode("utf-8")
    digest = hashlib.sha256(key).digest()
    offset = int.from_bytes(digest[:4], "big") % PORT_RANGE_SIZE
    return PORT_RANGE_START + offset


def load_port_map(app):
    path = os.path.join(PORT_MAP_DIR, f"{app}.map")
    assignments = {}  # username -> port
    if os.path.isfile(path):
        with open(path) as f:
            for line in f:
                line = line.strip().rstrip(";")
                if not line:
                    continue
                user, port = line.split()
                assignments[user] = int(port)
    return assignments


def save_port_map(app, assignments):
    os.makedirs(PORT_MAP_DIR, exist_ok=True)
    path = os.path.join(PORT_MAP_DIR, f"{app}.map")
    with open(path, "w") as f:
        for user, port in sorted(assignments.items()):
            f.write(f"{user} {port};\n")
    return path


def user_already_provisioned(app, username):
    return username in load_port_map(app)


def assign_port(app, base_port_seed, uid, username):
    """
    Compute the deterministic port, then check it against every already
    assigned port for this app (not just this user's own prior entry),
    bumping forward one at a time on collision, wrapping back into the
    IANA dynamic range if the bump runs off the top of it. Collisions
    are rare at the scale a single self-hosted box operates at, but
    checked anyway rather than assumed away.
    """
    assignments = load_port_map(app)

    if username in assignments:
        return assignments[username], assignments  # already provisioned

    port = compute_port(app, base_port_seed, uid, username)
    taken = set(assignments.values())
    while port in taken:
        port += 1
        if port >= PORT_RANGE_START + PORT_RANGE_SIZE:
            port = PORT_RANGE_START

    assignments[username] = port
    return port, assignments


# ---------------------------------------------------------------------
# Init artifact generation: systemd unit or sysvinit rc script.
# ---------------------------------------------------------------------

SYSTEMD_UNIT_TEMPLATE = """[Unit]
Description=DwarvenDash-managed {app} for {username}
After=network.target

[Service]
Type=exec
User={username}
ExecStart={exec_start}
Restart=on-failure

[Install]
WantedBy=multi-user.target
"""

SYSVINIT_RC_TEMPLATE = """#!/bin/sh
# DwarvenDash-managed {app} for {username}
# Generated, not hand-maintained, re-run the provisioner to regenerate.

PIDFILE="/var/run/dwarvendash-{app}-{username}.pid"
EXEC_START="{exec_start}"
RUN_AS="{username}"

start() {{
    if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
        echo "{app} ({username}) already running"
        return 0
    fi
    setsid su -s /bin/sh -c "exec $EXEC_START" "$RUN_AS" \
        >> /var/log/dwarvendash-{app}-{username}.log 2>&1 < /dev/null &
    echo $! > "$PIDFILE"
    echo "Started {app} for {username}"
}}

# PID and everything below it. Children re-parent to init the moment their
# parent dies, so the tree is collected before anything is signalled.
tree() {{
    echo "$1"
    for child in $(pgrep -P "$1" 2>/dev/null); do
        tree "$child"
    done
}}

any_alive() {{
    for p in "$@"; do
        kill -0 "$p" 2>/dev/null && return 0
    done
    return 1
}}

stop() {{
    if [ -f "$PIDFILE" ]; then
        # The pidfile holds su. The app is a descendant of it, often behind a
        # wrapper script (Jackett's launcher is one), and su starts it in a
        # session of its own, so signalling that one pid, or its group, would
        # leave the app running with nothing managing it. Stop the whole tree,
        # and force it only if it will not go.
        PIDS="$(tree "$(cat "$PIDFILE")")"
        kill -s TERM $PIDS 2>/dev/null
        n=0
        while [ "$n" -lt 10 ] && any_alive $PIDS; do
            sleep 1
            n=$((n + 1))
        done
        any_alive $PIDS && kill -s KILL $PIDS 2>/dev/null
        rm -f "$PIDFILE"
        echo "Stopped {app} for {username}"
    fi
}}

case "$1" in
    start) start ;;
    stop) stop ;;
    restart) stop; sleep 1; start ;;
    *) echo "Usage: $0 {{start|stop|restart}}"; exit 1 ;;
esac
"""


def user_home(username):
    """The account's real home directory, or "/" if it has none to find."""
    try:
        return pwd.getpwnam(username).pw_dir
    except KeyError:
        return "/"


def render_exec_template(template, port, username):
    """
    The one place a registered start command becomes a real one for a user.
    {port} is that user's own port. {home} is that user's home directory,
    for apps whose default data folder is system-wide and not writable by
    a user (Radicale wants /var/lib/radicale, and a per-user instance has
    to be pointed at a folder of its own, for example
    --storage-filesystem-folder={home}/.local/share/radicale). Written out
    in full here, not left as $HOME, because the generated start-up file
    runs as root and would expand it to root's home.
    """
    return template.format(port=port, home=user_home(username))


def generate_init_artifact(app, username, exec_start, init_system):
    if init_system == "systemd":
        path = os.path.join(SYSTEMD_UNIT_DIR, f"dwarvendash-{app}-{username}.service")
        content = SYSTEMD_UNIT_TEMPLATE.format(
            app=app, username=username, exec_start=exec_start
        )
    else:
        path = os.path.join(SYSVINIT_RC_DIR, f"rc.dwarvendash-{app}-{username}")
        content = SYSVINIT_RC_TEMPLATE.format(
            app=app, username=username, exec_start=exec_start
        )

    os.makedirs(os.path.dirname(path), exist_ok=True)

    with open(path, "w") as f:
        f.write(content)

    if init_system == "sysvinit":
        st = os.stat(path)
        os.chmod(path, st.st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

    return path


def start_and_enable(app, username, artifact_path, init_system):
    """
    Actually starts the service and makes it survive a reboot, not just
    generates the artifact, since the self-service path has no
    terminal for anyone to read follow-up instructions from. Best
    effort: failures are reported, never silently swallowed, but don't
    block login or the response, a broken app instance shouldn't lock
    someone out of the dashboard itself.
    """
    if init_system == "systemd":
        subprocess.run(["systemctl", "daemon-reload"], capture_output=True)
        result = subprocess.run(
            ["systemctl", "enable", "--now", f"dwarvendash-{app}-{username}"],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            print(f"Failed to start dwarvendash-{app}-{username}: {result.stderr}",
                  file=sys.stderr)
            return False
        return True
    else:
        result = subprocess.run([artifact_path, "start"], capture_output=True, text=True)
        if result.returncode != 0:
            print(f"Failed to start {artifact_path}: {result.stderr}", file=sys.stderr)
            return False
        _ensure_rc_local_entry(artifact_path)
        return True


def _ensure_rc_local_entry(artifact_path):
    """Same insert-before-exit-0 logic as install.sh's sysvinit path."""
    rc_local = RC_LOCAL_PATH
    line = f"{artifact_path} start"

    if not os.path.isfile(rc_local):
        with open(rc_local, "w") as f:
            f.write("#!/bin/sh\n")
        st = os.stat(rc_local)
        os.chmod(rc_local, st.st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

    with open(rc_local) as f:
        content = f.read()
    if line in content:
        return

    lines = content.splitlines()
    for i, existing in enumerate(lines):
        if existing.strip() == "exit 0":
            lines.insert(i, line)
            break
    else:
        lines.append(line)

    with open(rc_local, "w") as f:
        f.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------------
# nginx routing: one map block and one location file per app, ever,
# not per user.
# ---------------------------------------------------------------------

def nginx_var_name(app):
    """
    nginx variable names only permit [a-zA-Z0-9_], nothing else, not
    even a hyphen. App names are free-form (they come from real binary/
    package names, which commonly DO contain hyphens: qbittorrent-nox
    being the obvious example, the one this whole tool uses as its own
    running example throughout the README). Confirmed by testing: a
    map block declared as `$qbittorrent-nox_port` doesn't fail loudly,
    nginx parses it as the variable `$qbittorrent` followed by literal
    text `-nox_port`, `nginx -t` then rejects the whole config with
    "unknown \"qbittorrent\" variable". Because the map/location files
    are written to disk BEFORE validate_and_reload_nginx() runs, the
    live nginx process survives (reload is correctly refused), but the
    broken file stays on disk and fails `nginx -t` on any FUTURE full
    nginx start, silently turning a broken app registration into a
    guaranteed dashboard-wide outage on the next reboot or package
    upgrade. This exists purely to make a safe nginx variable
    identifier; app names, URLs, filenames, and port map entries all
    keep using the real, unsanitized app name everywhere else.
    """
    return re.sub(r"[^a-zA-Z0-9_]", "_", app)


# Maps every app location uses, shared by all apps and users, kept in the same
# managed maps file as the port maps. Each is (first line, whole block). A
# location file that names one of these variables without its map fails nginx -t,
# so provisioning calls ensure_shared_maps first.
SHARED_MAPS = (
    # WebSockets: "upgrade" when the browser asked for one, "close" otherwise.
    # Named so it cannot clash with the common $connection_upgrade an admin
    # may already have.
    ("map $http_upgrade $dd_connection_upgrade",
     "map $http_upgrade $dd_connection_upgrade {\n    default upgrade;\n    ''      close;\n}\n"),
    # The Authorization header an app may see. After a Basic login it is the
    # person's system password and is withheld. After a cookie login it is the
    # app's own (a bearer token, its own Basic) and is passed through.
    # $auth_method is set by the server block, see the nginx templates.
    ("map $auth_method $dd_app_authorization",
     "map $auth_method $dd_app_authorization {\n    default \"\";\n    cookie  $http_authorization;\n}\n"),
    # The Cookie header an app may see: the person's own, minus the DwarvenDash
    # session cookie. An app has no use for it, and a copy in an app's logs
    # or in a page it serves would be a way in. The name is session.COOKIE_NAME.
    ("map $http_cookie $dd_app_cookie",
     "map $http_cookie $dd_app_cookie {\n    default $http_cookie;\n"
     "    \"~^dwd_session=[^;]*;?\\s*(?<rest>.*)$\" $rest;\n"
     "    \"~^(?<head>.*?);\\s*dwd_session=[^;]*(?<tail>;.*)?$\" \"$head$tail\";\n}\n"),
)


def ensure_shared_maps():
    """
    Adds whichever shared maps are missing to the managed maps file, each once.
    Returns True if anything was added. Idempotent.
    """
    os.makedirs(os.path.dirname(NGINX_MAPS_FILE), exist_ok=True)
    existing = ""
    if os.path.isfile(NGINX_MAPS_FILE):
        with open(NGINX_MAPS_FILE) as f:
            existing = f.read()
    missing = [block for signature, block in SHARED_MAPS if signature not in existing]
    if not missing:
        return False
    with open(NGINX_MAPS_FILE, "a") as f:
        for block in missing:
            f.write(block + "\n")
    return True


def ensure_map_block(app):
    """
    One map block per app, not per user, new users of an already-
    provisioned app just get a new line in the .map file this block
    already includes, nginx picks it up on the next reload without
    this function ever needing to run again for them. Idempotent:
    checks for this app's block by its distinctive first line before
    appending, safe to call on every single provisioning run.
    """
    os.makedirs(os.path.dirname(NGINX_MAPS_FILE), exist_ok=True)

    var = nginx_var_name(app)
    signature = f"map $auth_user ${var}_port"

    if os.path.isfile(NGINX_MAPS_FILE):
        with open(NGINX_MAPS_FILE) as f:
            if signature in f.read():
                return False  # already present, nothing to do

    block = (
        f"map $auth_user ${var}_port {{\n"
        f"    default 0;\n"
        f"    include {PORT_MAP_DIR}/{app}.map;\n"
        f"}}\n\n"
    )
    with open(NGINX_MAPS_FILE, "a") as f:
        f.write(block)
    return True


def ensure_location_block(app, url_prefix, prefix_mode="strip", public_port=None):
    """
    One location file per app, not per user, same reasoning as the map
    block above. Uses the exact rewrite-before-variable-proxy_pass
    pattern proven necessary earlier: nginx does NOT auto-strip a
    location prefix when the proxy_pass target contains a variable,
    unlike a static proxy_pass target, so it has to be done explicitly.

    Deliberately does NOT gate the not-provisioned case with
    `if ($app_port = 0) { return 403; }`. That looks reasonable but is

    a real security bug: `return`, `if`, and `rewrite` all execute in
    nginx's early rewrite phase, which runs BEFORE the access phase
    where auth_request lives, and `return` finalizes the response
    immediately, skipping access-phase modules entirely, including the
    entire auth wall. Confirmed by testing: an unauthenticated request
    got a clean 200 through a location built that way, no credentials
    needed at all. Instead, the unmapped port (0) is left to fail
    naturally at proxy_pass, a real content-phase event that only
    happens after auth_request has already correctly run, and
    error_page turns that failure into a clean message, the same safe
    pattern already used for the auth wall's own 401 response.
    """
    path = os.path.join(NGINX_APPS_DIR, f"{app}.conf")
    content = location_content(app, url_prefix, prefix_mode, public_port)
    changed = False
    if prefix_mode == "own-port":
        changed = _write_if_changed(os.path.join(NGINX_PORTS_DIR, f"{app}.conf"), port_server_content(app, public_port))
    elif os.path.isfile(os.path.join(NGINX_PORTS_DIR, f"{app}.conf")):
        os.remove(os.path.join(NGINX_PORTS_DIR, f"{app}.conf"))  # the app left own-port mode
        changed = True
    if os.path.isfile(path):
        with open(path) as f:
            if f.read() == content:
                return changed  # already current, nothing more to do
        # DwarvenDash wrote this file, so DwarvenDash keeps it current.
        # An older one lacks later fixes (WebSocket upgrade, uploads,
        # not forwarding the login), and a second user of an app would
        # otherwise never get them.

    os.makedirs(NGINX_APPS_DIR, exist_ok=True)
    with open(path, "w") as f:
        f.write(content)
    return True


def _write_if_changed(path, content):
    """True when the file was written (new or different), False when it was already current."""
    if os.path.isfile(path):
        with open(path) as f:
            if f.read() == content:
                return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(content)
    return True


def site_listen_style():
    """
    How the main DwarvenDash site listens, read from the config that nginx is
    really using, so a server block for an app's own port can match it: with
    TLS or without, and the certificate lines to copy. Returns
    (tls_lines, ipv6). tls_lines is "" for a plain HTTP site.
    """
    for directory in NGINX_SITE_DIRS:
        if not os.path.isdir(directory):
            continue
        for name in sorted(os.listdir(directory)):
            path = os.path.join(directory, name)
            try:
                with open(path) as f:
                    text = f.read()
            except (OSError, UnicodeDecodeError):
                continue
            if "dwarvendash-gate.conf" not in text:
                continue
            tls = [ln.strip() for ln in text.splitlines()
                   if ln.strip().startswith(("ssl_certificate", "ssl_protocols", "ssl_ciphers", "ssl_prefer_server_ciphers"))]
            return ("".join(f"    {ln}\n" for ln in tls), "listen [::]:" in text)
    return ("", False)


def port_server_content(app, public_port):
    """
    A whole server block for an app that has to live at the root of a port of
    its own. The sign-in wall is the same shared file as the main site, so a
    session cookie (cookies ignore the port) opens it, and the login form is
    served on this port as well. The app gets the request exactly as the
    browser sent it, nothing stripped, nothing rewritten.
    """
    check_public_port(public_port)
    tls, ipv6 = site_listen_style()
    ssl = " ssl" if tls else ""
    var = nginx_var_name(app)
    listen = f"    listen {public_port}{ssl};\n"
    if ipv6:
        listen += f"    listen [::]:{public_port}{ssl};\n"
    return (
        f"# {app} at the root of its own port. Written by DwarvenDash, do not edit.\n"
        f"server {{\n"
        f"{listen}"
        f"    server_name _;\n"
        f"{tls}"
        f"    include {NGINX_GATE_FILE};\n\n"
        f"    location / {{\n"
        f"        error_page 500 502 504 = @{app}_not_provisioned;\n"
        f"        error_page 401 = @auth_denied;\n"
        f"        proxy_pass http://127.0.0.1:${var}_port;\n"
        + _proxy_common(app).replace("\n    ", "\n        ").replace("    proxy_http_version", "        proxy_http_version", 1) +
        f"    }}\n\n"
        f"    location @{app}_not_provisioned {{\n"
        f"        return 403 \"Not provisioned for {app}.\\n\";\n"
        f"    }}\n"
        f"}}\n"
    )


def _proxy_common(app):
    """
    The proxy directives every app location shares, whether it sits under a
    prefix on the main site or at the root of a port of its own. One copy.
    """
    return (
        f"    proxy_http_version 1.1;\n"
        # nginx's default proxy_read_timeout is 60s. Some apps make
        # their own slow outbound calls before answering (Jackett
        # waiting on FlareSolverr to actually solve a real Cloudflare
        # challenge is the confirmed real case, easily 60-90s+, but
        # this is a generic problem, not a Jackett-specific one, any
        # app with a slow synchronous dependency hits the same wall):
        # nginx gives up and returns its own 504 to the browser before
        # the app's genuinely-in-progress response ever arrives. Not
        # something worth troubleshooting per app when it can just be
        # more patient by default, this costs fast apps nothing.
        f"    proxy_read_timeout 300s;\n"
        f"    proxy_set_header Host $host;\n"
        f"    proxy_set_header X-Real-IP $remote_addr;\n"
        f"    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
        f"    proxy_set_header X-Forwarded-Proto $scheme;\n"
        # WebSockets. Without these two headers nginx never asks the app
        # to upgrade, and every app that uses one (Jellyfin, the Starr
        # apps, code-server, most newer web UIs) answers 426. Measured.
        # The variable comes from a map in the maps file, see
        # ensure_shared_maps, named so it cannot clash with the common
        # $connection_upgrade an admin may already have.
        f"    proxy_set_header Upgrade $http_upgrade;\n"
        f"    proxy_set_header Connection $dd_connection_upgrade;\n"
        # Uploads. nginx's default cap is 1 MB, and an app that takes
        # files (a file browser, a notes app with attachments) got a 413
        # from nginx before it ever saw the request. The app knows its own
        # limit better. Not buffering the request to disk first means a
        # big upload streams to the app instead of filling nginx's temp
        # directory. Measured: a 5 MB POST was a 413.
        f"    client_max_body_size 0;\n"
        f"    proxy_request_buffering off;\n"
        # What the app gets of the person's credentials. After a Basic login
        # the Authorization header is the person's SYSTEM password, which
        # nginx would forward by default, so every app received alice:password
        # in a header, measured, to log, store or pass on. It is withheld. After
        # a cookie login the header is the app's own (Jellyfin's web app and
        # most notes apps keep a token in it) and is passed through untouched.
        # The DwarvenDash session cookie is taken out of the Cookie header
        # either way. Both are decided by maps, see SHARED_MAPS.
        f"    proxy_set_header Authorization $dd_app_authorization;\n"
        f"    proxy_set_header Cookie $dd_app_cookie;\n"
        # Who the login check says this is, for apps that can be told to
        # trust a proxy for identity (Radicale, Navidrome, Grafana, Gitea
        # and others, each names the header it reads). nginx replaces any
        # copy of these a client sends, so it cannot be forged through
        # nginx. It can be by a local account talking to the app's port
        # directly, see docs/APPS.md.
        f"    proxy_set_header X-Remote-User $auth_user;\n"
        f"    proxy_set_header X-Forwarded-User $auth_user;\n"
    )


def location_content(app, url_prefix, prefix_mode="strip", public_port=None):
    """
    The one place the per-app nginx location file is spelled out.

    How the app is told where it lives is a property of the app, so it is a
    choice made at registration (prefix_mode), never guessed:

    strip (default): served at /<prefix>/ with the prefix removed before the
      request reaches it, and redirects put back under the prefix. For apps
      that know nothing about where they are served (qBittorrent, Jackett).
    keep: the prefix stays on the request and redirects are left alone. For
      an app told its own base URL (Sonarr UrlBase, Jellyfin BaseUrl, Jupyter
      base_url). Measured: stripped, Jupyter answered 404 on its own home page.
    script-name: the prefix is removed, as in strip, but the app is told the
      mount point in X-Script-Name and X-Forwarded-Prefix and writes its own
      prefixed links and redirects (Radicale, WSGI apps behind ProxyFix).
      Redirects are left alone, or they would be prefixed twice. Measured:
      Radicale's web UI otherwise asked for /alice/ outside the prefix.
    """
    keep_prefix = prefix_mode == "keep"
    own_links = prefix_mode in ("keep", "script-name")
    prefix = url_prefix.strip("/")
    var = nginx_var_name(app)

    if prefix_mode == "own-port":
        check_public_port(public_port)
        # The app lives at the root of a port of its own (port_server_content).
        # Its place on the main site is only a signpost: the launcher link and a
        # bookmark of /<prefix>/ both end up there. A redirect carries nothing
        # secret, and the port has the same sign-in wall.
        return (
            f"location = /{prefix} {{\n"
            f"    return 301 /{prefix}/;\n"
            f"}}\n\n"
            f"location /{prefix}/ {{\n"
            f"    return 302 $scheme://$host:{public_port}/;\n"
            f"}}\n"
        )

    return (
        f"location = /{prefix} {{\n"
        f"    return 301 /{prefix}/;\n"
        f"}}\n\n"
        f"location /{prefix}/ {{\n"
        f"    error_page 500 502 504 = @{app}_not_provisioned;\n"
        # An error_page in a location REPLACES the one the server block sets,
        # it is not added to it. Without this line a request to an app with
        # no login got a bare 401 with no WWW-Authenticate, so a browser
        # never showed the login box (a bookmark, a new session). Measured.
        f"    error_page 401 = @auth_denied;\n"
        + ("" if keep_prefix else f"    rewrite ^/{prefix}/(.*)$ /$1 break;\n") +
        f"    proxy_pass http://127.0.0.1:${var}_port;\n"
        # Some apps (confirmed for real against Jackett's actual
        # release binary, not guessed) construct their own redirect
        # Location header from the Host header THEY received, not
        # their own bind address, correct reverse-proxy-aware
        # behavior in principle, but it comes back with no idea it's
        # being served under a subpath at all, since nginx already
        # stripped that prefix before forwarding the request (the
        # rewrite above, needed for every app to reach its own
        # unprefixed routes). Left alone, the browser gets a redirect
        # straight to the bare root, /jackett/'s worth of routing
        # falls right off. Traced this to exactly this mechanism by
        # testing with nginx's own debug log, not assumed: the regex
        # form here strips whatever scheme://host[:port] prefix the
        # backend used (varies, confirmed both with and without a
        # port depending on what Host it was given) and replaces it
        # with this app's own real prefix, the plain form after it
        # catches the same class of thing for backends that emit a
        # bare root-relative path instead of a full absolute URL.
        + ("" if own_links else
           f"    proxy_redirect ~^https?://[^/]+(/.*)$ /{prefix}$1;\n"
           f"    proxy_redirect / /{prefix}/;\n") +
        (f"    proxy_set_header X-Script-Name /{prefix};\n"
         f"    proxy_set_header X-Forwarded-Prefix /{prefix};\n" if prefix_mode == "script-name" else "") +
        _proxy_common(app) +
        f"}}\n\n"
        f"location @{app}_not_provisioned {{\n"
        f"    return 403 \"Not provisioned for {app}.\\n\";\n"
        f"}}\n"
    )


def validate_and_reload_nginx():
    """
    Same discipline as install.sh: validate before touching anything
    live, never reload a broken config, say so clearly if it fails
    rather than silently leaving the old config running with no
    explanation of why the new routing isn't there yet.
    """
    try:
        test = subprocess.run(["nginx", "-t"], capture_output=True, text=True)
    except FileNotFoundError:
        print("nginx not found, so routing was not reloaded", file=sys.stderr)
        return False
    if test.returncode != 0:
        print("nginx config validation FAILED, not reloading:", file=sys.stderr)
        print(test.stderr, file=sys.stderr)
        print("Fix the above, then: nginx -t && nginx -s reload", file=sys.stderr)
        return False

    if not reload_nginx():
        print("nginx did not accept a reload; run: nginx -s reload", file=sys.stderr)
        return False
    return True


# Tried in order: nginx's own signal works whatever the init system, the
# others cover an nginx that is managed but whose binary is not on PATH.
RELOAD_COMMANDS = (
    ["nginx", "-s", "reload"],
    ["systemctl", "reload", "nginx"],
    ["service", "nginx", "reload"],
)


def reload_nginx():
    """
    Ask the running nginx to re-read its config. True only if a reload
    really succeeded. The port maps are read only at reload, so a change
    to one that is not followed by this routes people to the wrong
    instance, or to none.
    """
    for command in RELOAD_COMMANDS:
        try:
            if subprocess.run(command, capture_output=True).returncode == 0:
                return True
        except FileNotFoundError:
            continue
    return False


# ---------------------------------------------------------------------
# The actual per-(app, user) provisioning sequence, the one thing both
# the admin CLI and the self-service endpoint both need to do.
# ---------------------------------------------------------------------

def _remove_rc_local_entry(artifact_path):
    """
    Undo of _ensure_rc_local_entry: strips this app's start line back
    out of rc.local so a reboot doesn't try to start a script that no
    longer exists. Tolerates the file or the line already being gone,
    this runs as part of an idempotent deprovision, not a one-shot.
    """
    rc_local = RC_LOCAL_PATH
    line = f"{artifact_path} start"
    if not os.path.isfile(rc_local):
        return
    with open(rc_local) as f:
        lines = f.read().splitlines()
    lines = [l for l in lines if l.strip() != line]
    with open(rc_local, "w") as f:
        f.write("\n".join(lines) + "\n")


_MANAGED_MARKER = re.compile(r"DwarvenDash-managed (\S+) for (\S+)")


def _pidfile_path(app, username):
    return f"/var/run/dwarvendash-{app}-{username}.pid"


def _read_pidfile(app, username):
    try:
        with open(_pidfile_path(app, username)) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def process_tree(root):
    """
    [(pid, starttime)] for root and every descendant, read from /proc.

    Collected before anything is signalled, because children re-parent to
    init as soon as their parent dies. The start time identifies the
    process, so a pid that is reused later is never mistaken for it.
    Init (or nothing) as the root gives an empty tree, never "everything".
    """
    if not root or root <= 1:
        return []
    children, started = {}, {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/stat") as f:
                raw = f.read()
        except OSError:
            continue
        # The command name may hold spaces and brackets: split after the last ")".
        fields = raw[raw.rindex(")") + 2:].split()
        pid = int(entry)
        started[pid] = fields[19]
        children.setdefault(int(fields[1]), []).append(pid)
    if root not in started:
        return []
    tree, queue = [], [root]
    while queue:
        pid = queue.pop()
        tree.append((pid, started[pid]))
        queue.extend(children.get(pid, []))
    return tree


def _still_running(pid, starttime):
    try:
        with open(f"/proc/{pid}/stat") as f:
            raw = f.read()
    except OSError:
        return False
    fields = raw[raw.rindex(")") + 2:].split()
    return fields[19] == starttime and fields[0] != "Z"


def stop_process_tree(tree, wait_seconds=10):
    """TERM everything in a tree from process_tree(), wait, KILL what is left."""
    for sig, patience in ((signal.SIGTERM, wait_seconds), (signal.SIGKILL, 2)):
        alive = [(p, t) for p, t in tree if _still_running(p, t)]
        if not alive:
            return
        for pid, _ in alive:
            try:
                os.kill(pid, sig)
            except OSError:
                pass
        deadline = time.time() + patience
        while time.time() < deadline:
            if not any(_still_running(p, t) for p, t in alive):
                return
            time.sleep(0.2)


def remove_init_artifact(app, username, init_system):
    """
    Stops one per-user instance and deletes the init files DwarvenDash
    generated for it (unit or rc script, its rc.local line, its pidfile).
    The single removal, used by deprovisioning and by cleanup alike.
    Returns (stopped, artifact_removed). Tolerates "already gone".
    """
    stopped = False
    artifact_removed = False

    if init_system == "systemd":
        unit_name = f"dwarvendash-{app}-{username}"
        result = subprocess.run(
            ["systemctl", "disable", "--now", unit_name],
            capture_output=True, text=True,
        )
        stopped = result.returncode == 0
        unit_path = os.path.join(SYSTEMD_UNIT_DIR, f"{unit_name}.service")
        if os.path.isfile(unit_path):
            os.remove(unit_path)
            artifact_removed = True
        subprocess.run(["systemctl", "daemon-reload"], capture_output=True)
    else:
        artifact_path = os.path.join(
            SYSVINIT_RC_DIR, f"rc.dwarvendash-{app}-{username}"
        )
        if os.path.isfile(artifact_path):
            # Collect the tree first: the script deletes its pidfile, and one
            # generated by an older version only signalled a single pid.
            tree = process_tree(_read_pidfile(app, username))
            result = subprocess.run(
                [artifact_path, "stop"], capture_output=True, text=True
            )
            stopped = result.returncode == 0
            stop_process_tree(tree)
            _remove_rc_local_entry(artifact_path)
            os.remove(artifact_path)
            artifact_removed = True
        pidfile = _pidfile_path(app, username)
        if os.path.isfile(pidfile):
            os.remove(pidfile)

    return stopped, artifact_removed


def find_managed_artifacts():
    """
    [(app, user, init_system, path)] for every per-user init file
    DwarvenDash generated, whether or not anything still refers to it.
    Identified by the "DwarvenDash-managed APP for USER" line the
    templates write, so DwarvenDash's own service files (which lack it)
    are never matched, and app names containing hyphens parse exactly.
    """
    found = []
    candidates = (
        ("systemd", os.path.join(SYSTEMD_UNIT_DIR, "dwarvendash-*.service")),
        ("sysvinit", os.path.join(SYSVINIT_RC_DIR, "rc.dwarvendash-*")),
    )
    for init_system, pattern in candidates:
        for path in sorted(glob.glob(pattern)):
            try:
                with open(path) as f:
                    match = _MANAGED_MARKER.search(f.read(2048))
            except (OSError, UnicodeDecodeError):
                continue
            if match:
                found.append((match.group(1), match.group(2), init_system, path))
    return found


def deprovision_app_for_user(app, username, init_system=None, reload=True):
    """
    The real undo of provision_app_for_user, not a cosmetic one. Stops
    the actual running instance, deletes the per-user init artifact
    (systemd unit or sysvinit rc script) so a stray reboot can't bring
    it back from under someone, and frees the port by removing this
    user's port map entry. A dashboard entry that says "removed" while
    the underlying process keeps running isn't removed, it's hidden,
    and a hidden service is still a running service.

    Deliberately scoped to just this one user: the app's own shared
    nginx map/location files and its app-level policy record are left
    completely alone, every other user of the same app is unaffected.
    Re-provisioning afterward is unaffected too: compute_port() is
    deterministic, so the same user re-adding the same app later gets
    the same port back, not a new one.

    reload=False is for callers removing many instances, who reload once
    themselves at the end. Without it nginx stops routing to the freed
    port as soon as this returns.

    Idempotent: every step tolerates "already gone," safe to call
    again on a user who's already been removed, or one who was never
    provisioned in the first place.
    """
    if init_system is None:
        init_system = detect_init_system()

    stopped, artifact_removed = remove_init_artifact(app, username, init_system)

    assignments = load_port_map(app)
    port_was_freed = username in assignments
    if port_was_freed:
        freed_port = assignments.pop(username)
        save_port_map(app, assignments)
    else:
        freed_port = None

    nginx_reloaded = validate_and_reload_nginx() if (reload and port_was_freed) else None

    return {
        "app": app,
        "user": username,
        "nginx_reloaded": nginx_reloaded,
        "stopped": stopped,
        "artifact_removed": artifact_removed,
        "port_freed": port_was_freed,
        "freed_port": freed_port,
        "init_system": init_system,
    }


def provision_app_for_user(app, base_port_seed, url_prefix, user, uid, exec_template,
                            start_service=False, prefix_mode="strip", public_port=None):
    """
    Full sequence: port, port map, init artifact, nginx map/location
    files, nginx reload if routing changed. Returns a dict describing
    what happened, callers decide what to do with that (print it for
    a human, or just check success for an automatic hook).
    """
    port, assignments = assign_port(app, base_port_seed, uid, user)
    map_path = save_port_map(app, assignments)

    exec_start = render_exec_template(exec_template, port, user)
    init_system = detect_init_system()
    artifact_path = generate_init_artifact(app, user, exec_start, init_system)

    ensure_shared_maps()
    map_block_added = ensure_map_block(app)
    location_added = ensure_location_block(app, url_prefix, prefix_mode, public_port)

    # Always: the port map just changed and nginx reads it only at reload.
    nginx_reloaded = validate_and_reload_nginx()

    started = None
    if start_service:
        started = start_and_enable(app, user, artifact_path, init_system)

    return {
        "app": app,
        "user": user,
        "port": port,
        "port_map": map_path,
        "init_system": init_system,
        "artifact_path": artifact_path,
        "url_prefix": url_prefix,
        "nginx_routing_was_new": bool(map_block_added or location_added),
        "nginx_reloaded": nginx_reloaded,
        "started": started,
    }
