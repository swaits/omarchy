"""Audit application replay coverage before comparing policies. Include failed boots."""

import json
import math
import sys
from pathlib import Path


def summarize(stage):
    times = sorted(stage["switch_ms"])
    work, elapsed = stage["work_s"], stage["elapsed_s"]
    if len(times) != stage["tabs"] or not all(math.isfinite(x) and x > 0 for x in [*times, work, elapsed]):
        raise ValueError("missing or invalid application timings")
    media, vm = stage["media"], stage["vm_delta"]
    if not 0 <= media["dropped"] < media["frames"] or work > elapsed:
        raise ValueError("inconsistent media or work counters")
    fps = (media["frames"] - media["dropped"]) / elapsed
    return {
        "tabs": len(times),
        "export": stage.get("export", {}),
        "p95_ms": times[math.ceil(len(times) * 0.95) - 1],
        "worst_ms": times[-1],
        "work_s": work,
        "delivered_fps": fps,
        # A descriptive flag for this 30 fps clip, never an exclusion rule.
        "playback_kept_up": fps >= 27,
        "swap_round_trip": vm["pswpin"] > 0 and vm["pswpout"] > 0,
        "vm_delta": vm,
        "apps": stage.get("apps"),
    }


def oom_victims(folder):
    journal = folder / "kernel.log"
    if not journal.exists():
        return []
    lines = journal.read_text().splitlines()
    victims = [
        line for line in lines if "Killed process " in line or ("systemd-oomd[" in line and "Killed " in line)
    ]
    return victims or [line for line in lines if "oom-kill:constraint" in line]


def audit(folder):
    failure = folder / "failure.json"
    if failure.exists():
        record = json.loads(failure.read_text())
        inputs = folder / "inputs.json"
        return {
            "trial": folder.name,
            "status": "failed",
            "workflow": json.loads(inputs.read_text())["workflow"] if inputs.exists() else None,
            "error": record["error"],
            "victims": record.get("victims") or oom_victims(folder),
            "frames": record.get("frames", 0),
            **{k: record[k] for k in ("size", "seed", "policy")},
        }
    record = json.loads((folder / "result.json").read_text())
    if [s["tabs"] for s in record["stages"]] != [6, 18, 36]:
        raise ValueError(f"incomplete workflow in {folder}")
    return {
        "trial": folder.name,
        "size": record["size"],
        "seed": record["seed"],
        "policy": record["name"],
        "status": "completed" if record["safe"] and not record["victims"] else "unsafe",
        "browser": record["browser"],
        "frames": record["stages"][-1].get("export", {}).get("frames", 0),
        "workflow": record.get("workflow", "initial-pilot"),
        "stages": [summarize(s) for s in record["stages"]],
    }


def check_batch(records):
    lengths = {}
    for row in records:
        frames = row.get("frames", 0)
        if lengths.setdefault(row["size"], frames) != frames:
            raise ValueError("different export lengths at the same RAM tier")
    completed = [r for r in records if r["status"] != "failed"]
    if len({(r["workflow"], r["browser"]) for r in completed}) > 1:
        raise ValueError("workload or browser changed, report batches separately")
    if len({(r["size"], r["policy"], r["seed"]) for r in completed}) != len(completed):
        raise ValueError("duplicate timing sample")


if __name__ == "__main__":
    records = [audit(Path(arg)) for arg in sys.argv[1:]]
    check_batch(records)
    print(json.dumps(records, allow_nan=False, indent=2))
