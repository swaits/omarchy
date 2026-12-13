"""Fixed amounts of work in independent desktop app cgroups."""

import os
import random
import sys
import time
from pathlib import Path

kind, count, seed = sys.argv[1:]
if "/app.slice/app-graphical.slice/" not in Path("/proc/self/cgroup").read_text():
    sys.exit("workload outside the guest graphical slice")
rng = random.Random(int(seed))
# Each 4 KiB page is half pseudorandom, half zero. Reuse a small source
# buffer, with a fresh private writable copy for every MiB of pressure.
block = b"".join(rng.randbytes(2048) + bytes(2048) for _ in range(256))
start = time.monotonic()
if kind == "write":
    with open("cache.bin", "wb", buffering=0) as f:
        f.writelines(block for _ in range(int(count)))
        before = time.monotonic()
        os.fsync(f.fileno())
        print((time.monotonic() - before) * 1000)
elif kind == "read":
    buf = bytearray(1024**2)
    with open("cache.bin", "rb", buffering=0) as f:
        for ix in rng.sample(range(int(count)), int(count)):
            f.seek(ix * 64 * len(buf))
            for _ in range(64):
                if f.readinto(buf) != len(buf):
                    sys.exit("short read")
    print((time.monotonic() - start) * 1000)
else:
    pages = []
    for i in range(int(count)):
        pages.append(bytearray(block))
        if kind == "leak" and i % 8 == 7:
            if (i + 1) % 128 == 0:
                print(i + 1, flush=True)
            time.sleep(max(0, start + (i + 1) / max(64, int(count) / 45) - time.monotonic()))
    print("ready", flush=True)
    time.sleep(180)
