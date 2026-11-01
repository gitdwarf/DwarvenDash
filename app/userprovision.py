"""
DwarvenDash just-in-time user provisioning.

Mantra #1: one module, one job. This is separate from the actual auth
check in authcheck.py, provisioning and authenticating are different
concerns even though they happen to fire at the same moment.

Runs from authcheck.py, as root, immediately after a successful login,
not at install time. Any user added to the dwarvendash group gets
provisioned automatically the first time they actually log in, no need
to re-run the installer or know in advance who'll eventually use this.
Idempotent: safe, cheap to call on every single login, only actually
creates anything the first time for a given user.
"""

import grp
import os
import pwd
import shutil
import subprocess
import sys

GROUP_NAME = "dwarvendash"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG_TEMPLATE = os.path.join(BASE_DIR, "config.json")


def user_in_group(username, group_name=GROUP_NAME):
    """True if the account exists and is in the group, as a listed member
    or through its primary group. The single definition of "may use
    DwarvenDash": the login gate (authcheck) and cleanup both ask it."""
    try:
        group = grp.getgrnam(group_name)
    except KeyError:
        return False
    if username in group.gr_mem:
        return True
    try:
        return pwd.getpwnam(username).pw_gid == group.gr_gid
    except KeyError:
        return False


def _grant_traverse_acl(path, group_name):
    """
    setfacl -m is idempotent, re-applying the same entry is a harmless
    no-op, safe to call unconditionally on every login rather than
    tracking whether it was already done.
    """
    try:
        subprocess.run(
            ["setfacl", "-m", f"g:{group_name}:x", path],
            check=True,
            capture_output=True,
        )
    except FileNotFoundError:
        print(
            "setfacl not found, cannot grant traverse access, "
            "per-user config storage will not work until the 'acl' "
            "package is installed.",
            file=sys.stderr,
        )
    except subprocess.CalledProcessError as e:
        print(
            f"setfacl failed on {path}: {e.stderr.decode(errors='replace')}",
            file=sys.stderr,
        )


def ensure_user_provisioned(username):
    try:
        pw = pwd.getpwnam(username)
    except KeyError:
        return  # shouldn't happen, PAM already confirmed this account exists

    try:
        group = grp.getgrnam(GROUP_NAME)
    except KeyError:
        print(f"Group '{GROUP_NAME}' doesn't exist, cannot provision", file=sys.stderr)
        return

    home_dir = pw.pw_dir
    uid = pw.pw_uid

    _grant_traverse_acl(home_dir, GROUP_NAME)

    config_parent = os.path.join(home_dir, ".config")
    if not os.path.isdir(config_parent):
        os.makedirs(config_parent, exist_ok=True)
        os.chown(config_parent, uid, pw.pw_gid)
    _grant_traverse_acl(config_parent, GROUP_NAME)

    config_dir = os.path.join(config_parent, "dwarvendash")
    if not os.path.isdir(config_dir):
        os.makedirs(config_dir, exist_ok=True)
        os.chown(config_dir, uid, group.gr_gid)
        os.chmod(config_dir, 0o2770)  # setgid: files inside inherit the group

    config_file = os.path.join(config_dir, "config.json")
    if not os.path.isfile(config_file):
        shutil.copyfile(DEFAULT_CONFIG_TEMPLATE, config_file)
        os.chown(config_file, uid, group.gr_gid)
        os.chmod(config_file, 0o660)
