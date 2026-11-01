"""
DwarvenDash stats module.
Pure stdlib. No psutil. No third-party deps. Reads /proc directly.

Mantra #5: build from internals out. This IS the internals.
Mantra #1: one function, one purpose. Each reader does exactly one job.
"""

import glob
import os
import time


def load_avg():
    """1/5/15 minute load averages. Trivial, stdlib has it natively."""
    one, five, fifteen = os.getloadavg()
    return {"1m": round(one, 2), "5m": round(five, 2), "15m": round(fifteen, 2)}


def mem_stats(root="/"):
    """
    Parse /proc/meminfo. Uses MemAvailable (kernel's own estimate of usable
    memory, accounts for reclaimable cache) rather than MemFree, which is
    what every naive "why does my RAM look full" script gets wrong.
    """
    values = {}
    with open(os.path.join(root, "proc", "meminfo")) as f:
        for line in f:
            key, rest = line.split(":", 1)
            values[key] = int(rest.strip().split()[0])  # kB

    total = values.get("MemTotal", 0)
    available = values.get("MemAvailable", values.get("MemFree", 0))
    used = total - available

    swap_total = values.get("SwapTotal", 0)
    swap_free = values.get("SwapFree", 0)
    swap_used = swap_total - swap_free

    return {
        "total_kb": total,
        "used_kb": used,
        "percent": round((used / total) * 100, 1) if total else 0.0,
        "swap_total_kb": swap_total,
        "swap_used_kb": swap_used,
        "swap_percent": round((swap_used / swap_total) * 100, 1) if swap_total else 0.0,
    }


# Filesystems that are a disk's contents, as opposed to the system's own plumbing (/proc, tmpfs, cgroups), a
# read-only image (a snap, a squashfs, an ISO) or a network share (statvfs on one can stall the sampler).
IGNORED_MOUNT_PREFIXES = ("/boot/efi", "/snap", "/var/lib/docker", "/var/lib/containers", "/var/snap", "/run", "/sys", "/proc", "/dev")
IGNORED_FILESYSTEMS = ("squashfs", "iso9660", "erofs", "udf", "overlay", "tmpfs", "devtmpfs", "proc", "sysfs", "cgroup", "cgroup2")
NETWORK_FILESYSTEMS_PREFIXES = ("nfs", "cifs", "smb", "fuse.sshfs", "9p", "ceph", "glusterfs")


def detect_mounts(root="/"):
    """
    The disks of this machine, from /proc/mounts: each block device once (a btrfs with subvolumes is one disk,
    shown at its first mount), as [{"path", "label"}]. "/" is "root", anything else is named for its last folder
    (and by its whole path when two would share a name).
    """
    try:
        with open(os.path.join(root, "proc", "mounts")) as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    seen, found = set(), []
    for line in lines:
        parts = line.split()
        if len(parts) < 3 or not parts[0].startswith("/dev/") or parts[0].startswith(("/dev/loop", "/dev/ram", "/dev/zram")):
            continue
        device, path, fstype = parts[0], parts[1].replace("\\040", " "), parts[2]
        if fstype in IGNORED_FILESYSTEMS or fstype.startswith(NETWORK_FILESYSTEMS_PREFIXES) or device in seen:
            continue
        if any(path == p or path.startswith(p + "/") for p in IGNORED_MOUNT_PREFIXES):
            continue
        seen.add(device)
        found.append(path)
    names = [("root" if p == "/" else os.path.basename(p.rstrip("/")) or p) for p in found]
    return [{"path": p, "label": n if names.count(n) == 1 else p} for p, n in zip(found, names)]


def disk_stats(root="/"):
    """
    statvfs for every disk the machine has mounted, see detect_mounts. Which of them a page shows is that panel's
    own choice (the Show list in Modify mode), not a setting in a file.
    """
    mountpoints = detect_mounts(root)
    results = []
    for mp in mountpoints:
        path = mp["path"]
        label = mp.get("label", path)
        try:
            st = os.statvfs(path)
            total = st.f_blocks * st.f_frsize
            free = st.f_bavail * st.f_frsize
            used = total - free
            percent = round((used / total) * 100, 1) if total else 0.0
            results.append({
                "path": path,
                "label": label,
                "total_bytes": total,
                "used_bytes": used,
                "percent": percent,
                "ok": True,
            })
        except OSError as e:
            results.append({
                "path": path,
                "label": label,
                "ok": False,
                "error": str(e),
            })
    return results


class CPUMonitor:
    """
    /proc/stat gives cumulative jiffy counters since boot. CPU percent is
    only meaningful as a delta between two samples, so this holds state
    between calls rather than sleeping internally, that way the SSE loop
    controls timing, not this module.
    """

    def __init__(self):
        self._prev_total = None
        self._prev_idle = None
        self._prev_per_core = {}

    @staticmethod
    def _read_cpu_line(line):
        # cpu  13 0 541 133 6 0 1 0 0 0
        # user nice system idle iowait irq softirq steal guest guest_nice
        parts = line.split()
        label = parts[0]
        fields = [int(x) for x in parts[1:]]
        idle = fields[3] + (fields[4] if len(fields) > 4 else 0)  # idle + iowait
        total = sum(fields)
        return label, total, idle

    def sample(self):
        overall = None
        per_core = {}

        with open("/proc/stat") as f:
            for line in f:
                if not line.startswith("cpu"):
                    break
                label, total, idle = self._read_cpu_line(line)

                if label == "cpu":
                    if self._prev_total is not None:
                        dt = total - self._prev_total
                        di = idle - self._prev_idle
                        overall = round((1 - di / dt) * 100, 1) if dt > 0 else 0.0
                    self._prev_total = total
                    self._prev_idle = idle
                else:
                    prev = self._prev_per_core.get(label)
                    if prev is not None:
                        dt = total - prev[0]
                        di = idle - prev[1]
                        per_core[label] = round((1 - di / dt) * 100, 1) if dt > 0 else 0.0
                    self._prev_per_core[label] = (total, idle)

        return {"overall": overall if overall is not None else 0.0, "per_core": per_core}


def link_capacity(root="/"):
    """
    What the network hardware can carry, in bytes per second, or None when it cannot be told: the sum of the
    speeds the kernel reports (sys/class/net/<nic>/speed, in megabits) for the real interfaces, not loopback,
    bridges, VPNs or containers (they have no "device"). A Wi-Fi card or an unplugged cable reports no speed,
    so a machine with only those has no ceiling to give.
    """
    total_mbit = 0
    for nic in sorted(glob.glob(os.path.join(root, "sys", "class", "net", "*"))):
        if os.path.basename(nic) == "lo" or not os.path.exists(os.path.join(nic, "device")):
            continue
        try:
            with open(os.path.join(nic, "speed")) as f:
                speed = int(f.read().strip())
        except (OSError, ValueError):
            continue
        if speed > 0:
            total_mbit += speed
    return total_mbit * 125000 or None


class NetMonitor:
    """
    /proc/net/dev cumulative byte counters, same delta-between-samples
    approach as CPUMonitor. Skips loopback. Reports bytes/sec.
    """

    def __init__(self):
        self._prev = None
        self._prev_time = None

    def sample(self):
        now = time.monotonic()
        rx_total = 0
        tx_total = 0

        with open("/proc/net/dev") as f:
            lines = f.readlines()[2:]  # skip the two header lines

        for line in lines:
            iface, rest = line.split(":", 1)
            iface = iface.strip()
            if iface == "lo":
                continue
            fields = rest.split()
            rx_total += int(fields[0])
            tx_total += int(fields[8])

        rx_rate = tx_rate = 0.0
        if self._prev is not None:
            dt = now - self._prev_time
            if dt > 0:
                rx_rate = max(0.0, (rx_total - self._prev[0]) / dt)
                tx_rate = max(0.0, (tx_total - self._prev[1]) / dt)

        self._prev = (rx_total, tx_total)
        self._prev_time = now

        return {"rx_bytes_per_sec": round(rx_rate), "tx_bytes_per_sec": round(tx_rate)}
