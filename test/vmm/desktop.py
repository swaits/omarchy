"""Guest-only desktop replay. Chrome uses its private debugging pipe, never a TCP port."""

import html
import json
import random
import shutil
import signal
import subprocess as sp
import sys
import time
from pathlib import Path


def tab_order(n, seed, active):
    order = list(range(n))
    random.Random(seed).shuffle(order)
    if order[0] == active:
        order.reverse()
    return order


def check_return(expected, actual):
    if actual != expected:
        raise RuntimeError("tab reloaded, hidden, lost edits or returned incorrect content")


def media_delta(before, after):
    frames, drops = (b - a for a, b in zip(before, after))
    if drops < 0 or frames <= drops:
        raise RuntimeError("video did not advance")
    return {"frames": frames, "dropped": drops}


def scope(name):
    return [
        "systemd-run",
        "--user",
        "--scope",
        "--quiet",
        "--slice=app-graphical.slice",
        "--unit=vmm-" + name,
        "prlimit",
        "--core=1:1",
        "--",
    ]


class Chrome:
    def __init__(self, profile):
        browser = (
            shutil.which("google-chrome-stable") or shutil.which("google-chrome") or shutil.which("chromium")
        )
        if not browser:
            raise RuntimeError("Chrome or Chromium required")
        self.version = sp.check_output([browser, "--version"], text=True).strip()
        self.proc = sp.Popen(
            [
                *scope(profile),
                "bash",
                "-c",
                'exec "$@" 3<&0 4>&1 </dev/null >/dev/null',
                "chrome",
                browser,
                "--remote-debugging-pipe",
                "--no-first-run",
                "--no-default-browser-check",
                "--mute-audio",
                "--disable-background-networking",
                "--autoplay-policy=no-user-gesture-required",
                "--user-data-dir=" + str(Path(profile).resolve()),
                "about:blank",
            ],
            stdin=sp.PIPE,
            stdout=sp.PIPE,
            stderr=sys.stderr,
        )
        self.seq = 0
        self.pending = b""
        self.call("Target.setDiscoverTargets", discover=True)

    timeout_s = 30

    def call(self, method, session=None, **params):
        # This guest driver runs on the main thread. Bound writes and reads
        # together, even if unrelated browser events keep arriving.
        def expired(*_):
            raise TimeoutError(f"Chrome did not answer {method} within {self.timeout_s}s")

        previous = signal.signal(signal.SIGALRM, expired)
        try:
            signal.setitimer(signal.ITIMER_REAL, self.timeout_s)
            return self._exchange(method, session, params)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)

    def _exchange(self, method, session, params):
        self.seq += 1
        msg = {"id": self.seq, "method": method, "params": params}
        if session:
            msg["sessionId"] = session
        self.proc.stdin.write(json.dumps(msg).encode() + b"\0")
        self.proc.stdin.flush()
        while True:
            while b"\0" not in self.pending:
                data = self.proc.stdout.read1(65536)
                if not data:
                    raise RuntimeError("browser disconnected")
                self.pending += data
            raw, self.pending = self.pending.split(b"\0", 1)
            reply = json.loads(raw)
            if reply.get("method") in ("Inspector.targetCrashed", "Target.targetCrashed"):
                raise RuntimeError(f"Chrome target crashed during {method}")
            if reply.get("id") == self.seq:
                if "error" in reply:
                    raise RuntimeError(reply["error"])
                return reply["result"]

    def js(self, session, code):
        result = self.call(
            "Runtime.evaluate", session, expression=code, awaitPromise=True, returnByValue=True
        )
        if "exceptionDetails" in result:
            raise RuntimeError(result["exceptionDetails"])
        return result["result"]["value"]

    def open(self, path, window=False):
        target = self.call("Target.createTarget", url=path.resolve().as_uri(), newWindow=window)["targetId"]
        session = self.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
        for _ in range(200):
            if self.js(session, "location.protocol==='file:' && document.readyState==='complete'"):
                return target, session
            time.sleep(0.05)
        raise RuntimeError("page failed to load")


def counters():
    vm = dict(line.split() for line in Path("/proc/vmstat").read_text().splitlines())
    data = {k: int(vm[k]) for k in ("pswpin", "pswpout", "workingset_refault_file", "pgmajfault")}
    data["full_us"] = int(Path("/proc/pressure/memory").read_text().split("total=")[-1])
    return data


def replay(seed, frames):
    import export

    # Pinned repository documents. Each tab has its own JS heap and editable draft.
    docs = sorted(Path("bin").glob("omarchy*"))
    random.Random(seed).shuffle(docs)
    sp.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=1280x720:rate=30",
            "-t",
            "6",
            "-c:v",
            "libvpx",
            "-deadline",
            "realtime",
            "-cpu-used",
            "8",
            "clip.webm",
        ],
        check=True,
    )
    Path("video.html").write_text('<video id="v" autoplay muted loop width="640" src="clip.webm"></video>')
    browser = Chrome("profile")
    player = Chrome("media")
    _, video = player.open(Path("video.html"), window=True)
    player.js(video, "v.play().then(()=>true)")
    quality = "(()=>{let q=v.getVideoPlaybackQuality();return [q.totalVideoFrames,q.droppedVideoFrames]})()"
    tabs, stages = [], []
    pictures = sorted(Path("images").glob("*.webp"))
    random.Random(seed).shuffle(pictures)
    for count in (6, 18, 36):
        vm = counters()
        opening = time.monotonic()
        while len(tabs) < count:
            i = len(tabs)
            text = "\n".join(p.read_text(errors="replace") for p in docs[i * 18 : (i + 1) * 18])
            path = Path(f"source-{i}.html")
            gallery = (
                "".join(f'<img width="640" src="{img}">' for img in pictures[i : i + 5]) if i % 3 == 1 else ""
            )
            path.write_text(
                '<textarea id="draft"></textarea><input id="query"><main></main><pre hidden>'
                + html.escape(text)
                + "</pre>"
                + gallery
                + '<script src="reader.js"></script>'
            )
            target, session = browser.open(path)
            state = browser.js(session, "state()")
            if not state[2] or not state[3]:
                raise RuntimeError("source tab did not initialize")
            tabs.append((target, state))
            browser.call("Target.detachFromTarget", sessionId=session)
        group = Path("/sys/fs/cgroup") / Path("/proc/self/cgroup").read_text().strip().split("::/")[1]
        groups = {name: group.parent / f"vmm-{name}.scope" for name in ("profile", "media")}
        job = None
        extra = {}
        if count == 36 and frames:
            launched = time.monotonic()
            job = export.export(scope("export"), frames)
            export.ready(job, frames)
            extra = {
                "frames": frames,
                "lead_s": time.monotonic() - launched,
                "overlap": 0,
                "peak_bytes": 0,
                "swapped_bytes": 0,
            }
            cgroup = group.parent / "vmm-export.scope"
        before = player.js(video, quality)
        start = time.monotonic()
        work = sp.Popen([*scope(f"build-{count}"), "foot", "bash", "work.sh", str(count)], stdout=sp.DEVNULL)
        times = []
        for i in tab_order(count, seed, count - 1):
            if job and job.poll() is None:
                extra["overlap"] += 1
                for key, stat in (("peak_bytes", "memory.peak"), ("swapped_bytes", "memory.swap.current")):
                    try:
                        extra[key] = max(extra[key], int((cgroup / stat).read_text()))
                    except FileNotFoundError:
                        pass
            target, state = tabs[i]
            t = time.monotonic()
            browser.call("Target.activateTarget", targetId=target)
            session = browser.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
            result = browser.js(session, "interact()")
            check_return(state, result)
            times.append((time.monotonic() - t) * 1000)
            browser.call("Target.detachFromTarget", sessionId=session)
            time.sleep(0.35)
        if work.wait(timeout=45) or not Path(f"done-{count}").is_file():
            raise RuntimeError("terminal work failed")
        if job:
            export.finish(job, frames)
            extra["verified_s"] = time.monotonic() - launched
        elapsed = time.monotonic() - start
        media = media_delta(before, player.js(video, quality))
        stage = {
            "export": extra,
            "tabs": count,
            "open_s": start - opening,
            "available_kib": int(Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0]),
            "switch_ms": times,
            "apps": {
                name: {
                    k: int((g / k).read_text())
                    for k in ("memory.current", "memory.swap.current", "memory.peak")
                }
                for name, g in groups.items()
            },
            "work_s": float(Path(f"done-{count}").read_text()),
            "elapsed_s": elapsed,
            "media": media,
            "vm_delta": {k: v - vm[k] for k, v in counters().items()},
        }
        stages.append(stage)
        print(json.dumps(stage), file=sys.stderr, flush=True)
    for app in (browser, player):
        app.call("Browser.close")
        app.proc.wait(timeout=10)
    return {"browser": browser.version, "stages": stages}


if __name__ == "__main__":
    if (
        sp.check_output(["systemd-detect-virt"], text=True).strip() != "kvm"
        or "/app-graphical.slice/" not in Path("/proc/self/cgroup").read_text()
    ):
        sys.exit("guest graphical scope required")
    from guest import Policy, verify

    verify(Policy(**json.loads(sys.argv[2])))
    print(json.dumps(replay(int(sys.argv[1]), int(sys.argv[3]))))
