"""
DwarvenDash host information module.
Pure stdlib. Reads /proc and /sys directly, like stats.py.

One job: report facts about the machine itself. Every reader returns None
(or an empty list) when the machine cannot report that fact, and nothing
here is ever required, so a VPS without sensors or a laptop with them both
work. The frontend only offers what actually came back.

Every reader takes a root, "/" on a real host. Tests point it at a fake
tree, because the machines these run on rarely have every sensor.
"""

import glob
import os
import re
import socket

# A reading outside this range is a sensor that is unplugged or lying. 127 is the most an 8-bit board chip can report: an
# input with nothing wired to it sat at exactly 127 under full CPU load on a Gigabyte H170 (it8628, tools/sensor-probe.sh).
PLAUSIBLE_CELSIUS = (0.0, 127.0)
DEFAULT_TEMP_CEILING_C = 100.0


def _path(root, *parts):
    return os.path.join(root, *parts)


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except (OSError, UnicodeDecodeError):
        return None


def _read_int(path):
    text = _read(path)
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def hostname():
    name = socket.gethostname()
    return name or None


def kernel():
    return os.uname().release or None


def architecture():
    return os.uname().machine or None


def os_name(root="/"):
    text = _read(_path(root, "etc", "os-release")) or _read(_path(root, "usr", "lib", "os-release"))
    if not text:
        return None
    fields = {}
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            fields[key] = value.strip().strip('"')
    return fields.get("PRETTY_NAME") or fields.get("NAME") or None


def cpu_model(root="/"):
    """
    x86 says "model name". Raspberry Pi and some ARM boards say "Model" (the board, which is the useful
    name, so it comes first) or "Hardware", boards with a device tree name themselves there, and many ARM
    servers say nothing at all, then only the thread count is known.
    """
    text = _read(_path(root, "proc", "cpuinfo"))
    if not text:
        return None
    found = {}
    threads = 0
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = (x.strip() for x in line.split(":", 1))
        if key == "processor":
            threads += 1
        elif key in ("model name", "Model", "Hardware") and value and key not in found:
            found[key] = value
    model = (found.get("Model") or found.get("model name") or found.get("Hardware")
             or _read(_path(root, "proc", "device-tree", "model")))
    if model:
        model = model.replace("\x00", "").strip() or None
    if not model and not threads:
        return None
    return {"model": model, "threads": threads or None}


def uptime_seconds(root="/"):
    text = _read(_path(root, "proc", "uptime"))
    try:
        return int(float(text.split()[0]))
    except (AttributeError, IndexError, ValueError):
        return None


def tasks(root="/"):
    """Fourth field of /proc/loadavg: running/total scheduling entities."""
    text = _read(_path(root, "proc", "loadavg"))
    try:
        running, total = text.split()[3].split("/")
        return {"running": int(running), "total": int(total)}
    except (AttributeError, IndexError, ValueError):
        return None


def battery(root="/"):
    """First real battery. Desktops and servers have none, so None is normal."""
    for supply in sorted(glob.glob(_path(root, "sys", "class", "power_supply", "*"))):
        if _read(os.path.join(supply, "type")) != "Battery":
            continue
        percent = _read_int(os.path.join(supply, "capacity"))
        if percent is None:
            continue
        return {"percent": percent, "status": _read(os.path.join(supply, "status")) or "Unknown"}
    return None


def cpu_freq(root="/"):
    """
    Per core current and maximum frequency in kHz, from the CPUFreq
    interface. Many VPS kernels and some boards do not expose it, then
    this is an empty dict and the panel is not offered.
    """
    result = {}
    for cpu in glob.glob(_path(root, "sys", "devices", "system", "cpu", "cpu[0-9]*")):
        name = os.path.basename(cpu)
        base = os.path.join(cpu, "cpufreq")
        cur = _read_int(os.path.join(base, "scaling_cur_freq"))
        if cur is None:
            cur = _read_int(os.path.join(base, "cpuinfo_cur_freq"))
        if cur is None:
            continue
        top = _read_int(os.path.join(base, "cpuinfo_max_freq")) or _read_int(os.path.join(base, "scaling_max_freq")) or cur
        result[name] = {"cur_khz": cur, "max_khz": max(top, cur)}
    return result


def _numbered(path):
    """Sort key that counts the way a person does: temp2_input before temp10_input, hwmon2 before hwmon10."""
    number = re.search(r"(\d+)(_input)?$", path)
    return int(number.group(1)) if number else 0


def _hwmon_dirs(root):
    """The chips in the order the kernel numbered them (hwmon2 before hwmon10)."""
    return sorted(glob.glob(_path(root, "sys", "class", "hwmon", "hwmon*")), key=_numbered)


def _celsius(milli):
    if milli is None:
        return None
    value = milli / 1000.0
    low, high = PLAUSIBLE_CELSIUS
    return round(value, 1) if low < value < high else None


# Chips that are a graphics card's own sensor: gpu.py reads them and the GPU panel shows them.
GPU_CHIPS = ("amdgpu",)


# What a hwmon chip is, in words a person recognises. Matched on the start of the chip's name, longest first.
# A chip not listed keeps its own name. The firmware's ACPI thermal zone (acpitz) is the board's own figure, so it
# is the Motherboard.
CHIP_NAMES = (
    ("coretemp", "CPU"), ("k10temp", "CPU"), ("zenpower", "CPU"), ("cpu_thermal", "CPU"), ("bcm2835_thermal", "CPU"),
    ("nvme", "NVMe"), ("drivetemp", "Drive"), ("acpitz", "Motherboard"), ("pch_", "Chipset"),
    ("iwlwifi", "Wi-Fi"), ("ath", "Wi-Fi"), ("mt76", "Wi-Fi"), ("rtw", "Wi-Fi"),
    ("r8169", "Ethernet"), ("e1000", "Ethernet"), ("igb", "Ethernet"), ("ixgbe", "Ethernet"), ("tg3", "Ethernet"),
    ("thinkpad", "ThinkPad"), ("dell_smm", "Dell"), ("asus", "Board"), ("nct", "Board"), ("it8", "Board"),
)
# A sensor that sums up the others (the CPU package, AMD's Tctl and Tdie) is listed after them: the cores first, then the
# whole.
SUMMARY_SENSOR = re.compile(r"^(package|tctl|tdie)", re.IGNORECASE)


# The order temperatures are listed in: the CPU's cores, then the CPU as a whole, then the board's own sensors, then
# everything else in the order the kernel numbered it.
BOARD_WORDS = ("Motherboard", "Board", "Chipset")


def _rank(chip_name, summary):
    words = friendly_chip(chip_name)
    if words == "CPU":
        return 1 if summary else 0
    return 2 if words in BOARD_WORDS else 3


def friendly_chip(name):
    """The words for a chip name: CHIP_NAMES by prefix, else the name as the kernel gave it."""
    for prefix, words in CHIP_NAMES:
        if name.startswith(prefix):
            return words
    return name


UNLABELLED = re.compile(r"(temp|fan)(\d+)")


def unknown_sensor(chip_name, label):
    """True for an input a board's Super I/O chip numbers and says nothing else about: only the person who owns the
    board can know what it is wired to, so it is named as unknown here and they can name it themselves."""
    return friendly_chip(chip_name) == "Board" and UNLABELLED.fullmatch(label) is not None


def sensor_label(chip_name, label, alone, noun=""):
    """A sensor's name: the chip in words, then its own label unless that is only tempN or fanN and the chip has no other
    (then just the chip, and the noun after it when given: "ThinkPad fan"). An unlabelled board input is "Unknown
    board temp 3"."""
    chip = friendly_chip(chip_name)
    if unknown_sensor(chip_name, label):
        kind, number = UNLABELLED.fullmatch(label).groups()
        return f"Unknown board {kind} {number}"
    return f"{chip} {noun}".strip() if alone and UNLABELLED.fullmatch(label) else f"{chip} {label}"


def temperatures(root="/"):
    """
    Every plausible temperature the kernel exposes: hwmon chips first
    (coretemp, k10temp, nvme, amdgpu, Pi and board sensors), and only when
    there are none, the generic thermal zones, which often just repeat them.
    Each is { label, celsius, max_c }, max_c being the chip's own critical or
    maximum mark when it states one, otherwise a ceiling of 100.
    """
    found = []
    for chip in _hwmon_dirs(root):
        chip_name = _read(os.path.join(chip, "name")) or os.path.basename(chip)
        if chip_name in GPU_CHIPS:
            continue
        inputs = sorted(glob.glob(os.path.join(chip, "temp*_input")), key=_numbered)
        for input_file in inputs:
            index = os.path.basename(input_file)[:-len("_input")]
            celsius = _celsius(_read_int(input_file))
            if celsius is None:
                continue
            label = _read(os.path.join(chip, f"{index}_label")) or index
            ceiling = _celsius(_read_int(os.path.join(chip, f"{index}_crit"))) \
                or _celsius(_read_int(os.path.join(chip, f"{index}_max"))) or DEFAULT_TEMP_CEILING_C
            reading = {"label": sensor_label(chip_name, label, len(inputs) == 1), "celsius": celsius, "max_c": ceiling}
            if unknown_sensor(chip_name, label):
                reading["unknown"] = True
            found.append((_rank(chip_name, bool(SUMMARY_SENSOR.match(label))), reading))
    if found:
        return [t for _, t in sorted(found, key=lambda pair: pair[0])]
    found = []
    for zone in sorted(glob.glob(_path(root, "sys", "class", "thermal", "thermal_zone*"))):
        celsius = _celsius(_read_int(os.path.join(zone, "temp")))
        if celsius is None:
            continue
        label = _read(os.path.join(zone, "type")) or os.path.basename(zone)
        found.append({"label": friendly_chip(label), "celsius": celsius, "max_c": DEFAULT_TEMP_CEILING_C})
    return found


def fans(root="/"):
    """
    Fan speeds in rpm from hwmon, named like the temperature sensors. A fan reading 0 is a fan that is stopped, which
    is a fact too. Each is { label, rpm } with max_rpm when the chip states a top speed and fault when it reports one.
    """
    found = []
    for chip in _hwmon_dirs(root):
        chip_name = _read(os.path.join(chip, "name")) or os.path.basename(chip)
        inputs = sorted(glob.glob(os.path.join(chip, "fan*_input")), key=_numbered)
        for input_file in inputs:
            index = os.path.basename(input_file)[:-len("_input")]
            rpm = _read_int(input_file)
            if rpm is None or rpm < 0:
                continue
            label = _read(os.path.join(chip, f"{index}_label")) or index
            fan = {"label": sensor_label(chip_name, label, len(inputs) == 1, "fan"), "rpm": rpm}
            if unknown_sensor(chip_name, label):
                fan["unknown"] = True
            top = _read_int(os.path.join(chip, f"{index}_max"))
            if top and top > 0:
                fan["max_rpm"] = top
            if _read_int(os.path.join(chip, f"{index}_fault")) == 1:
                fan["fault"] = True
            found.append(fan)
    return found


def host_facts(root="/"):
    """
    The slow-moving facts, as one dict with only what could be read.
    Keys: hostname, os, kernel, arch, cpu_model, cpu_threads, uptime_seconds,
    tasks, battery.
    """
    cpu = cpu_model(root) or {}
    candidates = {
        "hostname": hostname(),
        "os": os_name(root),
        "kernel": kernel(),
        "arch": architecture(),
        "cpu_model": cpu.get("model"),
        "cpu_threads": cpu.get("threads"),
        "uptime_seconds": uptime_seconds(root),
        "tasks": tasks(root),
        "battery": battery(root),
    }
    return {k: v for k, v in candidates.items() if v is not None}
