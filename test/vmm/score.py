"""Pareto archive over measured curves. All objectives are minimized."""

import statistics


def objectives(row):
    return (row["worst_ms"], row["cache_ms"] + 1000 * row["write_s"], row["full_pct"])


def front(table):
    def dominates(x, y):
        return all(a <= b for a, b in zip(x, y)) and x != y

    return {
        name: y
        for name, y in table.items()
        if y is not None and not any(x and dominates(x, y) for x in table.values())
    }


def capacity_report(groups):
    """Compare matched rows by tier. A positive fourth score means lost headroom."""
    medians, tiers = {}, {}
    counts = {}
    for size, baseline in groups["stock"].items():
        counts[size] = len(baseline)
        medians[size], tiers[size] = {}, {}
        for name, sizes in groups.items():
            rows = sizes[size]
            if not rows or len(rows) != len(baseline):
                raise ValueError("incomplete block")
            if not all(r["safe"] for r in rows):
                medians[size][name] = tiers[size][name] = None
                continue
            values = [r.get("leak_mib") for r in rows]
            if any(type(v) is not int or v <= 0 for v in values):
                raise ValueError("missing allocation checkpoint")
            medians[size][name] = statistics.median(values)
            tiers[size][name] = [statistics.median(v) for v in zip(*map(objectives, rows))]
        stock = medians[size]["stock"]
        if stock is None:
            raise ValueError(f"unsafe stock at {size} GiB, cannot normalize capacity")
        for name, vector in tiers[size].items():
            if vector is not None:
                vector.append(100 * (stock - medians[size][name]) / stock)

    table = {}
    for name in groups:
        vectors = [tier[name] for tier in tiers.values()]
        table[name] = [max(v) for v in zip(*vectors)] if all(vectors) else None
    return {
        "n": counts,
        "median_mib": medians,
        "scores": table,
        "front": front(table),
        "stock_floor_front": front({k: v for k, v in table.items() if v and v[3] <= 0}),
        "by_ram": {s: front(t) for s, t in tiers.items()},
        "tier_scores": tiers,
    }
