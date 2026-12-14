"""Build a reversed proxy of a 4K timeline and check frame order before encoding."""

import subprocess as sp
import time
from pathlib import Path


def verify(source, output, frames):
    if len(source) != frames or source[::-1] != output or len(set(source)) < 2:
        raise ValueError("missing, frozen or misordered export frames")


def hashes(name):
    return [
        line.split(",")[-1].strip()
        for line in Path(name).read_text().splitlines()
        if line and not line.startswith("#")
    ]


def export(scope, frames):
    # Limit the input before reversal. Both fingerprint branches use the same
    # resampling. Only tiny luma thumbnails go to the checksum muxers.
    graph = (
        f"trim=end_frame={frames},scale=3840:2160:flags=bilinear,format=yuv420p,split[a][b];"
        "[a]scale=64:36,format=gray[forward];"
        "[b]reverse,split[c][d];[c]scale=64:36,format=gray[back];"
        "[d]scale=1280:720:flags=bilinear[proxy]"
    )
    return sp.Popen(
        [
            *scope,
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-filter_complex_threads",
            "2",
            "-readrate",
            # Pace short clips across the tab-return interval too.
            str(min(1.25, frames / 450)),
            "-stream_loop",
            "-1",
            "-i",
            "clip.webm",
            "-filter_complex",
            graph,
            "-map",
            "[forward]",
            "-flush_packets",
            "1",
            "-f",
            "framecrc",
            "forward.crc",
            "-map",
            "[back]",
            "-f",
            "framecrc",
            "back.crc",
            "-map",
            "[proxy]",
            "-c:v",
            "libvpx",
            "-threads",
            "2",
            "-deadline",
            "realtime",
            "-cpu-used",
            "8",
            "proxy.webm",
        ]
    )


def ready(process, frames):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline and process.poll() is None:
        if Path("forward.crc").exists() and len(hashes("forward.crc")) >= max(1, frames - 360):
            return
        time.sleep(0.1)
    raise RuntimeError("export never reached the foreground work interval")


def finish(process, frames):
    if process.wait(timeout=120):
        raise RuntimeError("export failed")
    verify(hashes("forward.crc"), hashes("back.crc"), frames)
    decoded = sp.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-count_frames",
            "-show_entries",
            "stream=nb_read_frames",
            "-of",
            "csv=p=0",
            "proxy.webm",
        ],
        text=True,
    )
    if int(decoded.strip()) != frames:
        raise RuntimeError("incomplete video proxy")
