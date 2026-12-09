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

    def test_manifest_binding(self):
        report = {"coverage":{"start":0,"end":0},
                  "source_identity":{"masked_wram_bytes":0,"masked_sram_bytes":0,
                                     "original_frame_origin":1017,"native_frame_origin":1017},
                  "rows":[{"relative_frame":0,"types":{}}],
                  "raw_retained_members":[]}
        for kind,size in a.SIZES.items():
            digest = a.sha(bytes(size))
            report["rows"][0]["types"][kind] = {"original_sha256":digest,
                                                  "native_sha256":digest,
                                                  "unmasked_differing_byte_count":0}
            for guest in a.GUESTS:
                report["raw_retained_members"].append({"relative_frame":0,
                    "actual_host_frame":1017,"guest":guest,"kind":kind,
                    "member":f"{guest}-relative-000000-{kind}.bin","sha256":digest})
        self.assertEqual(len(a.groups(report)),4)
        report["raw_retained_members"][0]["actual_host_frame"]=1018
        with self.assertRaises(ValueError): a.groups(report)
        report["raw_retained_members"][0]["actual_host_frame"]=1017
        report["source_identity"]["masked_wram_bytes"]=1
        with self.assertRaises(ValueError): a.groups(report)
        report["source_identity"]["masked_wram_bytes"]=0
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for guest in a.GUESTS:
                for kind,size in a.SIZES.items():
                    with gzip.open(a.stream_path(root,guest,kind),"wb") as f:
                        f.write(bytes(size))
            self.assertEqual(a.verify(report,root)["raw_members_reconstructed"],4)
            report["rows"][0]["types"]["wram"]["unmasked_differing_byte_count"]=1
            with self.assertRaises(ValueError): a.verify(report,root)

if __name__=="__main__": unittest.main()
