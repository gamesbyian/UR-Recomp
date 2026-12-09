import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from qa01_zoo_contiguous_archive import copy_required

class ArchiveTests(unittest.TestCase):
    def test_exact_copy(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=Path(d)/"a",Path(d)/"b"
            a.write_bytes(b"abc")
            copy_required(a,b,3)
            self.assertEqual(b.read_bytes(),b"abc")
            with self.assertRaises(ValueError):
                copy_required(a,b,3)

    def test_missing_and_truncated(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=Path(d)/"a",Path(d)/"b"
            with self.assertRaises(ValueError):
                copy_required(a,b,3)
            a.write_bytes(b"ab")
            with self.assertRaises(ValueError):
                copy_required(a,b,3)
            self.assertFalse(b.exists())

if __name__=="__main__":
    unittest.main()
