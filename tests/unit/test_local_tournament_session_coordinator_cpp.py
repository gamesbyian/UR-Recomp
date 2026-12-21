import argparse
import pathlib
import subprocess
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def verify_live_lease(exe: pathlib.Path):
    """Actual separate processes and abrupt owner death; no guest/gate credit."""
    exe = exe.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="ur-live-fixture-") as work:
        root = pathlib.Path(work)
        user = root / "lease-测试-🎮"
        tour = user / "local-tournaments" / ("a" * 32)
        records = user / "multiplayer-runs"
        pending = tour / "pending.urlaunch"

        def run(mode):
            subprocess.run([str(exe), mode], cwd=root, check=True, timeout=20)

        run("lease-seed")
        owner = subprocess.Popen([str(exe), "lease-owner"], cwd=root,
                                 stdin=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 15
            while not (root / "owner-ready").exists():
                if owner.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("live fixture owner did not arm")
                time.sleep(0.02)
            before = pending.read_bytes()
            run("lease-busy")
            if owner.poll() is not None or pending.read_bytes() != before:
                raise ValueError("contender displaced the live owner")
            if list(tour.rglob("*.urfixture")) or list(records.iterdir()):
                raise ValueError("contending arm fabricated evidence")
        finally:
            if owner.poll() is None:
                owner.kill()
            owner.wait(timeout=20)
            owner.stdin.close()
        if owner.returncode == 0 or pending.read_bytes() != before:
            raise ValueError("external owner death did not preserve abandoned checkpoint")
        run("lease-retry")
        receipts = list(tour.rglob("*.urfixture"))
        runs = list(records.glob("*.urrun"))
        if (pending.exists() or len(receipts) != 1 or len(runs) != 1 or
                len(list(records.iterdir())) != 2 or
                not (records / (runs[0].name + ".urmatch")).is_file()):
            raise ValueError("explicit retry did not publish exactly one canonical pair/receipt")
        paths = [receipts[0], runs[0], records / (runs[0].name + ".urmatch")]
        before_cold = [path.read_bytes() for path in paths]
        run("lease-restore")
        if [path.read_bytes() for path in paths] != before_cold:
            raise ValueError("cold restoration rewrote committed evidence")
    print("Separate process live fixture lease, abrupt exit, explicit retry and cold restore passed.")


class LocalTournamentSessionCoordinatorCppTests(unittest.TestCase):
    def test_durable_fixture_lifecycle_over_real_saved_two_player_pairs(self):
        with tempfile.TemporaryDirectory() as work:
            exe = pathlib.Path(work) / "tournament-coordinator"
            sources = [
                "modern_racer_identity.cpp",
                "host_profile_runtime.cpp",
                "host_product_state.cpp",
                "output_resolution_policy.cpp",
                "completed_run_record.cpp",
                "completed_run_store.cpp",
                "local_multiplayer_match_binding.cpp",
                "multiplayer_match_record.cpp",
                "local_tournament_session_store.cpp",
                "local_tournament_fixture_launch_store.cpp",
                "local_tournament_result_link_store.cpp",
                "local_tournament_session_coordinator.cpp",
            ]
            subprocess.run(
                [
                    "g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                    "-pedantic",
                    "-I", str(ROOT / "native/product"),
                    "-I", str(ROOT / "native/title"),
                    *[str(ROOT / "native/product" / source) for source in sources],
                    str(ROOT / "tests/native/local_tournament_session_coordinator_test.cpp"),
                    "-o", str(exe),
                ],
                check=True, cwd=ROOT,
            )
            subprocess.run([str(exe)], check=True, cwd=ROOT)
            verify_live_lease(exe)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=pathlib.Path)
    args, remaining = parser.parse_known_args()
    if args.exe:
        verify_live_lease(args.exe)
    else:
        unittest.main(argv=[__file__, *remaining])
