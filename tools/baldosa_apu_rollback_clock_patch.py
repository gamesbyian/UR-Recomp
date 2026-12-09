"""Restore the existing APU frame clock in process-local rollback snapshots.

The pinned Baldosa runner shares v6 residue with persistent RTLS. Keep that
structure and its serialized size/version unchanged. The new envelope is
private to RtlRollbackSaveToMemory / RtlRollbackLoadFromMemory.
Causal control and native replay: Actions run 48297514840.
"""
import argparse
import hashlib
from pathlib import Path

PIN = "f47a42b5df4293a9936b7b68726bfe0861a9dd7d"

def git_blob_sha(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()

def transform(source):
    s = source

    def once(a, b):
        nonlocal s
        if s.count(a) != 1:
            raise ValueError("pinned rollback source drift: " + a)
        s = s.replace(a, b, 1)

    # Keep the v6 persisted execution-state structure and RTLS layout unchanged.
    # Only the process-local rollback envelope needs an additional exact clock.
    once("size_t RtlRollbackSnapshotBound(void) {", """typedef struct RtlRollbackClockTail {
  uint64_t magic;
  RtlApuFrameClock clock;
} RtlRollbackClockTail;
#define RTL_RB_CLOCK_MAGIC 0x5552415055434c4bull
size_t RtlRollbackSnapshotBound(void) {""")
    once("exec + sizeof(RtlRollbackResidue);","exec + sizeof(RtlRollbackResidue) + sizeof(RtlRollbackClockTail);")
    once("  RtlRollbackResidue residue;\n\n  if (!data || !g_snes)","  RtlRollbackResidue residue;\n  RtlRollbackClockTail tail = {0};\n\n  if (!data || !g_snes)")
    once("capacity < used + sizeof(exec_len) + sizeof(residue)","capacity < used + sizeof(exec_len) + sizeof(residue) + sizeof(tail)")
    once("capacity - used - sizeof(exec_len) - sizeof(residue)","capacity - used - sizeof(exec_len) - sizeof(residue) - sizeof(tail)")
    once("  rtl_rb_residue_capture(&residue);\n  RtlApuUnlock();","  rtl_rb_residue_capture(&residue);\n  tail.magic = RTL_RB_CLOCK_MAGIC;\n  tail.clock = g_apu_frame_clock;\n  RtlApuUnlock();\n  memcpy((uint8 *)data + used, &tail, sizeof(tail));\n  used += sizeof(tail);")
    once("  RtlRollbackResidue residue;\n  DspOutputRing ring;","  RtlRollbackResidue residue;\n  RtlRollbackClockTail tail;\n  DspOutputRing ring;")
    once("size <= sizeof(residue) + sizeof(exec_len)","size <= sizeof(residue) + sizeof(exec_len) + sizeof(tail)")
    once("  guest -= sizeof(exec_len);\n  memcpy(&exec_len", "  guest -= sizeof(tail);\n  memcpy(&tail, (const uint8 *)data + guest, sizeof(tail));\n  if (tail.magic != RTL_RB_CLOCK_MAGIC) return false;\n  guest -= sizeof(exec_len);\n  memcpy(&exec_len")
    # Restore only after the guest and execution state have successfully loaded.
    once("  if (ok)\n    rtl_rb_residue_apply(&residue);","  if (ok) {\n    rtl_rb_residue_apply(&residue);\n    g_apu_frame_clock = tail.clock;\n  }")

    once("/* Layout: [guest blob][game execution state][its length, u32][residue].",
         "/* Layout: [guest blob][game execution state][its length, u32][APU clock tail][residue].")
    return s

def apply(path):
    # Git for Windows can check out CRLF; pin the canonical Git blob.
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if git_blob_sha(data) != PIN:
        raise ValueError("unexpected common_rtl.c blob; requalify the rollback patch")
    fixed = transform(data.decode("utf-8"))
    path.write_bytes(fixed.encode("utf-8"))

def main():
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    a = p.parse_args()
    apply(a.source)
    print("Restored process-local APU rollback frame clock; persistent RTLS unchanged.")

if __name__ == "__main__":
    main()
