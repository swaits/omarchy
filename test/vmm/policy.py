"""Omarchy e5252f5df and the individual memory-policy experiments."""

from dataclasses import asdict, dataclass, replace


@dataclass(frozen=True)
class Policy:
    swap: int
    zram: int
    codec: str
    ttl: int
    dirty: int
    cap: int

    def args(self):
        return " ".join(map(str, asdict(self).values()))


def profiles(mib):
    small = mib <= 9216
    stock = Policy(
        100 if small else 1,
        mib if small else min(mib // 2, 8192),
        "zstd" if small else "lzo-rle",
        0,
        256,
        mib - 11264 if mib >= 57344 else 0,
    )
    changes = {
        "swappiness": {"swap": 100 if mib <= 8192 else 60 if mib < 65536 else 10},
        "zram": {"zram": min(2 * mib, 8192), "codec": "lzo-rle"},
        "mglru": {"ttl": 1000},
        "writeback": {"dirty": min(512, max(64, mib // 16))},
        "cap": {"cap": mib - 11264 if mib >= 40960 else 0},
    }
    combined = replace(stock, **{k: x for v in changes.values() for k, x in v.items()})
    # The one-second protection caused Chrome OOMs with stock zram at 2 GiB.
    # Keeping lzo-rle after removing it still produced multi-second tab stalls.
    if mib <= 4096:
        combined = replace(combined, ttl=0)
    if mib <= 2048:
        combined = replace(combined, codec=stock.codec)
    return {
        "stock": stock,
        **{k: replace(stock, **v) for k, v in changes.items()},
        "combined": combined,
    }


def curve(mib, code):
    # Interpolate over log2 RAM, saturating at the 4 and 32 GiB endpoints.
    from math import log2

    lo, hi, quarters, codec, ttl, ceiling, early = map(int, code.split("-"))
    t = min(1, max(0, log2(mib / 4096) / 3))
    return Policy(
        max(1, round(10 * (lo + (hi - lo) * t))),
        min(mib * quarters // 4, 8192),
        ("lzo-rle", "zstd")[codec],
        ttl * 250,
        max(64, min(mib // 16, 128 * ceiling)),
        mib - 11264 if mib >= (40960 if early else 57344) else 0,
    )
