"""Independent randomized validation of a completed VMM screen."""

import fcntl
import hashlib
import json
import math
import os
import platform
import random
import runpy
import statistics
import subprocess as sp
import sys
import time
from dataclasses import asdict
from pathlib import Path

from policy import curve, profiles
from score import front, objectives

HERE = Path(__file__).resolve().parent
runner = runpy.run_path(str(HERE / "run"))
write = runner["write"]
LOOKS = (16, 24, 32)
MARGINS = {"stall_ms": 10, "work_pct": 5, "pressure_points": 2}


def bounds(values, alpha):
    """Invert the two-sided binomial sign test for a population median."""
    ordered = sorted(values)
    n = len(ordered)
    tail = 0
    for k in range(n // 2):
        tail += math.comb(n, k)
        if 2 * tail > alpha * 2**n:
            if not k:
                raise ValueError("too few pairs for a finite interval")
            return ordered[k - 1], ordered[-k]
    raise ValueError("invalid confidence level")


def classify(low, high, margin):
    if high < -margin:
        return "better"
    if low > margin:
        return "worse"
    if low >= -margin and high <= margin:
        return "similar"
    return "uncertain"


def summarize(pairs, alpha):
    changes = [(b[0] - a[0], 100 * (b[1] / a[1] - 1), b[2] - a[2]) for a, b in pairs]
    report = {}
    for (key, margin), values in zip(MARGINS.items(), zip(*changes), strict=True):
        low, high = bounds(values, alpha)
        report[key] = {
            "median": statistics.median(values),
            "interval": [low, high],
            "verdict": classify(low, high, margin),
        }
    return report


def cpu_temperature():
    for label in Path("/sys/class/hwmon").glob("hwmon*/temp*_label"):
        if label.read_text().strip() == "Tctl":
            return int(label.with_name(label.name.replace("_label", "_input")).read_text()) / 1000
    return None


def cool():
    # Reduce start-temperature differences on the Ryzen host, without changing
    # fan curves, power limits, the scheduler or the host's memory policy.
    deadline = time.monotonic() + 180
    while (temp := cpu_temperature()) is not None and temp > 75:
        if time.monotonic() >= deadline:
            raise RuntimeError("host did not cool to 75 C within three minutes")
        time.sleep(2)


def host():
    vm = dict(line.split() for line in Path("/proc/vmstat").read_text().splitlines())
    return {
        "at": time.time(),
        "cpu_c": cpu_temperature(),
        "load": os.getloadavg()[0],
        "available_gib": runner["available"](),
        "swap_pages": [int(vm[k]) for k in ("pswpin", "pswpout")],
        "temperatures": {
            p.parent.name: p.read_text().strip()
            for p in Path("/sys/class/thermal").glob("thermal_zone*/temp")
            if os.access(p, os.R_OK)
        },
    }


def measure(image, folder, size, name, seed):
    path = folder / "result.json"
    custom = (lambda m: curve(m, name)) if name[0].isdigit() else None
    if path.exists():
        row = json.loads(path.read_text())
    else:
        folder.mkdir(parents=True, exist_ok=True)
        cool()
        before = host()
        if before["available_gib"] < size + 4:
            raise RuntimeError("insufficient host headroom")
        try:
            row = runner["trial"](image, size, name, seed, folder, custom)
        finally:
            with (folder / "attempts.jsonl").open("a") as log:
                print(json.dumps({"before": before, "after": host(), "completed": path.exists()}), file=log)
    policy = custom(row["mib"]) if custom else profiles(row["mib"])[name]
    if (row["size"], row["name"], row["seed"], row["policy"]) != (size, name, seed, asdict(policy)):
        raise RuntimeError(f"unexpected trial in {path}")
    if not all(math.isfinite(x) and x >= 0 for x in objectives(row)) or objectives(row)[1] == 0:
        raise RuntimeError(f"invalid measurements in {path}")
    return row


def validate(root, sizes, names, image):
    # One family of intervals across all planned comparisons and interim looks.
    alpha = 0.05 / ((len(names) - 1) * len(sizes) * len(LOOKS) * len(MARGINS))
    results = {}
    blocks = {s: [] for s in sizes}
    for n in range(1, LOOKS[-1] + 1):
        seed = 200000 + n
        order = sizes.copy()
        random.Random(seed).shuffle(order)
        for size in order:
            if results.get(size, {}).get("done"):
                continue
            arms = names.copy()
            random.Random(seed * 1000 + size).shuffle(arms)
            folder = root / f"{size}G" / str(seed)
            block = {a: measure(image, folder / a, size, a, seed) for a in arms}
            if len({r["mib"] for r in block.values()}) != 1:
                raise RuntimeError(f"guest MemTotal mismatch in {folder}")
            blocks[size].append(block)
            if n not in LOOKS:
                continue
            table, comparisons = {}, {}
            for a in names:
                rows = [b[a] for b in blocks[size]]
                safe = all(row["safe"] for row in rows)
                table[a] = [statistics.median(v) for v in zip(*map(objectives, rows))] if safe else None
                if a != "stock" and safe and table["stock"] is not None:
                    comparisons[a] = summarize(
                        [(objectives(b["stock"]), objectives(b[a])) for b in blocks[size]], alpha
                    )
            uncertain = any(m["verdict"] == "uncertain" for c in comparisons.values() for m in c.values())
            results[size] = {
                "n": n,
                "scores": table,
                "front": front(table),
                "vs_stock": comparisons,
                "done": not uncertain or n == LOOKS[-1],
            }
            write(root / f"{size}G" / f"look-{n}.json", results[size])
        if n in LOOKS:
            combined = {}
            for name in names:
                values = [results[s]["scores"][name] for s in sizes]
                combined[name] = [max(v) for v in zip(*values)] if all(values) else None
            complete = all(r["done"] for r in results.values())
            write(
                root / "validation.json",
                {
                    "complete": complete,
                    "per_interval_alpha": alpha,
                    "margins": MARGINS,
                    "sizes": results,
                    "scores": combined,
                    "front": front(combined),
                },
            )
            if complete:
                return


def main(out):
    screen = json.loads((out / "screen.json").read_text())
    if not screen["sizes"] or not screen["seeds"] or "combined" not in screen["scores"]:
        raise ValueError("incomplete screening report")
    names = list(dict.fromkeys(["stock", "combined", *screen["front"]]))
    for name in names:
        if name not in profiles(4096) and (
            len(name.split("-")) != 7 or not all(v.isdecimal() for v in name.split("-"))
        ):
            raise ValueError("invalid finalist")
    os.environ["PATH"] = str(Path.home() / ".cache/omarchy-vmm/bin") + ":" + os.environ["PATH"]
    root = out / "confirmation"
    root.mkdir(exist_ok=True)
    manifest = {
        "screen": screen,
        "arms": names,
        "looks": list(LOOKS),
        "margins": MARGINS,
        "kernel": platform.release(),
        "qemu": sp.check_output(["qemu-system-x86_64", "--version"], text=True).splitlines()[0],
        "revision": sp.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True).strip(),
        "code": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    path = root / "design.json"
    if path.exists() and manifest != json.loads(path.read_text()):
        raise RuntimeError("validation design changed")
    write(path, manifest)
    validate(root, screen["sizes"], names, runner["image_dir"]())


if __name__ == "__main__":
    directory = Path(sys.argv[1]).resolve()
    with (directory / ".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        main(directory)
