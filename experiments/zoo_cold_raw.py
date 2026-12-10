#!/usr/bin/env python3
"""Independent raw Zoo cold-record review; never grants event or release credit."""
import hashlib
import json
from pathlib import Path
import sys


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def battery(raw, expected, holder):
    require(len(raw) == 8192, "battery size")
    def word(i):
        return int.from_bytes(raw[i:i+2], "little")
    ranks = [(word(0x422+2*(r*50+1)), raw[0x550+r*50+1]) for r in range(3)]
    require(ranks == [(expected, holder), (60000,16), (60000,16)], "Zoo rank mismatch")
    checksum = sum(word(0x422+2*i) for i in range(150)) & 65535
    require(checksum == word(0x54e), "record checksum mismatch")
    return {"sha256":sha(raw), "ranks":ranks, "checksum":checksum}


def bind(raw, row, expected, holder):
    result = battery(raw, expected, holder)
    require(result["sha256"] == row["sram_sha256"], "raw/report battery SHA mismatch")
    require(result["checksum"] == row["record_table_checksum_stored"] ==
            row["record_table_checksum_calculated"], "raw/report checksum mismatch")
    require(row["crawler_record_three_ranks"] ==
            [{"rank":i,"value_word":v,"holder_index":h}
             for i,(v,h) in enumerate(result["ranks"])], "raw/report ranks mismatch")
    return result


def wram(path, digest):
    raw = path.read_bytes()
    require(len(raw) == 131072 and sha(raw) == digest, "raw/report WRAM mismatch")
    require(raw[0x313] == 1, "cold entry is not in-race")
    return sha(raw)


def compare(root):
    report = json.loads((root/"report.json").read_text())
    cold = report["zoo_cold_record"]
    host = report["zoo_host_save"]
    movie_seed = (root/"movie-seed.srm").read_bytes()
    require(len(movie_seed) == 8192 and sha(movie_seed) == report["source_sram_sha256"]
            == host["source_seed_sha256"], "movie seed binding")
    require(cold["guest_reload_passed"] is True and host["host_disk_persistence_proven"] is True,
            "producer cold witness failed")
    results = {}
    for side, folder in (("original","ref"),("native","native")):
        results[side] = {}
        for label, tag, expected, holder in (
                ("unearned","race-entered",60000,16),("earned","original-follow-32",2510,0)):
            row = cold["cases"][side][label]
            require(row["passed"] is True and row["source_seed_unchanged"] is True
                    and row["seed_tag"] == tag, "cold producer route or seed failure")
            seed = (root/folder/(tag+".sram.bin")).read_bytes()
            loaded = (root/folder/("cold-"+label+".sram.bin")).read_bytes()
            log = (root/("cold-"+side+"-"+label+".log")).read_text()
            require(all(line in log.splitlines() for line in row["stock_route_log"])
                    and any("dump race-entered" in line for line in row["stock_route_log"])
                    and any("quit" in line for line in row["stock_route_log"]), "cold route mismatch")
            results[side][label] = {
                "seed":bind(seed,row["seed"],expected,holder),
                "loaded":bind(loaded,row["loaded"],expected,holder),
                "loaded_wram_sha256":wram(root/folder/("cold-"+label+".wram.bin"),
                                          row["loaded_wram_sha256"])}
    native = root/"native"
    require((native/"host-save-exit.txt").read_text().strip() == "0"
            and host["process_exit"] == 0 and host["source_disk_unchanged"] is True,
            "host did not exit cleanly or disk source changed")
    disk = (native/"host-exit.sram.bin").read_bytes()
    loaded = (native/"host-reloaded.sram.bin").read_bytes()
    require(disk != movie_seed, "unchanged movie seed cannot prove earned persistence")
    results["native_host_disk"] = {
        "baseline":bind((native/"race-entered.sram.bin").read_bytes(),host["baseline"],60000,16),
        "earned":bind((native/"original-follow-32.sram.bin").read_bytes(),host["earned"],2510,0),
        "disk":bind(disk,host["saved"],2510,0),
        "loaded":bind(loaded,host["loaded"],2510,0),
        "loaded_wram_sha256":wram(native/"host-reloaded.wram.bin",host["loaded_wram_sha256"])}
    results["cold_full_sram_equal"] = {
        label:(root/"ref"/("cold-"+label+".sram.bin")).read_bytes() ==
              (native/("cold-"+label+".sram.bin")).read_bytes()
        for label in ("unearned","earned")}
    results["scope"] = "Linux source-bound guest cold and native disk; Windows shipping durability not proven"
    results["usa_course_credit"] = 0
    results["release_gate_credit"] = 0
    return results


def selftest():
    def fixture(v,h):
        a = bytearray(8192)
        for i in range(150):
            a[0x422+2*i:0x424+2*i] = (60000).to_bytes(2,"little")
            a[0x550+i] = 16
        a[0x424:0x426] = v.to_bytes(2,"little")
        a[0x551] = h
        a[0x54e:0x550] = ((149*60000+v)&65535).to_bytes(2,"little")
        return bytes(a)
    earned = fixture(2510,0)
    assert battery(earned,2510,0)["ranks"][0] == (2510,0)
    assert battery(fixture(60000,16),60000,16)["ranks"][0] == (60000,16)
    wrong = bytearray(earned)
    wrong[0x54e] ^= 1
    for bad in (earned[:-1], earned+b"\0", bytes(wrong), fixture(60000,16), fixture(2511,0),fixture(2510,1)):
        try:
            battery(bad,2510,0)
        except ValueError:
            pass
        else:
            raise AssertionError("accepted invalid battery")
    try:
        bind(earned,{"sram_sha256":"0"*64},2510,0)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted wrong raw digest")
    print("Cold raw battery: 2 positive and 7 negative controls passed")


if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        selftest()
    elif len(sys.argv) == 3 and sys.argv[1] == "compare":
        print(json.dumps(compare(Path(sys.argv[2])),indent=2))
    else:
        raise ValueError("expected selftest or compare ROOT")
