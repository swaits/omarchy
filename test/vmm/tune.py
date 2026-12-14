"""Per-tier desktop search. Only complete and independently checked trials can advance."""

import argparse
import fcntl
import itertools
import json
import random
import statistics
import subprocess as sp
from dataclasses import asdict, replace
from pathlib import Path

from calibration import audit
from confirm import HERE, cool, host, write
from policy import profiles
from score import front

# Same work per policy in a tier. Ordinary desktop is also checked on holdout.
LOAD = {2: 0, 4: 180, 8: 540, 12: 900, 16: 1260, 32: 2700}


def policy(name, mib):
    base = profiles(mib)
    if name in base:
        return base[name]
    swap, q, codec, ttl, dirty = map(int, name.split("-"))
    # Zero preserves the baseline. Half RAM deliberately crosses the old
    # 8 GiB ceiling at 32 GiB. Larger fractions keep the small-tier cap.
    zram = base["stock"].zram if q == 0 else mib * q // 4
    if q > 2:
        zram = min(8192, zram)
    return replace(
        base["stock"],
        swap=swap,
        zram=zram,
        codec=("lzo-rle", "zstd")[codec],
        ttl=ttl,
        dirty=dirty,
    )


def grid(size):
    quarters = {2: (4, 8), 4: (4, 8), 8: (2, 4), 12: (2, 4), 16: (1, 2), 32: (0, 2)}
    axes = (
        (60, 100, 150) if size <= 8 else (1, 60, 120),
        quarters[size],
        (0, 1),
        (0, 250) if size <= 4 else (0, 1000),
        (128, 256) if size <= 4 else (256, 512),
    )
    # Preserve names for the reference and hand-designed candidate.
    mib = size * 1024 - 128
    unique = {}
    for name in ["stock", "combined"] + ["-".join(map(str, p)) for p in itertools.product(*axes)]:
        unique.setdefault(policy(name, mib), name)
    return list(unique.values())


def scores(row):
    if row["status"] != "completed":
        return None
    stages = row["stages"]
    final = stages[-1]
    job = final["export"]
    if job and (job["overlap"] < 29 or job["peak_bytes"] <= 0):
        return None
    return [
        max(s["worst_ms"] for s in stages),
        sum(s["work_s"] for s in stages),
        sum(s["vm_delta"]["full_us"] for s in stages) / 1e6,
        job.get("verified_s", 0),
        max(0, 30 - min(s["delivered_fps"] for s in stages)),
    ]


def shortlist(table):
    # Compare the observed front by largest relative regression first.
    stock = table["stock"]
    if not stock:
        raise RuntimeError("stock failed; investigate before ranking")

    def rank(name):
        delta = [
            (a - b) / max(f, b)
            for a, b, f in zip(table[name], stock, (100, 1, 1, 1, 1)[: len(stock)], strict=True)
        ]
        return max(delta), sum(delta), name

    return sorted(set(front(table)) - {"stock"}, key=rank)[:3]


def read(path):
    return json.loads(path.read_text())


def measure(root, size, frames, seed, name):
    folder = root / f"{size}G-{frames}-{seed}-{name}"
    if not (folder / "host.json").exists():
        if folder.exists():
            raise RuntimeError(f"incomplete attempt: inspect {folder}")
        cool()
        before = host()
        if before["available_gib"] < size + 4:
            raise RuntimeError(f"insufficient memory for {size} GiB guest and 4 GiB host reserve")
        with folder.with_suffix(".log").open("x") as log:
            completed = sp.run(
                [
                    HERE / "desktop-pilot",
                    "--ram",
                    str(size),
                    "--frames",
                    str(frames),
                    "--seed",
                    str(seed),
                    "--policy",
                    name,
                    "--out",
                    folder,
                ],
                stdout=log,
                stderr=sp.STDOUT,
                check=False,
            )
        write(folder / "host.json", {"before": before, "after": host(), "exit": completed.returncode})
    data = audit(folder)
    inputs = read(folder / "inputs.json")
    if (data["size"], data["frames"], data["seed"], data["policy"]) != (size, frames, seed, name) or inputs[
        "policy"
    ] != asdict(policy(name, inputs["mib"])):
        raise ValueError(f"mismatched inputs: {folder}")
    if data["status"] == "failed" and not data["victims"]:
        log = folder.with_suffix(".log").read_text(errors="replace")
        if not any(
            message in log
            for message in (
                "Chrome target crashed",
                "Chrome did not answer",
                "tab reloaded, hidden",
                "video did not advance",
                "browser disconnected",
                "subprocess.TimeoutExpired:",
            )
        ):
            raise RuntimeError(f"unclassified failure: inspect {folder}")
    metrics = read(folder / "host.json")
    data["host_swap_changed"] = metrics["before"]["swap_pages"] != metrics["after"]["swap_pages"]
    data["mib"] = inputs["mib"]
    data["scores"] = scores(data)
    return data


def order(size):
    # Start with single-factor contrasts, then cover the entire grid.
    names = grid(size)
    stock = profiles(size * 1024 - 128)["stock"]
    rng = random.Random(8342 + size)
    rng.shuffle(names)

    def distance(name):
        candidate = policy(name, size * 1024 - 128)
        return sum(x != y for x, y in zip(asdict(stock).values(), asdict(candidate).values(), strict=True))

    return sorted(names, key=lambda name: 0 if name == "stock" else 1 if distance(name) == 1 else 2)


def aggregate(rows):
    if any(r is None for r in rows):
        return None
    return [statistics.median(col) for col in zip(*rows, strict=True)]


def tier(size, frames):
    table = {}
    for name in order(size):
        table[name] = yield frames, 81201, name
    if not table["stock"]:
        raise RuntimeError(f"stock failed at {size}G; review this workload")
    # Independent pass on both the pressure workload and ordinary desktop.
    finalists = shortlist(table)
    holdouts = {}
    for load in sorted({0, frames}):
        measurements = {n: [] for n in ["stock", *finalists]}
        for seed in (82301, 82302):
            names = list(measurements)
            random.Random(132 + size + load).shuffle(names)
            if seed == 82302:
                names.reverse()
            for n in names:
                if None not in measurements[n]:
                    measurements[n].append((yield load, seed, n))
        holdouts[load] = {n: aggregate(v) for n, v in measurements.items()}
    # Provisional only. A failed holdout never qualifies, even if its median is fast.
    eligible = []
    for n in ["stock", *finalists]:
        if all(
            arm[n]
            and arm["stock"]
            and all(a <= b + max(f, b * 0.05) for a, b, f in zip(arm[n], arm["stock"], (10, 0, 0.1, 0, 1)))
            for arm in holdouts.values()
        ):
            eligible.append(n)
    # One further fixed capacity step. A crash is a censored load limit,
    # never a reason to drop a lower-load observation.
    limit = frames + 90
    capacity = {}
    for name in eligible:
        capacity[name] = yield limit, 83401, name
    if capacity.get("stock"):
        eligible = [n for n in eligible if capacity[n]]
    return (
        size,
        {
            "screen": table,
            "front": front(table),
            "finalists": finalists,
            "holdouts": holdouts,
            "extra_frames": limit,
            "capacity_check": capacity,
            "eligible": eligible,
        },
    )


def campaign(run, loads=LOAD):
    # Every active tier gets one turn per round. Mixing the order avoids
    # repeatedly assigning the same tier the first (coolest) boot.
    rng = random.Random(8342)
    tiers = {size: tier(size, frames) for size, frames in loads.items()}
    pending = {s: next(stream) for s, stream in tiers.items()}
    while pending:
        sizes = list(pending)
        rng.shuffle(sizes)
        for size in sizes:
            result = run(size, *pending[size])
            try:
                pending[size] = tiers[size].send(result)
            except StopIteration as done:
                del pending[size]
                yield done.value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--boots", type=int, default=24, help="fresh boots this invocation")
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--ram", type=int, choices=sorted(LOAD), help="run only this GiB tier")
    args = parser.parse_args()
    loads = LOAD if args.ram is None else {args.ram: LOAD[args.ram]}
    if args.plan:
        for size, frames in loads.items():
            print(size, frames, len(grid(size)), order(size)[:7])
        return
    root = args.out.resolve()
    root.mkdir(parents=True, exist_ok=True)
    lock = (root / ".lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    revision = sp.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True).strip()
    manifest = {"revision": revision, "grid": {str(s): order(s) for s in loads}}
    if (root / "design.json").exists() and read(root / "design.json") != manifest:
        raise RuntimeError("search design changed")
    write(root / "design.json", manifest)
    seen = {}
    workflows = set()
    browsers = set()
    progress = root / "progress.json"
    totals = {r["trial"]: r for r in read(progress)} if progress.exists() else {}
    fresh = 0

    def run(size, frames, seed, name):
        nonlocal fresh
        key = f"{size}G-{frames}-{seed}-{name}"
        if not (root / key / "host.json").exists():
            if fresh >= args.boots:
                print("Batch complete. Next:", key, flush=True)
                raise SystemExit(0)
            fresh += 1
            print("Boot", fresh, key, flush=True)
        data = measure(root, size, frames, seed, name)
        if seen.setdefault(size, data["mib"]) != data["mib"]:
            raise ValueError("guest MemTotal changed")
        workflows.add(data["workflow"])
        if "browser" in data:
            browsers.add(data["browser"])
        if len(workflows) != 1 or len(browsers) > 1:
            raise ValueError("guest software changed")
        totals[key] = {k: data[k] for k in ("trial", "status", "scores", "host_swap_changed")}
        write(progress, list(totals.values()))
        return data["scores"]

    for size, report in campaign(run, loads):
        write(root / f"{size}G.json", report)
    write(root / "finished.json", {"boots": len(totals)})


if __name__ == "__main__":
    main()
