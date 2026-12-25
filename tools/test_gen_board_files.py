"""Tests: spec/40-architecture/build-integration.md, Generated board files."""

import importlib.util
import re
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "gen_board_files", REPO / "tools" / "gen-board-files.py")
gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen)

MEMORY_MAP = (REPO / "firmware/inc/memory_map.h").read_text()
PINS = (REPO / "firmware/board/iv2001/pins.conf").read_text()

TEMPLATE = """\
MEMORY
{
  ROM_BL(rx) : ORIGIN = 0x1, LENGTH = 1K
  ROM_RTOS(rx)   : ORIGIN = 0x2, LENGTH = 2K
  ROM_NVDM_RESERVED(rx) : ORIGIN = 0x3, LENGTH = 3K
  WIFI_TXPOWER_DATA(rx) : ORIGIN = 0x4, LENGTH = 4K
}
SECTIONS { .text : { *(.text) } > ROM_RTOS }
"""


def regions(script):
    return {m[1]: (int(m[2], 0), m[3]) for m in re.finditer(
        r"(\w+)\s*\(\w+\)\s*:\s*ORIGIN = (\w+), LENGTH = (\w+)", script)}


def defines(header):
    return dict(re.findall(r"^#define (\w+)\s+(\w+)$", header, re.M))


def with_row(gpio, row):
    return re.sub(rf"^\s*{gpio}\s.*$", row, PINS, flags=re.M)


class LinkerScripts(unittest.TestCase):
    def test_banks_match_partition_layout(self):
        shared = {"ROM_NVDM_RESERVED": (0x081EE000, "64K"),
                  "WIFI_TXPOWER_DATA": (0x081FE000, "4K"),
                  "ROM_BL": (0x1, "1K")}
        a = regions(gen.linker_script(TEMPLATE, MEMORY_MAP, "A"))
        b = regions(gen.linker_script(TEMPLATE, MEMORY_MAP, "B"))
        self.assertEqual(a, {**shared, "ROM_RTOS": (0x08012000, "952K")})
        self.assertEqual(b, {**shared, "ROM_RTOS": (0x08100000, "952K")})

    def test_rest_of_template_unchanged(self):
        out = gen.linker_script(TEMPLATE, MEMORY_MAP, "A")
        self.assertTrue(out.endswith(TEMPLATE.split("}\n", 1)[1]))

    def test_region_must_appear_exactly_once(self):
        line = "  ROM_RTOS(rx)   : ORIGIN = 0x2, LENGTH = 2K\n"
        for bad in (TEMPLATE.replace(line, ""), TEMPLATE.replace(line, line * 2)):
            with self.assertRaises(gen.GenError):
                gen.linker_script(bad, MEMORY_MAP, "A")


class Pinmux(unittest.TestCase):
    def test_committed_table(self):
        d = defines(gen.pin_header(PINS))
        want_mode = {4: "3", 17: "6", 21: "1", 22: "1"}
        want_pu = {1, 4, 21}
        for n in range(23):
            self.assertEqual(d[f"GPIO_PORT{n}_MODE"], want_mode.get(n, "0"), n)
            self.assertEqual(d[f"GPIO_PORT{n}_DIR"], "1" if n == 1 else "0", n)
            self.assertEqual(d[f"GPIO_PORT{n}_OUTPUT_LEVEL"], "0", n)
            self.assertEqual(d[f"GPIO_PORT{n}_PU"], str(int(n in want_pu)), n)
            self.assertEqual(d[f"GPIO_PORT{n}_PD"], "0", n)
        for n in range(11, 17):
            for f in ("PUPD", "R0", "R1"):
                self.assertEqual(d[f"GPIO_PORT{n}_{f}"], "0")
        self.assertEqual(d["EPT_GPIO_PIN_MASK_0"].lower(), "0x7fffff")

    def test_pull_down_and_output_high(self):
        d = defines(gen.pin_header(with_row(5, "5 0 out 1 down")))
        self.assertEqual((d["GPIO_PORT5_DIR"], d["GPIO_PORT5_OUTPUT_LEVEL"],
                          d["GPIO_PORT5_PU"], d["GPIO_PORT5_PD"]),
                         ("1", "1", "0", "1"))

    def test_rejects_bad_tables(self):
        bad = {
            "missing pin": with_row(5, ""),
            "duplicate pin": PINS + "5 0 in 0 none\n",
            "out of range": PINS + "23 0 in 0 none\n",
            "bad mode": with_row(5, "5 11 in 0 none"),
            "bad dir": with_row(5, "5 0 sideways 0 none"),
            "bad level": with_row(5, "5 0 in 2 none"),
            "bad pull": with_row(5, "5 0 in 0 maybe"),
            "short row": with_row(5, "5 0 in"),
            "PUPD pin pull": with_row(13, "13 nc in 0 up"),
        }
        for name, table in bad.items():
            with self.subTest(name), self.assertRaises(gen.GenError):
                gen.pin_header(table)


class CommandLine(unittest.TestCase):
    def run_main(self, template):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "t.ld").write_text(template)
        out = root / "app"
        rc = gen.main(["--template", str(root / "t.ld"), "--out", str(out)])
        return rc, sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file())

    def test_writes_all_files(self):
        self.assertEqual(self.run_main(TEMPLATE), (0, [
            "GCC/mt7682_flash_A.ld", "GCC/mt7682_flash_B.ld", "gen/ept_gpio_drv.h"]))

    def test_error_writes_nothing(self):
        rc, files = self.run_main("MEMORY { }\n")
        self.assertNotEqual(rc, 0)
        self.assertEqual(files, [])


if __name__ == "__main__":
    unittest.main()
