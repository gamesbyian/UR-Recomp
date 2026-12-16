"""Standalone read-only Circuit rank admission controls (no game credit)."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class TestBaldosaStockCircuitRankObserver(unittest.TestCase):
    def test_source_observer(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "circuit-rank"
            subprocess.run([
                os.environ.get("CXX", "c++"), "-std=c++17", "-Wall", "-Wextra",
                "-Werror", "-I", str(ROOT / "native/product"),
                str(ROOT / "tests/native/baldosa_stock_circuit_rank_observer_test.cpp"),
                "-o", str(binary),
            ], check=True)
            subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    unittest.main()
