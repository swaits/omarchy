"""Pareto archive over measured curves. All objectives are minimized."""

import statistics


def objectives(row):
    return (row["worst_ms"], row["cache_ms"] + 1000 * row["write_s"], row["full_pct"])


def scores(rows, sizes, seeds):
    # Require every replicate. A wrong kill anywhere disqualifies a curve.
    if any(not rows[s, seed]["safe"] for s in sizes for seed in seeds):
        return None
    return [
        max(statistics.median(objectives(rows[s, seed])[i] for seed in seeds) for s in sizes)
        for i in range(3)
    ]


def front(table):
    def dominates(x, y):
        return all(a <= b for a, b in zip(x, y)) and x != y

    return {
        name: y
        for name, y in table.items()
        if y is not None and not any(x and dominates(x, y) for x in table.values())
    }
