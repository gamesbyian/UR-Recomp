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


def verify_launch_retirement(exe: pathlib.Path):
    """Real process-lock ordering and crash release, not guest/power-loss QA."""
    exe = exe.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="ur-launch-retirement-") as work:
        root = pathlib.Path(work)
        pending = root / "launch-测试-🎮" / "pending.urlaunch"

        def run(mode):
            subprocess.run([str(exe), mode], cwd=root, check=True, timeout=20)

        def await_ready(process, marker):
            deadline = time.monotonic() + 15
            while not (root / marker).exists():
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(f"process did not reach {marker}")
                time.sleep(0.02)
            if process.poll() is not None:
                raise RuntimeError(f"process exited at {marker}")

        def stop(process):
            if process.poll() is None:
                process.kill()
            process.wait(timeout=20)
            if process.stdin is not None and not process.stdin.closed:
                process.stdin.close()

        run("launch-seed")
        old_bytes = pending.read_bytes()
        publisher = subprocess.Popen([str(exe), "launch-publisher"],
                                     cwd=root, stdin=subprocess.PIPE)
        contender = None
        try:
            await_ready(publisher, "publisher-ready")
            contender = subprocess.Popen([str(exe), "launch-stale-retire"], cwd=root)
            await_ready(contender, "retire-ready")
            if pending.read_bytes() != old_bytes:
                raise ValueError("checkpoint changed before authorized replacement")
            publisher.stdin.write(b"P")
            publisher.stdin.flush()
            if publisher.wait(timeout=20) != 0 or contender.wait(timeout=20) != 0:
                raise ValueError("ordered publication or stale retirement failed")
        finally:
            if contender is not None:
                stop(contender)
            stop(publisher)

        new_bytes = pending.read_bytes()
        if new_bytes == old_bytes:
            raise ValueError("new attempt was not published")
        (root / "publisher-ready").unlink()
        holder = subprocess.Popen([str(exe), "launch-publisher"],
                                  cwd=root, stdin=subprocess.PIPE)
        try:
            await_ready(holder, "publisher-ready")
            if pending.read_bytes() != new_bytes:
                raise ValueError("second holder changed the replacement")
            holder.kill()
            if holder.wait(timeout=20) == 0:
                raise ValueError("lock holder did not terminate abnormally")
        finally:
            stop(holder)
        if pending.read_bytes() != new_bytes:
            raise ValueError("external lock-holder death changed checkpoint")
        run("launch-exact-retire")
        if pending.exists():
            raise ValueError("exact retirement left checkpoint present")
    print("Separate process launch replacement, stale retirement, death and exact retirement passed.")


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
            verify_launch_retirement(exe)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=pathlib.Path)
    args, remaining = parser.parse_known_args()
    if args.exe:
        verify_live_lease(args.exe)
        verify_launch_retirement(args.exe)
    else:
        unittest.main(argv=[__file__, *remaining])
