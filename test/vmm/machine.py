"""Boot one disposable copy of Omarchy's CI image. No host sudo or shared mounts."""

import base64
import contextlib
import hashlib
import os
import socket
import subprocess as sp
import tempfile
import time
import uuid
from pathlib import Path

BASE = "https://nightly.omarchy.org/stable/4.6.1/537/"
FILES = {
    "base.qcow2": ("omarchy-4.6.1.qcow2", "9009c27e15fb8f272631cc51afea1dd296951d9477fc2ede949b729233ce12a9"),
    "vmlinuz": ("unpacked/vmlinuz", "25e3e1f9660181144113c213eb5ca70cc22c383af3e7677d2652ef296bcd22ca"),
    "initrd": ("unpacked/initrd", "de4719a25afabae3ec13eb7048fe07d5e50fca5e73eea42da0248a745aab58fa"),
    "cmdline": ("unpacked/cmdline", "6af3e6fb409ae5d587fccfcbf930440f18b503393493d77db9fa9bfdb514f228"),
}


def image_dir():
    root = Path(os.getenv("VMM_IMAGE", "~/.cache/omarchy-vmm/537")).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    for name, (url, digest) in FILES.items():
        target = root / name
        path = target if target.exists() else root / (name + ".part")
        if path != target:
            sp.run(["curl", "-fL", "--retry", "3", "-C", "-", "-o", path, BASE + url], check=True)
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise SystemExit(f"Checksum mismatch. Remove {path} and retry.")
        if path != target:
            path.rename(target)
    return root


@contextlib.contextmanager
def boot(image, ram, log):
    identity = str(uuid.uuid4())
    with tempfile.TemporaryDirectory(dir="/var/tmp", prefix="vmm-") as tmp, log.open("wb") as out:
        key = Path(tmp) / "id"
        sp.run(["ssh-keygen", "-qt", "ed25519", "-N", "", "-C", "bench", "-f", key], check=True)
        auth = (
            "d /home/omarchy/.ssh 0700 omarchy omarchy -\n"
            "f+ /home/omarchy/.ssh/authorized_keys 0600 omarchy omarchy - "
            + key.with_suffix(".pub").read_text()
        )
        token = base64.b64encode(auth.encode()).decode()
        disk = Path(tmp) / "run.qcow2"
        sp.run(
            ["qemu-img", "create", "-qf", "qcow2", "-b", image / "base.qcow2", "-F", "qcow2", disk],
            check=True,
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        cmd = [
            "qemu-system-x86_64",
            "-machine",
            "q35,accel=kvm",
            "-cpu",
            "host",
            "-smp",
            "4",
            "-m",
            f"{ram}M",
            "-uuid",
            identity,
            "-display",
            "none",
            "-serial",
            "stdio",
            "-no-reboot",
            "-monitor",
            "none",
            "-kernel",
            image / "vmlinuz",
            "-initrd",
            image / "initrd",
            "-append",
            (image / "cmdline").read_text().strip() + " systemd.mask=dev-zram0.swap",
            "-drive",
            f"file={disk},format=qcow2,if=virtio,cache=none,discard=unmap",
            "-device",
            "virtio-vga",
            "-device",
            "virtio-rng-pci",
            "-smbios",
            "type=11,value=io.systemd.credential.binary:tmpfiles.extra=" + token,
            "-netdev",
            f"user,id=n,restrict=on,hostfwd=tcp:127.0.0.1:{port}-:22",
            "-device",
            "virtio-net-pci,netdev=n",
        ]
        ssh = [
            "ssh",
            "-F",
            "/dev/null",
            "-T",
            "-i",
            key,
            "-p",
            str(port),
            "-oBatchMode=yes",
            "-oIdentitiesOnly=yes",
            "-oConnectTimeout=3",
            "-oLogLevel=ERROR",
            "-oStrictHostKeyChecking=accept-new",
            "-oUserKnownHostsFile=" + tmp + "/hosts",
            "omarchy@127.0.0.1",
        ]
        vm = sp.Popen(cmd, stdout=out, stderr=out, stdin=sp.DEVNULL)
        try:
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline and vm.poll() is None:
                if not sp.run(
                    ssh + ["systemctl --user show-environment | grep -q ^HYPRLAND_INSTANCE_SIGNATURE="],
                    capture_output=True,
                    check=False,
                    timeout=15,
                ).returncode:
                    yield ssh, identity
                    return
                time.sleep(1)
            raise RuntimeError(f"Guest did not start. See {log}")
        finally:
            vm.terminate()
            try:
                vm.wait(8)
            except sp.TimeoutExpired:
                vm.kill()
                vm.wait()
