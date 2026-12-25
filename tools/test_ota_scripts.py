"""Tests: tools/ota/README.md, Hop detection.

Runs the OTA scripts from a temporary copy against a simulated feeder: stub
MQTT clients keep the active bank in a file, and an OTA command downloads the
image in one plain GET before switching bank.
"""

import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

OTA = Path(__file__).resolve().parent / "ota"

MOSQUITTO_SUB = """#!/bin/sh
printf '{"state":"idle","pct":0,"error":"","bank":"%s"}\\n' "$(cat "$SIM/bank")"
"""
MOSQUITTO_PUB = """#!/bin/bash
while [ $# -gt 0 ]; do
    case "$1" in -t) topic="$2"; shift ;; -m) msg="$2"; shift ;; esac
    shift
done
case "$topic" in */cmd/ota) ;; *) exit 0 ;; esac
url="$(sed -E 's/.*"url":"([^"]+)".*/\\1/' <<<"$msg")"
curl -sf -o /dev/null "$url" || exit 1
case "$url" in *_a.bin) echo A ;; *) echo B ;; esac >"$SIM/bank"
"""


class OtaScripts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ota = self.root / "tools/ota"
        self.ota.mkdir(parents=True)
        for script in [*OTA.glob("*.sh"), *OTA.glob("*.py")]:
            shutil.copy(script, self.ota)
        flash = self.root / "firmware/flash"
        flash.mkdir(parents=True)
        for bank in "ab":
            (flash / f"petfeeder_{bank}.bin").write_bytes(os.urandom(4096))
        stubs = self.root / "bin"
        stubs.mkdir()
        for name, text in {"mosquitto_sub": MOSQUITTO_SUB,
                           "mosquitto_pub": MOSQUITTO_PUB,
                           "fuser": "#!/bin/sh\nexit 1\n"}.items():
            (stubs / name).write_text(text)
            (stubs / name).chmod(0o755)
        with socket.socket() as s:
            s.bind(("", 0))
            port = s.getsockname()[1]
        self.bank("A")
        self.log = self.root / "http.log"
        self.log.write_text('10.0.0.1 - "GET /petfeeder_a.bin HTTP/1.1" 206 -\n')
        self.env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}",
                    "SIM": str(self.root), "HTTP_PORT": str(port),
                    "UART_DEV": str(self.root / "no-such-tty"),
                    "MQTT_HOST": "invalid.test", "POLL_INTERVAL": "0.2",
                    "PROGRESS_TIMEOUT": "3", "HOP_TIMEOUT": "10"}

    def bank(self, value):
        (self.root / "bank").write_text(value)

    def run_script(self, name, *args):
        r = subprocess.run([str(self.ota / name), *args], env=self.env, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=50)
        return r.returncode, r.stdout

    def wait_hop(self, *args):
        return self.run_script("ota-wait-hop.sh", "--want-bank", "B",
                               "--http-log", str(self.log), *args)

    def add_get(self, status):
        with self.log.open("a") as f:
            f.write(f'10.0.0.2 - "GET /petfeeder_b.bin HTTP/1.1" {status} -\n')

    def test_full_and_range_downloads_count(self):
        for status in (200, 206):
            with self.subTest(status):
                self.bank("A")

                def feeder():
                    time.sleep(0.8)
                    self.add_get(status)
                    self.bank("B")

                t = threading.Thread(target=feeder)
                t.start()
                rc, out = self.wait_hop()
                t.join()
                self.assertEqual(rc, 0, out)

    def test_download_before_watcher_starts_counts(self):
        self.add_get(200)
        self.bank("B")
        rc, out = self.wait_hop("--http-baseline", "1")
        self.assertEqual(rc, 0, out)

    def test_no_download_fails(self):
        self.add_get(404)
        self.bank("B")
        rc, out = self.wait_hop("--http-baseline", "1")
        self.assertNotEqual(rc, 0, out)
        self.assertIn("OTA never started", out)

    def test_round_trip_without_serial_adapter(self):
        rc, out = self.run_script("ota-ab-roundtrip.sh", "abc123")
        self.assertEqual(rc, 0, out)
        self.assertIn("SUCCESS: both directions validated", out)


if __name__ == "__main__":
    unittest.main()
