"""Two counterbalanced blocks for workload calibration. No policy selection."""

import argparse
import random
import subprocess as sp
from pathlib import Path

from calibration import audit, check_batch
from confirm import HERE, cool, host, write


def design():
    loads = [(s, 0) for s in (2, 4, 8, 12, 16)] + [(8, 540), (12, 900), (16, 1260)]
    rng = random.Random(5182)
    first = {load: rng.randrange(2) for load in loads}
    runs = []
    for block, seed in enumerate((71001, 71002)):
        rng.shuffle(loads)
        for size, frames in loads:
            order = ["stock", "combined"]
            if first[size, frames] != block:
                order.reverse()
            for name in order:
                runs.append((size, frames, seed, name))
    return runs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    root = args.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    runs = design()
    revision = sp.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True).strip()
    write(root / "design.json", {"revision": revision, "runs": runs})
    report = []
    for i, (size, frames, seed, name) in enumerate(runs, 1):
        folder = root / f"{size}G-{frames}-{seed}-{name}"
        print(i, len(runs), folder.name, flush=True)
        cool()
        before = host()
        with folder.with_suffix(".log").open("w") as log:
            result = sp.run(
                [
                    HERE / "desktop-pilot",
                    "--ram",
                    str(size),
                    "--seed",
                    str(seed),
                    "--policy",
                    name,
                    "--frames",
                    str(frames),
                    "--out",
                    folder,
                ],
                stdout=log,
                stderr=sp.STDOUT,
                check=False,
            )
        after = host()
        write(folder.with_suffix(".host.json"), {"before": before, "after": after, "exit": result.returncode})
        row = audit(folder)
        if (row["size"], row["frames"], row["seed"], row["policy"]) != (size, frames, seed, name):
            raise RuntimeError(f"unexpected trial {folder}")
        row["host_swap_changed"] = before["swap_pages"] != after["swap_pages"]
        report.append(row)
        write(root / "trials.json", report)
        for heavy in (False, True):
            check_batch([r for r in report if bool(r["frames"]) == heavy])
        if result.returncode and len(report) > 1 and report[-2]["status"] == "failed":
            raise RuntimeError("two consecutive failed trials, inspect logs")
    print("Calibration complete", flush=True)


if __name__ == "__main__":
    main()
