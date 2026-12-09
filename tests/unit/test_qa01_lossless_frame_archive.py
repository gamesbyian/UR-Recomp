import gzip
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_lossless_frame_archive as a

class LosslessArchive(unittest.TestCase):
    def test_roundtrip_and_truncation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            frames=[bytes(8192),b"z"*8192,bytes(8192)]
            rows=[]
            for i,data in enumerate(frames):
                name=str(i)
                (root/name).write_bytes(data)
                rows.append({"member":name,"sha256":a.sha(data)})
            out=root/"delta.gz"
            a.pack_stream(root,out,rows,8192)
            self.assertEqual(list(a.unpack_stream(out,rows,8192)),frames)
            with gzip.open(out,"wb") as f: f.write(bytes(8192))
            with self.assertRaises(ValueError): list(a.unpack_stream(out,rows,8192))
    def test_reject_hash_and_extra(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            out=root/"delta.gz"
            row={"member":"x","sha256":a.sha(b"abc")}
            (root/"x").write_bytes(b"abd")
            with self.assertRaises(ValueError): a.pack_stream(root,out,[row],3)
            with gzip.open(out,"wb") as f: f.write(b"abd")
            with self.assertRaises(ValueError): list(a.unpack_stream(out,[row],3))
            with gzip.open(out,"wb") as f: f.write(b"abcx")
            with self.assertRaises(ValueError): list(a.unpack_stream(out,[row],3))

if __name__=="__main__": unittest.main()
