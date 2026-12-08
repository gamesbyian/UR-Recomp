"""Synthetic negative controls for the host-file witness, not gameplay evidence."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
import qa01_switcher_host_save as host

def battery(score=60000,rider=16):
    raw=bytearray(8192)
    for i,v,r in ((3,score,rider),(53,60000,16),(103,60000,16)):
        raw[0x422+2*i:0x424+2*i]=v.to_bytes(2,"little")
        raw[0x550+i]=r
    checksum=sum(int.from_bytes(raw[0x422+2*i:0x424+2*i],"little") for i in range(150))&65535
    raw[0x54e:0x550]=checksum.to_bytes(2,"little")
    return bytes(raw)

class HostSave(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        self.args=SimpleNamespace(work=root/"work",out=root/"out",rom=root/"rom",native=root/"exe",snesref=root/"ref",core=root/"core")
        self.native=self.args.work/"switcher"/"replay"/"native"
        self.native.mkdir(parents=True)
        (self.args.out/"native").mkdir(parents=True)
        self.seed=self.args.work/"switcher"/"anchored.srm"
        self.seed.write_bytes(battery())
        self.disk=self.native/"host-exit.sram.bin"
        self.disk.write_bytes(battery(6881,0))
        (self.native/"race-entered.sram.bin").write_bytes(battery())
        (self.native/"result-stable.sram.bin").write_bytes(battery(6881,0))
        (self.native/"host-save-exit.txt").write_text("0")
        (self.args.out/"switcher-score-reload.json").write_text(json.dumps({"sides":{"native":{"earned_tag":"result-stable"}}}))

    def cold(self,work,opts,script,events,shift,*,score=6881,track=3,mutate_disk=False):
        self.assertEqual(opts.sram,self.disk)
        self.assertEqual(opts.sram.read_bytes(),battery(6881,0))
        folder=work/"native";folder.mkdir()
        raw=bytearray(131072);raw[0xce]=track;raw[0x313]=1
        (folder/"race-entered.wram.bin").write_bytes(raw)
        (folder/"race-entered.sram.bin").write_bytes(battery(score,0))
        if mutate_disk:
            self.disk.write_bytes(battery(7000,0))
        return "script f=1075 dump race-entered ok\n"

    def test_actual_host_file_is_cold_seed(self):
        with patch.object(host.p,"replay_native",side_effect=self.cold):
            host.run(self.args)
        report=json.loads((self.args.out/"switcher-host-save.json").read_text())
        self.assertEqual(report["saved"]["ranks"],[[6881,0],[60000,16],[60000,16]])
        self.assertEqual(report["loaded"]["ranks"],report["saved"]["ranks"])
        self.assertEqual(report["usa_course_credit"],0)
        self.assertEqual((self.args.out/"native"/"host-exit.sram.bin").read_bytes(),self.disk.read_bytes())

    def test_guest_earned_dump_cannot_replace_unearned_host_file(self):
        self.disk.write_bytes(battery())
        with patch.object(host.p,"replay_native") as cold:
            with self.assertRaisesRegex(ValueError,"actual host save lacks earned rank"):
                host.run(self.args)
            cold.assert_not_called()

    def test_nonclean_exit_rejected(self):
        (self.native/"host-save-exit.txt").write_text("1")
        with self.assertRaisesRegex(ValueError,"did not exit cleanly"):
            host.run(self.args)

    def test_cold_different_rank_rejected(self):
        with patch.object(host.p,"replay_native",side_effect=lambda *a:self.cold(*a,score=6882)):
            with self.assertRaisesRegex(ValueError,"did not reload unchanged"):
                host.run(self.args)

    def test_cold_mutated_disk_rejected(self):
        with patch.object(host.p,"replay_native",side_effect=lambda *a:self.cold(*a,mutate_disk=True)):
            with self.assertRaisesRegex(ValueError,"did not reload unchanged"):
                host.run(self.args)

    def test_wrong_course_rejected(self):
        with patch.object(host.p,"replay_native",side_effect=lambda *a:self.cold(*a,track=1)):
            with self.assertRaisesRegex(ValueError,"cold host route failed"):
                host.run(self.args)
