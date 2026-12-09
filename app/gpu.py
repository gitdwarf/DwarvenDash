"""
DwarvenDash GPU module.
Pure stdlib. One job: read the machine's GPUs: NVIDIA through nvidia-smi, AMD and Intel from sysfs.

NVIDIA's proprietary driver publishes no hwmon sensors and no sysfs load
counters, so its own tool is the one source of a GPU's load, memory and
temperature. This module runs it with a fixed argument list (no shell, no
input from anywhere), keeps the answer for a moment so every open page shares
one run, and returns [] when there is no tool, no driver or nothing sensible
to report. Nothing here is ever required: a machine without an NVIDIA card
works exactly as before and is simply not offered the GPU panels.

AMD cards are read from the amdgpu driver's own sysfs files (gpu_busy_percent
and the vram counters, a documented kernel interface, and the temperature from
the card's own hwmon chip, which the TEMPS panel leaves out so it is shown once).
Intel graphics with the i915 driver have no plain file for engine load (that is the kernel's performance
counters, which a plain service may not read). What they do publish is how long the GPU has slept in its RC6
low-power state (rc6_residency_ms, a counter in milliseconds that anyone may read). The share of time it was
NOT asleep since the last look is the "load" shown for Intel: a real measure of how busy the GPU keeps itself,
but not engine utilisation (a light load can keep it awake). An integrated GPU has no VRAM and no sensor of its
own, so Intel gives load only. The xe driver keeps the same counter elsewhere and is not read yet.

The command is nvidia-smi from the service's PATH, or the file named by
DWARVENDASH_NVIDIA_SMI (an install with it somewhere unusual, and the tests).
"""

import csv
import glob
import os
import shutil
import subprocess
import threading
import time

QUERY_FIELDS = ("index", "name", "utilization.gpu", "memory.used", "memory.total", "temperature.gpu")
TIMEOUT_SECONDS = 3.0
# Pages open at once share one run, and a run that failed is not repeated every sample.
FRESH_SECONDS = 1.0
RETRY_SECONDS = 30.0
MAX_GPUS = 16
MIB = 1024 * 1024
PLAUSIBLE_CELSIUS = (0.0, 150.0)
INTEL_VENDOR = "0x8086"
# Where i915 puts the RC6 counter: on the card, or per GPU tile on newer parts.
RC6_FILES = (("power", "rc6_residency_ms"), ("gt", "gt0", "rc6_residency_ms"))
# A counter is a total, so a load needs two looks. The first sight of a card waits this long for the second
# (once, ever); after that a look closer than MIN_SECONDS to the last one repeats the last answer.
SEED_SECONDS = 0.25
MIN_SECONDS = 0.2

_lock = threading.Lock()
_cache = {"at": 0.0, "value": None, "ok": True}
_idle_lock = threading.Lock()
_idle = {}  # RC6 file -> {"ms": counter at the last look, "at": clock at the last look, "percent": last answer}


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except (OSError, UnicodeDecodeError):
        return None


def _number(text):
    """A number, or None for the "[N/A]" and "[Not Supported]" a field can say instead."""
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _clean_name(text):
    return "".join(c for c in text if c.isprintable()).strip()[:60] or "GPU"


def parse(text):
    """
    The csv nvidia-smi prints (noheader, nounits) as a list of
    { index, name, util_percent, mem_used_bytes, mem_total_bytes, temp_c }.
    A field the card cannot report is None; a row that reports nothing at all,
    or is not shaped like a row, is dropped; a number outside what is possible
    is a card or driver that is lying and is dropped as well.
    """
    found = []
    for row in csv.reader((text or "").splitlines(), skipinitialspace=True):
        if len(row) != len(QUERY_FIELDS):
            continue
        index = _number(row[0])
        util, used, total, temp = (_number(v) for v in row[2:])
        if index is None:
            continue
        if util is not None and not 0.0 <= util <= 100.0:
            util = None
        if used is None or total is None or total <= 0 or not 0 <= used <= total:
            used = total = None
        if temp is not None and not PLAUSIBLE_CELSIUS[0] < temp < PLAUSIBLE_CELSIUS[1]:
            temp = None
        if util is None and used is None and temp is None:
            continue
        found.append({
            "index": int(index),
            "name": _clean_name(row[1]),
            "util_percent": util,
            "mem_used_bytes": None if used is None else int(used * MIB),
            "mem_total_bytes": None if total is None else int(total * MIB),
            "temp_c": temp,
        })
    return found[:MAX_GPUS]


def _command():
    configured = os.environ.get("DWARVENDASH_NVIDIA_SMI") or "nvidia-smi"
    return configured if os.sep in configured else shutil.which(configured)


def _run():
    """(readings, ran_ok). A missing tool is quiet and free to check again, a tool that fails is waited on."""
    command = _command()
    if not command or not os.access(command, os.X_OK):
        return [], True
    try:
        done = subprocess.run(
            [command, f"--query-gpu={','.join(QUERY_FIELDS)}", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=TIMEOUT_SECONDS, stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return [], False
    if done.returncode != 0:
        return [], False
    return parse(done.stdout), True


def nvidia():
    """The GPUs now, from a reading no more than a second old."""
    with _lock:
        age = time.monotonic() - _cache["at"]
        if _cache["value"] is not None and age < (FRESH_SECONDS if _cache["ok"] else RETRY_SECONDS):
            return _cache["value"]
        value, ok = _run()
        _cache.update(at=time.monotonic(), value=value, ok=ok)
        return value


def _amd_temperature(device):
    """The card's own temperature from its hwmon chip: the "edge" sensor when the chip labels them, else temp1."""
    for chip in sorted(glob.glob(os.path.join(device, "hwmon", "hwmon*"))):
        if _read(os.path.join(chip, "temp1_label")) not in (None, "edge"):
            continue
        milli = _number(_read(os.path.join(chip, "temp1_input")))
        if milli is not None and PLAUSIBLE_CELSIUS[0] < milli / 1000 < PLAUSIBLE_CELSIUS[1]:
            return milli / 1000
    return None


def amd(root="/"):
    """
    AMD cards from the amdgpu driver: load from gpu_busy_percent and memory from the vram counters, in the
    same shape as nvidia(). Only a card whose vendor is AMD (0x1002) and that has at least one counter is
    returned; the connector entries (card0-DP-1) are not cards. Temperature is left to the hwmon sensors.
    """
    found = []
    for device in sorted(glob.glob(os.path.join(root, "sys", "class", "drm", "card[0-9]*", "device"))):
        if "-" in os.path.basename(os.path.dirname(device)):
            continue
        if _read(os.path.join(device, "vendor")) != "0x1002":
            continue
        util = _number(_read(os.path.join(device, "gpu_busy_percent")))
        used = _number(_read(os.path.join(device, "mem_info_vram_used")))
        total = _number(_read(os.path.join(device, "mem_info_vram_total")))
        if util is not None and not 0.0 <= util <= 100.0:
            util = None
        if used is None or total is None or total <= 0 or not 0 <= used <= total:
            used = total = None
        temp = _amd_temperature(device)
        if util is None and used is None and temp is None:
            continue
        name = _read(os.path.join(device, "product_name"))
        found.append({"index": 0, "name": _clean_name(name or "AMD GPU"), "util_percent": util,
                      "mem_used_bytes": None if used is None else int(used),
                      "mem_total_bytes": None if total is None else int(total), "temp_c": temp})
    return found[:MAX_GPUS]


def _rc6_file(card):
    """The card's RC6 residency counter, or None when this driver does not publish one."""
    for parts in RC6_FILES:
        path = os.path.join(card, *parts)
        if os.path.isfile(path):
            return path
    return None


def _awake_percent(path, clock, wait):
    """
    The share of time since the last look that the GPU was out of its RC6 sleep, 0 to 100, from the counter in
    `path`. None until there is something to report. `clock` and `wait` are the time sources, so a test can
    drive them.
    """
    with _idle_lock:
        ms = _number(_read(path))
        if ms is None:
            return None
        entry = _idle.get(path)
        if entry is None:
            entry = _idle[path] = {"ms": ms, "at": clock(), "percent": None}
            wait(SEED_SECONDS)
            ms = _number(_read(path))
            if ms is None:
                return None
        now = clock()
        elapsed = now - entry["at"]
        if elapsed < MIN_SECONDS:
            return entry["percent"]
        slept = ms - entry["ms"]
        entry.update(ms=ms, at=now)
        if slept < 0:  # the counter restarted (a resume, a driver reload): wait for the next look
            return entry["percent"]
        entry["percent"] = round(min(100.0, max(0.0, 100.0 * (1 - slept / (elapsed * 1000)))), 1)
        return entry["percent"]


def intel(root="/", clock=time.monotonic, wait=time.sleep):
    """
    Intel cards from the i915 driver: load from how long the GPU stayed out of RC6 sleep, in the same shape as
    nvidia(). Memory and temperature are None (an integrated GPU has neither of its own). Only a card whose
    vendor is Intel (0x8086) that publishes the counter is returned; connector entries are not cards.
    """
    found = []
    for card in sorted(glob.glob(os.path.join(root, "sys", "class", "drm", "card[0-9]*"))):
        if "-" in os.path.basename(card) or _read(os.path.join(card, "device", "vendor")) != INTEL_VENDOR:
            continue
        path = _rc6_file(card)
        util = None if path is None else _awake_percent(path, clock, wait)
        if util is None:
            continue
        found.append({"index": 0, "name": "Intel Graphics", "util_percent": util,
                      "mem_used_bytes": None, "mem_total_bytes": None, "temp_c": None})
    return found[:MAX_GPUS]


def readings(root="/"):
    """Every GPU the machine can report, NVIDIA then AMD then Intel, numbered from 0 in that order."""
    found = [dict(card) for card in (nvidia() + amd(root) + intel(root))[:MAX_GPUS]]
    for i, card in enumerate(found):
        card["index"] = i
    return found


def forget():
    """Drop the kept reading, for tests that change what the tool says."""
    with _lock:
        _cache.update(at=0.0, value=None, ok=True)
    with _idle_lock:
        _idle.clear()
