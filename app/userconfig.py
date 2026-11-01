"""
DwarvenDash per-user config storage.

Mantra #1: one module, one job, storage concerns live here, nothing
about HTTP or stats leaks into this file.

Real system accounts get their config in their own ~/.config/dwarvendash/
config.json, same as any other well-behaved Linux application, not a
separate shared store DwarvenDash invents for itself. This process needs
group-level read/write access to that specific subdirectory to do this,
see install.sh's per-user provisioning step for how that's granted
without widening any shared/generic account's privileges.
"""

import json
import os
import pwd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Fallback template, used when there's no authenticated username at all
# (direct/local testing without nginx in front) or when a real user
# hasn't been provisioned yet. Never silently invents an empty config.
DEFAULT_CONFIG_PATH = os.path.join(BASE_DIR, "config.json")


def resolve_user_file_path(username, filename):
    """
    One of this user's own files in ~/.config/dwarvendash/, or None if the
    username doesn't correspond to a real system account, callers should treat
    that as "fall back to the default", not as an error, since a stale or
    spoofed header shouldn't crash the request, PAM already gated who could
    get here in the first place.
    """
    try:
        home_dir = pwd.getpwnam(username).pw_dir
    except KeyError:
        return None
    return os.path.join(home_dir, ".config", "dwarvendash", filename)


def user_theme_dir(username):
    """~/.config/dwarvendash/themes/, where a person drops theme files of their own, or None."""
    return resolve_user_file_path(username, "themes") if username else None


def resolve_user_config_path(username):
    return resolve_user_file_path(username, "config.json")


def load_config_for_user(username):
    if username:
        user_path = resolve_user_config_path(username)
        if user_path and os.path.isfile(user_path):
            with open(user_path) as f:
                return json.load(f)

    with open(DEFAULT_CONFIG_PATH) as f:
        return json.load(f)


def save_config_for_user(username, config_dict):
    """
    Raises on failure rather than swallowing it, a silent failed save
    is worse than an error the modify-mode UI can actually show someone.
    """
    if not username:
        raise ValueError("Cannot save config without a known username")

    user_path = resolve_user_config_path(username)
    if not user_path:
        raise ValueError(f"'{username}' is not a real system account")

    os.makedirs(os.path.dirname(user_path), exist_ok=True)
    with open(user_path, "w") as f:
        json.dump(config_dict, f, indent=2)


def load_theme_css_for_user(username):
    """The CSS written when this user chose their theme, or None if there is none yet."""
    path = resolve_user_file_path(username, "theme.css") if username else None
    if path and os.path.isfile(path):
        with open(path) as f:
            return f.read()
    return None


def save_theme_css_for_user(username, css):
    """
    The chosen theme as CSS, in the user's own directory. Written to a side
    file and renamed into place, so a page loading the stylesheet at that
    moment sees the old theme or the new one, never half of one.
    """
    path = resolve_user_file_path(username, "theme.css") if username else None
    if not path:
        raise ValueError(f"'{username}' is not a real system account")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w") as f:
        f.write(css)
    os.replace(temporary, path)
