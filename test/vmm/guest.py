"""Measure actual Hyprland IPC during a fixed cache/write/pressure trace."""

import json
import math
import os
import socket
import subprocess as sp
import sys
import threading
import time
from pathlib import Path

from policy import Policy

clock = time.monotonic
MiB = 1024**2
root = Path("/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service")
graph = root / "app.slice/app-graphical.slice"
zram = Path("/sys/block/zram0")
probe = f"/run/user/1000/hypr/{os.environ['HYPRLAND_INSTANCE_SIGNATURE']}/.socket.sock"


def read(path):
    return Path(path).read_text().strip()


def verify(policy):
    checks = {
        "/proc/sys/vm/swappiness": policy.swap,
        "/proc/sys/vm/dirty_bytes": policy.dirty * MiB,
        "/proc/sys/vm/dirty_background_bytes": policy.dirty // 4 * MiB,
        "/sys/kernel/mm/lru_gen/min_ttl_ms": policy.ttl,
        zram / "disksize": policy.zram * MiB,
        graph / "memory.max": policy.cap * MiB or "max",
        root / "session.slice/memory.swap.max": 0,
    }
    for group in (root, root.parent, root.parent.parent, root / "session.slice"):
        checks[group / "memory.min"] = 1024 * MiB
    for path, value in checks.items():
        if read(path) != str(value):
            raise RuntimeError(f"{path}: expected {value}, got {read(path)}")
    units = sp.check_output(["systemctl", "--user", "show", "app.slice"], text=True).splitlines()
    if not {"ManagedOOMSwap=auto", "ManagedOOMMemoryPressure=kill"} <= set(units):
        raise RuntimeError("unexpected OOM policy")
    swaps = read("/proc/swaps").splitlines()[1:]
    if (
        len(swaps) != 1
        or swaps[0].split()[0] != "/dev/zram0"
        or swaps[0].split()[-1] != "100"
        or f"[{policy.codec}]" not in read(zram / "comp_algorithm")
    ):
        raise RuntimeError(f"unexpected swap: {swaps}")


def pressure():
    return int(read("/proc/pressure/memory").split("total=")[-1])


def monitor():
    while not stop.is_set():
        start = clock()
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(30)
                s.connect(probe)
                s.sendall(b"j/monitors")
                if not s.recv(65536).startswith(b"["):
                    raise RuntimeError("Hyprland did not answer")
            samples.append((start, (clock() - start) * 1000, int(read(zram / "mm_stat").split()[2]) // MiB))
        except (OSError, RuntimeError, ValueError, IndexError) as e:
            errors.append(str(e))
            return
        stop.wait(max(0, start + 0.1 - clock()))


def worker(kind, count):
    return sp.Popen(
        [
            "systemd-run",
            "--user",
            "--quiet",
            "--pipe",
            "--wait",
            "--collect",
            "--slice=app-graphical.slice",
            "--unit=vmm-" + kind,
            "--same-dir",
            "prlimit",
            "--core=1:1",
            "--",
            "python3",
            "worker.py",
            kind,
            str(count),
            seed,
        ],
        stdout=sp.PIPE,
        stderr=sp.DEVNULL,
        stdin=sp.DEVNULL,
        text=True,
    )


def measure():
    verify(policy)
    time.sleep(3)
    thread = threading.Thread(target=monitor, daemon=True)
    thread.start()
    start = clock()
    initial = pressure()
    write = worker("write", 768)
    flush = write.communicate(timeout=90)[0]
    if write.returncode:
        raise RuntimeError("writeback workload failed")
    write_s = clock() - start
    idle = worker("idle", max(128, (ram - 1024) // 3))
    if idle.stdout.readline().strip() != "ready":
        raise RuntimeError("idle workload failed to start")
    # A fixed read trace while the idle app is still healthy. Keep the
    # variable-duration pressure phase out of the useful work objective.
    reader = worker("read", 12)
    read_ms = reader.communicate(timeout=60)[0]
    if reader.returncode:
        raise RuntimeError("cache workload failed")
    leak = worker("leak", ram * 2)
    peak = 0
    scans = []
    deadline = clock() + 100
    with open("cache.bin", "rb", buffering=0) as f:
        buf = bytearray(MiB)
        while leak.poll() is None and clock() < deadline:
            before = clock()
            f.seek(0)
            for _ in range(64):
                if f.readinto(buf) != MiB:
                    raise RuntimeError("short cache read")
            scans.append((clock() - before) * 1000)
            time.sleep(max(0, 0.5 - (clock() - before)))
    elapsed = clock() - start
    stop.set()
    thread.join(32)
    if errors or len(samples) < 5 or thread.is_alive():
        raise RuntimeError(f"probe failed: {errors}")
    full = pressure() - initial
    survived = idle.poll() is None
    ended = leak.poll() is not None
    if ended:
        peak = max((int(x) for x in leak.stdout if x.strip().isdigit()), default=0)
    sp.run(
        ["systemctl", "--user", "stop", "vmm-idle.service", "vmm-leak.service"],
        stderr=sp.DEVNULL,
        check=False,
    )
    # Include missed wakeups: a descheduled probe cannot report a tiny stall.
    stalls = [
        max(ms, (t - prev) * 1000 - 100)
        for (t, ms, _), (prev, _, _) in zip(samples, [(start, 0, 0)] + samples)
    ]
    return {
        "seconds": elapsed,
        "write_s": write_s,
        "fsync_ms": float(flush),
        "cache_ms": float(read_ms),
        "pressure_read_ms": sum(scans) / len(scans),
        "probes": len(samples),
        "p99_ms": sorted(stalls)[math.ceil(0.99 * len(stalls)) - 1],
        "worst_ms": max(stalls),
        "full_pct": full / elapsed / 10000,
        "zram_peak_mib": max(x[2] for x in samples),
        "idle_alive": survived,
        "leak_exit": leak.returncode if ended else None,
        "leak_mib": peak,
    }


if __name__ == "__main__":
    ram, seed, config = sys.argv[1:]
    ram = int(ram)
    policy = Policy(**json.loads(config))
    samples, errors, stop = [], [], threading.Event()
    print(json.dumps(measure()), flush=True)
