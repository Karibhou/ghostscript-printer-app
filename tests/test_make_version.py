#!/usr/bin/env python3
"""Check the numeric version passed to the printer application compiler."""

import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class MakeVersionTest(unittest.TestCase):
    def test_numeric_version(self):
        cases = {
            "4": (4, 0, 0, 0),
            "1.0": (1, 0, 0, 0),
            "10.04.02-3": (10, 4, 2, 3),
            "10.07.1-4": (10, 7, 1, 4),
        }
        for version, expected in cases.items():
            with self.subTest(version=version):
                result = subprocess.check_output(
                    ["make", "--no-print-directory", "-s", "-f", "Makefile", "-f", "-",
                     f"VERSION={version}", "print-version"],
                    input="print-version:\n\t@printf '%s %s %s %s\\n' $(MAJOR) $(MINOR) $(PATCH) $(PACKAGE)\n",
                    text=True,
                    cwd=ROOT,
                )
                self.assertEqual(tuple(map(int, result.split())), expected)


if __name__ == "__main__":
    unittest.main()
