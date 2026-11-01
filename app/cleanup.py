"""
DwarvenDash cleanup: reconcile what is on disk with what is still true.

One job: find leftovers from users and apps that have since gone away,
and remove them. Two steps, kept apart on purpose:

  scan()   read-only, returns findings as plain dicts
  apply()  acts on findings, using the same deprovision and unregister
           code the dashboard and the admin CLI already use, so there is
           exactly one real teardown, not a second copy of it here

What counts as leftovers:

  Users. An account that was deleted, or is no longer in the
  dwarvendash group, may still have running instances, init scripts,
  rc.local entries, pidfiles and port map entries. A user who left the
  group also keeps the group traverse ACL on their home, and launcher
  buttons for instances that no longer exist.

  Apps. An app is cleaned up when it has no policy but still has a port
  map or nginx routing (it was removed from DwarvenDash, or removal was
  interrupted), or when it has a policy but its binary is gone from the
  system (it was uninstalled).

  Launcher buttons. An entry explicitly typed "app" whose app has no
  policy, or whose owner has no instance of it. Entries with no type
  and bookmarks are never touched: an untyped link could be anything.

Nothing here deletes a user's own data. Home directories, config files
and bookmarks stay; only DwarvenDash's own artifacts are removed.
"""

import json
import os
import pwd
import shlex
import subprocess

import appprovision
import userconfig
import userprovision


# ---------------------------------------------------------------------
# Reading state
# ---------------------------------------------------------------------

def _port_map_pairs():
    """Every (app, user) that holds a port, from the port map files."""
    return [(app, user)
            for app in appprovision.list_port_mapped_apps()
            for user in sorted(appprovision.load_port_map(app))]


def _apps_with_routing():
    """Apps that have a port map or an nginx location file, policy or not."""
    apps = set(appprovision.list_port_mapped_apps())
    if os.path.isdir(appprovision.NGINX_APPS_DIR):
        apps |= {n[: -len(".conf")] for n in os.listdir(appprovision.NGINX_APPS_DIR) if n.endswith(".conf")}
    return apps


def _user_exists(username):
    try:
        pwd.getpwnam(username)
        return True
    except KeyError:
        return False


def _binary_of(policy):
    """The command line's executable, for the message. Empty if unparseable."""
    try:
        tokens = shlex.split(policy.get("exec_template", ""))
    except ValueError:
        return ""
    return tokens[0] if tokens else ""


def _scan_orphan_apps():
    """[{app, reason, detail, users}] for apps to tear down completely."""
    registered = set(appprovision.list_registered_apps())
    users_by_app = {}
    for app, user in _port_map_pairs():
        users_by_app.setdefault(app, []).append(user)

    found = []
    for app in sorted(_apps_with_routing() - registered):
        found.append({"app": app, "reason": "not-registered",
                      "detail": "has routing or instances but no policy",
                      "users": users_by_app.get(app, [])})
    for app in sorted(registered):
        policy = appprovision.get_app_policy(app) or {}
        exec_start = policy.get("exec_template", "")
        if not appprovision.verify_binary_exists(exec_start):
            found.append({"app": app, "reason": "binary-missing",
                          "detail": f"{_binary_of(policy) or 'its executable'} no longer exists",
                          "users": users_by_app.get(app, [])})
    return found


def _scan_orphan_instances(skip_apps, user_exists, in_group):
    """[{app, user, reason}] for single instances whose owner is gone or out of the group."""
    found = []
    for app, user in _port_map_pairs():
        if app in skip_apps:
            continue
        if not user_exists(user):
            found.append({"app": app, "user": user, "reason": "user-removed"})
        elif not in_group(user):
            found.append({"app": app, "user": user, "reason": "not-in-group"})
    return found


def _scan_stray_artifacts(held_pairs):
    """
    [{app, user, init_system, path}] generated launcher files that no
    port map entry backs: left behind by an interrupted removal or a
    lost port map. Files for pairs that DO have an entry are handled
    (or kept) by the instance scan, not here.
    """
    return [{"app": app, "user": user, "init_system": kind, "path": path}
            for app, user, kind, path in appprovision.find_managed_artifacts()
            if (app, user) not in held_pairs]


def _has_group_acl(path):
    """True if the path carries the dwarvendash group traverse ACL."""
    try:
        result = subprocess.run(["getfacl", "-p", path], capture_output=True,
                                text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return f"group:{userprovision.GROUP_NAME}:" in result.stdout


def _scan_stale_acls(accounts, in_group, config_path_for):
    """Existing users who were provisioned, are no longer in the group, and still have the ACL."""
    found = []
    for pw in accounts():
        if in_group(pw.pw_name):
            continue
        cfg = config_path_for(pw.pw_name)
        if not cfg or not os.path.isfile(cfg):
            continue  # never provisioned, nothing of ours on this home
        if _has_group_acl(pw.pw_dir):
            found.append({"user": pw.pw_name, "home": pw.pw_dir})
    return found


def _scan_phantom_launcher(accounts, gone_apps, gone_pairs, config_path_for):
    """
    [{user, title, url, reason}] launcher buttons for instances that do
    not exist. gone_apps and gone_pairs describe what is ABOUT to be
    removed, so the plan shown before acting matches what is left after.
    """
    found = []
    held = {}
    for app, user in _port_map_pairs():
        held.setdefault(app, set()).add(user)
    registered = set(appprovision.list_registered_apps())

    for pw in accounts():
        cfg = config_path_for(pw.pw_name)
        if not cfg or not os.path.isfile(cfg):
            continue
        try:
            with open(cfg) as f:
                config = json.load(f)
        except (OSError, ValueError):
            continue
        for group in config.get("launcher", []):
            for link in group.get("links", []):
                if link.get("type") != "app":
                    continue
                app = link.get("title")
                alive = (app in registered and app not in gone_apps
                         and pw.pw_name in held.get(app, set())
                         and (app, pw.pw_name) not in gone_pairs)
                if not alive:
                    found.append({"user": pw.pw_name, "title": app,
                                  "url": link.get("url"), "reason": "no instance"})
    return found


def scan(user_exists=_user_exists, in_group=userprovision.user_in_group,
         config_path_for=userconfig.resolve_user_config_path, accounts=pwd.getpwall):
    """
    Everything cleanup would do, without doing any of it. The lookups
    are parameters so tests can supply their own accounts, in
    production they are the real ones.
    """
    orphan_apps = _scan_orphan_apps()
    gone_apps = {a["app"] for a in orphan_apps}
    orphan_instances = _scan_orphan_instances(gone_apps, user_exists, in_group)
    gone_pairs = {(i["app"], i["user"]) for i in orphan_instances}
    for a in orphan_apps:
        gone_pairs |= {(a["app"], u) for u in a["users"]}
    return {
        "apps": orphan_apps,
        "instances": orphan_instances,
        "artifacts": _scan_stray_artifacts(set(_port_map_pairs())),
        "acls": _scan_stale_acls(accounts, in_group, config_path_for),
        "launcher": _scan_phantom_launcher(accounts, gone_apps, gone_pairs, config_path_for),
    }


def is_empty(findings):
    return not any(findings.values())


# ---------------------------------------------------------------------
# Describing it
# ---------------------------------------------------------------------

def describe(findings):
    """The plan, as lines of text a person can read before saying yes."""
    lines = []
    for a in findings["apps"]:
        who = f", instances for: {', '.join(a['users'])}" if a["users"] else ""
        lines.append(f"APP       {a['app']}: {a['detail']}. Remove it completely "
                     f"(routing, port map, policy{who}).")
    for i in findings["instances"]:
        why = ("account no longer exists" if i["reason"] == "user-removed"
               else "no longer in the dwarvendash group")
        lines.append(f"INSTANCE  {i['app']} for {i['user']}: {why}. "
                     f"Stop it, remove its init script, free its port.")
    for a in findings["artifacts"]:
        lines.append(f"LAUNCHER  {a['app']} for {a['user']}: {a['path']} has no instance "
                     f"behind it. Stop it, remove the file and its boot entry.")
    for a in findings["acls"]:
        lines.append(f"ACL       {a['user']}: left the dwarvendash group but "
                     f"{a['home']} still grants it traverse access. Revoke.")
    for b in findings["launcher"]:
        lines.append(f"BUTTON    {b['user']}: '{b['title']}' ({b['url']}) points at an "
                     f"instance that does not exist. Remove the button.")
    return lines


# ---------------------------------------------------------------------
# Acting on it
# ---------------------------------------------------------------------

def _revoke_acl(home):
    """Remove only the group entry DwarvenDash added, on the home and .config."""
    ok = True
    for path in (home, os.path.join(home, ".config")):
        if not os.path.isdir(path):
            continue
        result = subprocess.run(
            ["setfacl", "-x", f"g:{userprovision.GROUP_NAME}", path],
            capture_output=True, text=True,
        )
        ok = ok and result.returncode == 0
    return ok


def _strip_launcher(user, config_path_for, matches):
    """Drop the matching typed-app buttons from one user's config. Returns how many."""
    cfg = config_path_for(user)
    with open(cfg) as f:
        config = json.load(f)
    removed = 0
    for group in config.get("launcher", []):
        keep = []
        for link in group.get("links", []):
            if (link.get("title"), link.get("url")) in matches and link.get("type") == "app":
                removed += 1
            else:
                keep.append(link)
        group["links"] = keep
    if removed:
        with open(cfg, "w") as f:  # in place, keeps the file's owner and mode
            json.dump(config, f, indent=2)
    return removed


def apply(findings, config_path_for=userconfig.resolve_user_config_path,
          accounts=pwd.getpwall, init_system=None):
    """
    Carries out the plan. Order matters: whole apps first (this also
    deprovisions every user of them), then single instances, then the
    launcher is re-scanned against the state that is now true, then ACLs.
    Returns a list of (what, ok) pairs for the report.
    """
    done = []
    for a in findings["apps"]:
        result = appprovision.unregister_app(a["app"])
        done.append((f"removed app {a['app']}", result["nginx_reloaded"]))
    for i in findings["instances"]:
        result = appprovision.deprovision_app_for_user(i["app"], i["user"], init_system, reload=False)
        done.append((f"removed {i['app']} instance for {i['user']}",
                     result["artifact_removed"] or result["port_freed"] or result["stopped"]))
    if findings["instances"]:
        done.append(("reloaded nginx routing", appprovision.validate_and_reload_nginx()))

    for a in findings["artifacts"]:
        stopped, removed = appprovision.remove_init_artifact(a["app"], a["user"], a["init_system"])
        done.append((f"removed launcher file {a['path']}", removed))

    phantoms = _scan_phantom_launcher(accounts, set(), set(), config_path_for)
    by_user = {}
    for b in phantoms:
        by_user.setdefault(b["user"], set()).add((b["title"], b["url"]))
    for user, matches in sorted(by_user.items()):
        count = _strip_launcher(user, config_path_for, matches)
        done.append((f"removed {count} stale button(s) for {user}", count > 0))

    for a in findings["acls"]:
        done.append((f"revoked group ACL on {a['home']}", _revoke_acl(a["home"])))
    return done
