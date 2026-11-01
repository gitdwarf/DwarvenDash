#!/usr/bin/env python3
"""
DwarvenDash app provisioning CLI, for the admin.

Mantra #1: one generator, one purpose. The actual logic lives in
appprovision.py, shared with the automatic parts of DwarvenDash itself,
this file is just the admin-facing command line around it.

Two things an admin can do:

  --register-only: "this app exists, make it available to the group."
    Once, ever, per app. Doesn't provision anyone. Users who want it
    add it themselves from their own dashboard afterward, that's the
    whole point, admin populates a catalog, doesn't have to run a
    command per person who wants something from it.

  Full run (no --register-only): registers the app AND immediately
    provisions it for one specific user. Useful for provisioning
    yourself, or anyone else, directly, without needing the dashboard's
    own self-service flow.

Registering requires a real, pre-existing service file for the app
(doesn't need to be active, just needs to exist). That single
requirement buys three things at once: it's the actual signal that
this is meant to run headless as a background service at all (nobody
ships a systemd unit for a GUI-only program, qbittorrent-nox having
one, versus plain qbittorrent, the desktop build, never would), it's
usually where the default port and exec command can be read straight
from (ExecStart=, on systemd), and reading it lets the binary's
existence be verified right now, rather than failing confusingly for
whoever's unlucky enough to be the first person to try adding it.
"""

import argparse
import os
import sys

sys.path.insert(0, "/opt/dwarvendash")
import appprovision
import cleanup
import userconfig
import version


def _print_boot_references(service_file):
    """After disabling a sysvinit service, say what still names it."""
    refs = appprovision.sysvinit_boot_references(service_file)
    if not refs:
        return
    print("These boot entries still name it. It can no longer run, so they are")
    print("harmless apart from a failed start at boot, remove them when convenient:")
    for ref in refs:
        print(f"  {ref}")


def _register_new_app(args):
    """
    First-time registration only, an already-registered app skips all
    of this and just reuses its stored policy. Returns
    (base_port_seed, url_prefix, exec_template), or exits with a clear
    error if the app can't be registered as-is.
    """
    service_file = appprovision.find_existing_service_file(args.app)
    if not service_file:
        print(f"No existing service file found for '{args.app}'.", file=sys.stderr)
        print("DwarvenDash requires one to already exist (it doesn't need to be", file=sys.stderr)
        print("active, just present) before registering an app, that's the", file=sys.stderr)
        print("actual check that this is meant to run headless as a real", file=sys.stderr)
        print("service at all, not a GUI program or something else entirely.", file=sys.stderr)
        sys.exit(1)

    print(f"Found existing service file: {service_file}")

    init_system = appprovision.detect_init_system()

    is_active, is_enabled = appprovision.check_existing_service_running(
        service_file, init_system
    )
    if is_active or is_enabled:
        status_bits = []
        if is_active:
            status_bits.append("currently running")
        if is_enabled:
            status_bits.append("enabled at boot")
        print("")
        print(f"That original service is {' and '.join(status_bits)} as a single,")
        print("shared, system-wide instance. Once registered, every real instance")
        print("goes through DwarvenDash instead, one per user, this old one becomes")
        print("redundant, not something DwarvenDash needs or uses.")
        stop_it = args.stop_existing
        if not stop_it and not args.yes:
            if sys.stdin.isatty():
                reply = input("Stop and disable it now? [y/N]: ").strip().lower()
                stop_it = reply == "y"
            else:
                print("No interactive terminal available, leaving it as-is.",
                      file=sys.stderr)
                print("Re-run with --stop-existing to stop and disable it "
                      "non-interactively.", file=sys.stderr)
        if stop_it:
            if appprovision.stop_and_disable_existing_service(service_file, init_system):
                print("Stopped and disabled the original service.")
                if init_system == "sysvinit":
                    print(f"(Disabled by removing its executable bit, undo with: "
                          f"chmod +x {service_file})")
                    _print_boot_references(service_file)
            else:
                print("Could not stop/disable it, left as-is, check it manually.",
                      file=sys.stderr)
        else:
            print("Left as-is. Stop it manually later if you want:")
            if init_system == "systemd":
                print(f"  sudo systemctl disable --now {os.path.basename(service_file)}")
            else:
                print(f"  sudo {service_file} stop && sudo chmod -x {service_file}")
        print("")

    exec_start = None
    if init_system == "systemd":
        exec_start = appprovision.parse_exec_start(service_file)

    derived_port, derived_template = (None, None)
    if exec_start:
        derived_port, derived_template = appprovision.derive_port_and_template(exec_start)

    base_port_seed = args.base_port_seed or derived_port

    exec_template = args.exec_template
    if not exec_template and args.port_flag and exec_start:
        # The common case for an app that keeps its port in its own
        # config instead of on the command line, see the message this
        # falls through to below: reuse the real binary/args already
        # found in the actual service file, only the port flag itself
        # needed supplying, not the whole command over again.
        exec_template = appprovision.build_exec_template_from_existing(
            exec_start, args.port_flag
        )
    if not exec_template:
        exec_template = derived_template

    # Whichever path got exec_template resolved (explicit --exec-template,
    # explicit --port-flag, or a fully self-contained ExecStart=), if
    # base_port_seed is still unset it's safe to just derive it: it's
    # ALWAYS only a hash seed (see compute_port/compute_base_port_seed), no
    # correctness requirement on its literal value, no reason to make
    # someone type a number just because they supplied --port-flag but
    # not --base-port-seed. Confirmed this was a real gap by testing: an
    # otherwise-valid --port-flag with no --base-port-seed used to fall
    # through into the ambiguous-suggestions error message below with a
    # stale, empty suggestions list, a confusing result that had nothing
    # to do with what was actually wrong.
    base_port_seed_was_derived = False
    if exec_template and not base_port_seed:
        base_port_seed = appprovision.compute_base_port_seed(args.app)
        base_port_seed_was_derived = True

    suggestions = []
    auto_completed = False
    web_disambiguated_from = None
    if not exec_template and exec_start:
        # Full exec_start, not just its first token, used both for
        # running --help and for display: for anything launched
        # through a wrapper script (Jackett's own official systemd
        # unit does this, confirmed against the real release), only
        # the first token would just be the shell interpreter, whose
        # own --help is useless and whose name alone is misleading to
        # show the operator anyway.
        binary = exec_start
        suggestions = appprovision.suggest_port_flags(exec_start)
        chosen = None
        if len(suggestions) == 1:
            chosen = suggestions[0]
        elif len(suggestions) > 1:
            # More than one flag looks port-shaped, but if exactly one
            # of them ALSO looks like the one a browser reaches ("web",
            # "http", "www" in its name or description), that's not a
            # coin flip anymore, that's the actual established
            # convention self-hosted daemons use to distinguish "the
            # port DwarvenDash should route people to" from an
            # unrelated one, right there in the same --help text
            # already read. Still shows what else was ruled out below.
            preferred = appprovision.prefer_web_facing(suggestions)
            if preferred:
                chosen = preferred
                web_disambiguated_from = suggestions

        if chosen:
            # Exactly one real, --help-confirmed candidate (either
            # directly, or narrowed to one via the web-facing signal
            # above), and the operator didn't override anything:
            # nothing left that's actually ambiguous, asking them to
            # retype a command this tool already has every piece of
            # would just be ceremony. base_port_seed only ever matters as
            # a hash seed (see compute_port/compute_base_port_seed), its
            # literal value has no correctness requirement, so it's
            # safe to derive too, not just the flag. Still printed
            # plainly below so it's never a silent decision, unregister
            # exists precisely so this is cheap to undo if wrong.
            flag = chosen[0]
            exec_template = appprovision.build_exec_template_from_existing(
                exec_start, f"{flag}={{port}}"
            )
            if not base_port_seed:
                base_port_seed = appprovision.compute_base_port_seed(args.app)
            auto_completed = True

    if not base_port_seed or not exec_template:
        print("", file=sys.stderr)
        if exec_start:
            print(f"Found the existing ExecStart ('{exec_start}'), but couldn't", file=sys.stderr)
            print("confidently identify a single port in it to parameterize per", file=sys.stderr)
            print("user, common on apps that keep their port in their own config", file=sys.stderr)
            print("file instead of the command line.", file=sys.stderr)
            print("", file=sys.stderr)

            if suggestions:
                print(f"Checked '{binary} --help', it mentions:", file=sys.stderr)
                print("", file=sys.stderr)
                for flag, description in suggestions:
                    label = f"  {flag}"
                    if description:
                        label += f"  ({description})"
                    print(label, file=sys.stderr)
                print("", file=sys.stderr)
                print("More than one looks port-shaped, only you know which one", file=sys.stderr)
                print("actually reaches the WebUI, not something safe to guess", file=sys.stderr)
                print("between. Whichever one's actually right, copy that ONE full", file=sys.stderr)
                print("line, not just the flag name on its own:", file=sys.stderr)
                print("", file=sys.stderr)
                seed = appprovision.compute_base_port_seed(args.app)
                for flag, description in suggestions:
                    comment = f"  # {description}" if description else ""
                    print(f"  sudo ./install.sh register --app {args.app} \\", file=sys.stderr)
                    print(f"    --base-port-seed {seed} --port-flag='{flag}={{port}}'{comment}",
                          file=sys.stderr)
                    print("", file=sys.stderr)
            else:
                print(f"Checked '{binary} --help', nothing in it looked port-shaped.", file=sys.stderr)
                print("The binary and its arguments are already known from the", file=sys.stderr)
                print("service file though, no need to retype them, just supply", file=sys.stderr)
                print("the actual flag this binary takes for it, whatever its real", file=sys.stderr)
                print("name is, for example if it were '--port':", file=sys.stderr)
                print("", file=sys.stderr)
                seed = appprovision.compute_base_port_seed(args.app)
                print(f"  sudo ./install.sh register --app {args.app} \\", file=sys.stderr)
                print(f"    --base-port-seed {seed} --port-flag='--port={{port}}'", file=sys.stderr)

            print("", file=sys.stderr)
            print("Or, if the port needs to go somewhere other than appended at", file=sys.stderr)
            print("the end, or a genuinely different command is correct, override", file=sys.stderr)
            print("the whole thing instead:", file=sys.stderr)
        elif init_system == "systemd":
            print("Found the service file, but it has no ExecStart= line to read.",
                  file=sys.stderr)
            print("Supply the whole thing manually:", file=sys.stderr)
        else:
            print("Found the service file, but sysvinit scripts vary too much to",
                  file=sys.stderr)
            print("reliably parse a command line from. Supply the whole thing",
                  file=sys.stderr)
            print("manually:", file=sys.stderr)
        print("  --base-port-seed <n> --exec-template '/path/to/binary --port={port}'",
              file=sys.stderr)
        sys.exit(1)

    if not appprovision.verify_binary_exists(appprovision.render_exec_template(exec_template, base_port_seed, "root")):
        print(f"The binary in '{exec_template}' doesn't appear to exist or "
              f"isn't executable. Not registering an app that would just fail "
              f"to start for everyone who tries it.", file=sys.stderr)
        sys.exit(1)

    url_prefix = args.url_prefix or f"/{args.app}/"

    if args.base_port_seed or args.exec_template:
        print("Using explicitly given values (overriding whatever was derived).")
    elif args.port_flag:
        print(f"Reused the existing service file's own command, added the given "
              f"port flag: '{exec_template}'")
        if base_port_seed_was_derived:
            print(f"(no --base-port-seed given, derived one: {base_port_seed}, only "
                  f"ever a hash seed, its exact value doesn't matter)")
    elif auto_completed and web_disambiguated_from:
        others = ", ".join(f"'{f}'" for f, _ in web_disambiguated_from if f != flag)
        print(f"'{binary} --help' mentioned more than one port-shaped flag "
              f"({others} too), but '{flag}' is the one that actually looks")
        print(f"web-facing, used that one: '{exec_template}'")
        print(f"(base_port_seed {base_port_seed} is only ever a hash seed, its exact "
              f"value doesn't matter, see the code if curious why)")
        print(f"If that's the wrong flag for this app: sudo ./install.sh unregister "
              f"--app {args.app}, then re-register with --port-flag naming the "
              f"right one explicitly.")
    elif auto_completed:
        print(f"'{binary} --help' mentioned exactly one port-shaped flag, used it,")
        print(f"no need to type it back: '{exec_template}'")
        print(f"(base_port_seed {base_port_seed} is only ever a hash seed, its exact "
              f"value doesn't matter, see the code if curious why)")
        print(f"If that's the wrong flag for this app: sudo ./install.sh unregister "
              f"--app {args.app}, then re-register with --port-flag naming the "
              f"right one explicitly.")
    else:
        print(f"Derived from the existing service file: port {base_port_seed}, "
              f"template '{exec_template}'")
        args.service_port = base_port_seed  # the app's own port, so a running copy can be asked

    return base_port_seed, url_prefix, exec_template


def _taken_public_ports():
    taken = set()
    for name in appprovision.list_registered_apps():
        port = (appprovision.get_app_policy(name) or {}).get("public_port")
        if port:
            taken.add(port)
    return taken


def _choose_prefix_mode(args, url_prefix):
    """
    Registering without --prefix-mode: ask the app. A copy that is already running (its own
    service, or --probe-port) is probed and what it needs is used, and said. If none is running
    nothing is guessed beyond the default, and the admin is told how to ask later.
    Returns (prefix_mode, public_port, url_prefix).
    """
    import appprobe
    port = args.probe_port or getattr(args, "service_port", None)
    result = appprobe.probe(port, args.probe_path) if port else None
    chosen = appprobe.registration_from_probe(result, _taken_public_ports()) if result else None
    if not chosen:
        why = ("nothing is listening on it" if port else "no running copy to ask")
        print(f"Prefix mode: strip (the default; {why}).")
        print(f"  Once an instance runs: sudo ./install.sh probe --app {args.app} --user <name>")
        return "strip", None, url_prefix
    print(appprobe.render_report(args.app, port, result, _taken_public_ports()))
    print()
    if chosen["url_prefix"] and not args.url_prefix:
        url_prefix = chosen["url_prefix"]
    print(f"Prefix mode: {chosen['prefix_mode']} (chosen by asking the running app)"
          + (f", on port {chosen['public_port']}" if chosen["public_port"] else ""))
    return chosen["prefix_mode"], chosen["public_port"], url_prefix


def _cleanup(args):
    """
    Scan, show the plan, confirm, act. With no terminal and no --yes it
    only shows the plan and exits 2, so it doubles as a dry run.
    """
    findings = cleanup.scan()
    if cleanup.is_empty(findings):
        print("Nothing to clean up.")
        return 0

    print("Found leftovers from removed users and apps:\n")
    for line in cleanup.describe(findings):
        print(f"  {line}")
    print("\nHome directories, config files and bookmarks are never touched.")

    if not args.yes:
        if not sys.stdin.isatty():
            print("\nNo interactive terminal, nothing changed. "
                  "Re-run with --yes to apply this.", file=sys.stderr)
            return 2
        if input("\nClean all of this up? [y/N]: ").strip().lower() != "y":
            print("Nothing changed.")
            return 0

    results = cleanup.apply(findings)
    print("")
    for what, ok in results:
        print(f"  {'done  ' if ok else 'FAILED'} {what}")
    failed = [what for what, ok in results if not ok]
    if failed:
        print(f"\n{len(failed)} step(s) did not complete, check them by hand.", file=sys.stderr)
        return 1
    print("\nClean.")
    return 0


def _unregister(args):
    """
    Admin-facing side of appprovision.unregister_app(): confirms first
    (this genuinely stops running instances for everyone who has one,
    not a soft catalog edit), then reports exactly what got torn down.
    """
    policy = appprovision.get_app_policy(args.app)
    if not policy:
        print(f"'{args.app}' isn't registered, nothing to do.")
        return

    assignments = appprovision.load_port_map(args.app)
    affected = sorted(assignments)

    print(f"About to unregister '{args.app}'.")
    if affected:
        print(f"This will STOP and remove the running instance for "
              f"{len(affected)} user(s) who currently have one:")
        for user in affected:
            print(f"  - {user}")
    else:
        print("No user currently has an instance of it.")

    if not args.yes:
        if not sys.stdin.isatty():
            print("\nNo interactive terminal available, refusing to guess.",
                  file=sys.stderr)
            print("Re-run with --yes to confirm non-interactively.", file=sys.stderr)
            sys.exit(1)
        reply = input("\nType the app name to confirm: ")
        if reply != args.app:
            print("Confirmation didn't match, cancelled. Nothing was changed.")
            sys.exit(1)

    result = appprovision.unregister_app(args.app)

    # unregister_app() only knows about system-level state (processes,
    # port maps, nginx files), it deliberately doesn't touch per-user
    # config.json, that's userconfig's territory, not appprovision's.
    # Without this, every affected user keeps a launcher button pointing
    # at a URL that no longer resolves to anything, the exact "phantom
    # button" problem this whole unregister command exists to avoid,
    # just reintroduced from the admin side instead of the per-user one.
    for entry in result["users_deprovisioned"]:
        username = entry["user"]
        try:
            config = userconfig.load_config_for_user(username)
        except FileNotFoundError:
            continue
        changed = False
        for group in config.get("launcher", []):
            before = len(group.get("links", []))
            group["links"] = [
                link for link in group.get("links", [])
                if link.get("url") != policy["url_prefix"]
            ]
            if len(group["links"]) != before:
                changed = True
        if changed:
            userconfig.save_config_for_user(username, config)

    print()
    print(f"'{args.app}' unregistered.")
    print(f"  Users deprovisioned: {len(result['users_deprovisioned'])}")
    for entry in result["users_deprovisioned"]:
        print(f"    - {entry['user']}: stopped={entry['stopped']}, "
              f"artifact_removed={entry['artifact_removed']}, "
              f"port_freed={entry['port_freed']}")
    print(f"  nginx map block removed:      {result['map_removed']}")
    print(f"  nginx location file removed:  {result['location_removed']}")
    print(f"  nginx reloaded cleanly:       {result['nginx_reloaded']}")
    print(f"  policy record removed:        {result['policy_removed']}")


def _probe(args):
    """Ask a running app how it wants to be served. Changes nothing."""
    import appprobe
    port = args.probe_port
    if port is None and args.user:
        port = appprovision.load_port_map(args.app).get(args.user)
    if port is None:
        print("--probe needs --probe-port N, or --user for an instance DwarvenDash already runs.", file=sys.stderr)
        return 1
    taken = _taken_public_ports()
    result = appprobe.probe(port, args.probe_path)
    print(appprobe.render_report(args.app, port, result, taken))
    return 0 if result["reachable"] else 1


def main():
    # allow_abbrev=False: argparse's default abbreviation matching is a
    # real footgun here. "--port=8080" silently, SUCCESSFULLY matches
    # as shorthand for --port-flag (the only defined flag starting with
    # "--port"), with zero error or warning, quietly assigning the
    # wrong value to the wrong argument instead of refusing an
    # unrecognized flag. Confirmed by testing: exactly what happened
    # when this was tried for real. Disabling abbreviation matching
    # entirely closes the whole class of it, not just this one pair.
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--version", action="version",
                        version=f"DwarvenDash {version.get_version()}")
    parser.add_argument("--app", help="e.g. qbittorrent, jackett (required except with --cleanup)")
    parser.add_argument("--base-port-seed", type=int,
                         help="only ever a hash seed for deriving each user's own "
                              "actual port, never a literal bind port for anyone "
                              "and never anything from the app's own real config "
                              "(its actual value doesn't matter, any number works "
                              "equally correctly). Auto-derived if not given, "
                              "rarely needs setting by hand.")
    parser.add_argument("--url-prefix", default=None,
                         help="path this app is reached at, e.g. /qbittorrent/, "
                              "defaults to /<app>/ if not given")
    parser.add_argument("--exec-template", default=None,
                         help="override the ENTIRE command line, not just append "
                              "a port flag, needs a {port} placeholder, e.g. "
                              "'/usr/bin/qbittorrent-nox --webui-port={port}'. "
                              "Only needed if the port doesn't just append cleanly "
                              "to the existing service file's own command, or if "
                              "no usable service file was found at all. Most of "
                              "the time --port-flag is what you actually want.")
    parser.add_argument("--port-flag", default=None,
                         help="the flag this app takes a port with, appended to "
                              "the REAL command already found in its existing "
                              "service file, e.g. --port-flag='--webui-port={port}'. "
                              "MUST use the = form, not a space, since the value "
                              "itself starts with '--' and a space-separated form "
                              "is ambiguous with a new flag. This is the normal "
                              "way to register an app whose service file has no "
                              "port on the command line already (common, "
                              "qBittorrent keeps its port in its own config "
                              "instead). Needs a {port} placeholder.")
    parser.add_argument("--register-only", action="store_true",
                         help="make this app available to the group, don't "
                              "provision it for anyone yet, they add it "
                              "themselves from their own dashboard")
    parser.add_argument("--unregister", action="store_true",
                         help="remove this app from the group's catalog "
                              "entirely. Real teardown, not cosmetic: stops "
                              "and removes EVERY current user's instance "
                              "first (same as each of them clicking remove "
                              "themselves), then deletes the shared nginx "
                              "routing and the policy record. Irreversible, "
                              "asks for confirmation unless --yes is given.")
    parser.add_argument("--yes", action="store_true",
                         help="skip confirmation prompts (--unregister, and "
                              "stopping an old system-wide service found "
                              "during --register-only)")
    parser.add_argument("--cleanup", action="store_true",
                         help="remove leftovers from users and apps that have "
                              "gone away (see docs/APPS.md, Cleanup). Shows what it "
                              "found and asks first, --yes to skip the question.")
    parser.add_argument("--prefix-mode", choices=appprovision.PREFIX_MODES, default=None,
                        help="How the app learns it is served under /<app>/. strip (default): "
                             "the prefix is removed before the request reaches it. keep: the "
                             "prefix stays, for an app told its own base URL (Sonarr UrlBase, "
                             "Jellyfin BaseUrl, Jupyter base_url). script-name: removed, and the "
                             "app is told the mount point in X-Script-Name (Radicale). own-port: "
                             "for an app that insists on living at the root of a site (Memos, Home "
                             "Assistant, Baikal): it gets a port of its own (--public-port), behind "
                             "the same sign-in wall, and /<app>/ redirects there."),
    parser.add_argument("--public-port", type=int, default=None,
                        help="the port an own-port app is served on (1024-65535, must be free and "
                             "open in the firewall). Required with --prefix-mode own-port."),
    parser.add_argument("--probe", action="store_true",
                        help="ask a running app how it wants to be served (prefix mode, own port, "
                             "habits that bite later) and print the exact registration to use. Needs "
                             "the app listening: give --probe-port, or --user for an instance "
                             "DwarvenDash already runs.")
    parser.add_argument("--probe-port", type=int, default=None,
                        help="the local port a running copy of the app listens on: with --probe, and when registering \n                             without --prefix-mode (it is asked instead of guessing)")
    parser.add_argument("--probe-path", default="/",
                        help="where to start asking, for an app that answers nothing "
                             "at / because it was given a base path (Node-RED: /nodered/)")
    parser.add_argument("--stop-existing", action="store_true",
                         help="if the original system-wide service is found "
                              "running/enabled during --register-only, stop "
                              "and disable it without asking. Once registered "
                              "every real instance goes through DwarvenDash "
                              "per-user instead, the old one becomes redundant.")
    parser.add_argument("--user", help="system username (not needed with --register-only)")
    parser.add_argument("--uid", type=int, help="numeric UID (not needed with --register-only)")
    args = parser.parse_args()

    if args.cleanup:
        sys.exit(_cleanup(args))

    if not args.app:
        parser.error("--app is required (only --cleanup works without it)")

    if args.probe:
        sys.exit(_probe(args))

    if args.unregister:
        _unregister(args)
        return


    # Both of these get {port} substituted in per user later
    # (exec_template.format(port=...)), a value missing that placeholder
    # doesn't error there, str.format() silently ignores unused keyword
    # arguments and just returns the string unchanged. Confirmed by
    # testing directly before relying on this: without this check, EVERY
    # user who adds the app would get the exact same literal port baked
    # in, not their own, the second person to add it either fails to
    # bind (port already held by the first) or, worse, nginx's per-user
    # routing would proxy them straight into someone else's already-
    # running instance. Caught here, once, at registration time, rather
    # than surfacing as a confusing, data-isolation-breaking failure for
    # whoever's unlucky enough to be the second person to add it.
    for flag_name, value in (("--port-flag", args.port_flag),
                              ("--exec-template", args.exec_template)):
        if value and "{port}" not in value:
            print(f"{flag_name}='{value}' has no {{port}} placeholder in it.",
                  file=sys.stderr)
            print(f"Without one, every user who adds this app gets the exact "
                  f"same literal port, not their own, breaking the whole "
                  f"point of per-user instances. Needs a literal '{{port}}' "
                  f"in there somewhere, e.g. '--webui-port={{port}}'.",
                  file=sys.stderr)
            sys.exit(1)

    existing_policy = appprovision.get_app_policy(args.app)
    explicit_override = (
        args.base_port_seed or args.exec_template or args.port_flag or args.url_prefix or args.prefix_mode
    )

    if existing_policy and not explicit_override:
        if "base_port_seed" not in existing_policy:
            # Old field name, from before it was renamed for clarity
            # (used to be "default_port", read like it meant something
            # functional, never did). Not silently migrated, backward
            # compatibility for that rename was deliberately dropped,
            # still in alpha dogfooding, resetting is cheap. Failing
            # clean here instead of letting a raw KeyError crash out,
            # a stale field name isn't a reason to dump a traceback on
            # someone.
            print(f"'{args.app}' has a policy on disk from before the "
                  f"default_port -> base_port_seed rename, no longer "
                  f"read automatically. Clear it and re-register:")
            print(f"  sudo ./install.sh unregister --app {args.app} --yes")
            print(f"  sudo ./install.sh register --app {args.app}")
            sys.exit(1)
        # Nothing new was actually given, genuinely just re-confirming
        # what's already registered, safe to reuse as-is.
        base_port_seed = existing_policy["base_port_seed"]
        url_prefix = existing_policy["url_prefix"]
        exec_template = existing_policy["exec_template"]
        prefix_mode = existing_policy.get("prefix_mode", "strip")
        public_port = existing_policy.get("public_port")
        print(f"'{args.app}' is already registered, reusing its existing "
              f"policy unchanged (nothing new was given to override it).")
    else:
        if existing_policy:
            # Something WAS given: re-derive fresh rather than blending
            # it with the stale existing policy field by field. The old
            # version of this only ever checked --exec-template here,
            # silently discarding --port-flag/--base-port-seed/--url-prefix
            # entirely when an app was already registered, no error, no
            # warning, just quietly handing back the old policy as if
            # the new input had been honored. Confirmed for real: that's
            # exactly what happened when --port-flag alone was given for
            # an app registered in an earlier run.
            print(f"'{args.app}' is already registered, but new values were "
                  f"given, re-deriving instead of reusing the old policy.")
        base_port_seed, url_prefix, exec_template = _register_new_app(args)
        if args.prefix_mode:
            prefix_mode, public_port = args.prefix_mode, args.public_port
        else:
            prefix_mode, public_port, url_prefix = _choose_prefix_mode(args, url_prefix)

    try:
        policy_path = appprovision.register_app_policy(
            args.app, base_port_seed, url_prefix, exec_template, prefix_mode=prefix_mode,
            public_port=public_port,
        )
    except ValueError as err:
        print(f"Not registered: {err}", file=sys.stderr)
        sys.exit(1)
    if os.path.isfile(os.path.join(appprovision.NGINX_APPS_DIR, f"{args.app}.conf")):
        # Already routed once: a changed prefix mode or port has to reach nginx now,
        # not whenever the next person adds the app.
        if appprovision.ensure_location_block(args.app, url_prefix, prefix_mode, public_port):
            appprovision.validate_and_reload_nginx()
    print(f"Registered: {policy_path}")
    print(f"  base_port_seed: {base_port_seed}")
    print(f"  url_prefix:     {url_prefix}")
    print(f"  exec_template:  {exec_template}")
    if prefix_mode != "strip":
        print(f"  prefix_mode:    {prefix_mode}")
    if public_port:
        print(f"  public_port:    {public_port}  (open it in the firewall)")

    if args.register_only:
        print()
        print(f"'{args.app}' is now available to everyone in the dwarvendash")
        print("group, they can add it themselves from their own dashboard.")
        print("Nobody's been provisioned an instance yet, that happens per")
        print("person, only when they actually choose to add it.")
        return

    if not args.user or args.uid is None:
        print("\n--user and --uid are required unless using --register-only.",
              file=sys.stderr)
        sys.exit(1)

    result = appprovision.provision_app_for_user(
        args.app, base_port_seed, url_prefix, args.user, args.uid, exec_template,
        prefix_mode=prefix_mode, public_port=public_port,
        start_service=True,
    )

    print()
    print(f"Provisioned for: {result['user']}")
    print(f"Port:            {result['port']}")
    print(f"Init system:     {result['init_system']}")
    print(f"Artifact:        {result['artifact_path']}")
    if result["nginx_routing_was_new"]:
        print(f"nginx reloaded:  {result['nginx_reloaded']}")
    print(f"Service started: {result['started']}")


if __name__ == "__main__":
    main()
