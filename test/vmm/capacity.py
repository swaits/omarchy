"""Re-score a frozen screen and complete independent blocks without changing either."""

import json
import sys
from pathlib import Path

from score import capacity_report


def read(path):
    return json.loads(path.read_text())


def trial(root, size, seed, name):
    row = read(root / f"{size}G" / str(seed) / name / "result.json")
    if (row["size"], row["seed"], row["name"]) != (size, seed, name):
        raise ValueError(f"mismatched trial {size}/{seed}/{name}")
    return row


def analyze(root):
    screen = read(root / "screen.json")
    sizes, seeds = screen["sizes"], screen["seeds"]
    groups = {}
    for name, sources in screen["sources"].items():
        order = iter(sources)
        groups[name] = {s: [trial(root, s, seed, next(order)) for seed in seeds] for s in sizes}
    result = capacity_report(groups)
    for name, old in screen["scores"].items():
        new = result["scores"][name]
        if old != (new[: len(old)] if new else None):
            raise ValueError(f"screen score mismatch for {name}")

    confirm = root / "confirmation"
    design = read(confirm / "design.json")
    if design["screen"] != screen:
        raise ValueError("confirmation used a different screen")
    arms = design["arms"]
    blocks = {}
    for size in sizes:
        blocks[size] = [
            seed
            for seed in range(200001, 200001 + max(design["looks"]))
            if all((confirm / f"{size}G" / str(seed) / a / "result.json").is_file() for a in arms)
        ]
    matched = {a: {s: [trial(confirm, s, b, a) for b in blocks[s]] for s in sizes} for a in arms}
    return {
        "objectives_minimize": ["stall_ms", "work_ms", "full_pct", "capacity_loss_pct"],
        "screen": result,
        "unconfirmed_front": sorted(set(result["front"]) - set(arms)),
        "confirmation_seeds": blocks,
        "confirmation": capacity_report(matched) if all(blocks.values()) else None,
    }


if __name__ == "__main__":
    root = Path(sys.argv[1])
    data = analyze(root)
    temp = root / "capacity.json.tmp"
    temp.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    temp.replace(root / "capacity.json")
