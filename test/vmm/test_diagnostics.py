import io
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from calibration import audit
from desktop import Chrome


class Diagnostics(unittest.TestCase):
    def setUp(self):
        self.chrome = Chrome.__new__(Chrome)
        self.chrome.seq = 0
        self.chrome.pending = b""
        self.chrome.proc = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO())

    def test_crash_event_precedes_reply(self):
        for event in ("Inspector.targetCrashed", "Target.targetCrashed"):
            self.chrome.pending = b'{"method":"' + event.encode() + b'"}\0'
            with self.assertRaisesRegex(RuntimeError, "crashed"):
                self.chrome.call("Runtime.evaluate")

    def test_pipe_timeout_and_recovery(self):
        read, write = os.pipe()
        with os.fdopen(write, "wb"), os.fdopen(read, "rb") as stream:
            self.chrome.proc.stdout = stream
            self.chrome.timeout_s = 0.03
            with self.assertRaisesRegex(TimeoutError, "Runtime.evaluate"):
                self.chrome.call("Runtime.evaluate")

    def test_oom_not_obscured_by_ssh_timeout(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "failure.json").write_text(
                '{"size":2,"seed":71001,"policy":"combined","error":"SSH timeout"}'
            )
            (folder / "kernel.log").write_text(
                "kernel: Out of memory: Killed process 3339 (chrome) total-vm:1518943948kB"
            )
            result = audit(folder)
            self.assertEqual(result["status"], "failed")
            self.assertIn("chrome", result["victims"][0])
            self.assertEqual(result["error"], "SSH timeout")
