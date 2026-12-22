#!/usr/bin/env bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
out="$UR_EXPERIMENT_OUTPUT_DIR"
old="$PWD/experiments/predecessor"
# Old files are original Git blobs from e8558b5a. Change only the test
# harness destination and stop after its existing complete-state assertions.
python3 - "$old/writer.cpp" "$work/writer.cpp" <<'PY'
import pathlib,sys
s=pathlib.Path(sys.argv[1]).read_text()
start=s.index('int main() {')
end=s.index('    const auto tour = root',start)
s=s[:start]+'''int main(int argc, char** argv) {
    check(argc == 2, "isolated output root required");
    const fs::path root = argv[1];
'''+s[end:]
end=s.index('    const fs::path fixture_directory = tour / instance / "fixtures";')
s=s[:end]+'''    std::puts("predecessor completed-state writer: ok");
    return 0;
}
'''
pathlib.Path(sys.argv[2]).write_text(s)
PY
sources=(modern_racer_identity.cpp host_profile_runtime.cpp host_product_state.cpp output_resolution_policy.cpp completed_run_record.cpp completed_run_store.cpp local_multiplayer_match_binding.cpp multiplayer_match_record.cpp local_tournament_session_store.cpp local_tournament_fixture_launch_store.cpp local_tournament_result_link_store.cpp local_tournament_session_coordinator.cpp)
compile() {
  local root="$1" harness="$2" exe="$3"
  local files=()
  for source in "${sources[@]}"; do files+=("$root/native/product/$source"); done
  g++ -std=c++17 -Wall -Wextra -Werror -pedantic -I "$root/native/product" -I "$root/native/title" "${files[@]}" "$harness" -o "$exe"
}
printf '%s\n' 'predecessor=e8558b5ae450f871c904834e5ae7fe9ef51842b7' "reader=$UR_EXPERIMENT_SOURCE_SHA" > "$out/provenance.txt"
compile "$old" "$work/writer.cpp" "$work/writer" 2>&1 | tee "$out/writer-build.log"
"$work/writer" "$work/data" 2>&1 | tee "$out/writer.log"
cp -a "$work/data" "$out/predecessor-data"
compile "$PWD" "$PWD/experiments/reader.cpp" "$work/reader" 2>&1 | tee "$out/reader-build.log"
python3 - "$work" "$out" <<'PY'
import hashlib,json,pathlib,subprocess,sys
work,out=map(pathlib.Path,sys.argv[1:])
data=work/"data"
archive=data/"local-tournaments"/"0123456789abcdef0123456789abcdef"/"session.urtournament"
def snapshot():
    return {str(p.relative_to(data)):hashlib.sha256(p.read_bytes()).hexdigest() for p in data.rglob("*") if p.is_file()}
before=snapshot()
assert not archive.exists()
runs=sorted((data/"multiplayer-runs").glob("*.urrun"))
receipts=list((data/"local-tournaments").rglob("*.urfixture"))
assert len(runs)==len(receipts)==3
side=pathlib.Path(str(runs[0])+".urmatch")
assert side.is_file()
held=work/"held-sidecar"
report={"predecessor_sha":"e8558b5ae450f871c904834e5ae7fe9ef51842b7","before":before,"phases":[]}
def phase(name, mode):
    p=subprocess.run([str(work/"reader"),str(data),mode],capture_output=True,text=True)
    (out/(name+".log")).write_text(p.stdout+p.stderr)
    report["phases"].append({"name":name,"exit":p.returncode,"snapshot":snapshot()})
    (out/"result.json").write_text(json.dumps(report,indent=2)+"\n")
    assert p.returncode==0, name
side.rename(held)
try:
    phase("missing-sidecar","reject")
    assert not archive.exists()
    after=snapshot()
    assert all(after.get(k)==v for k,v in before.items() if k!=str(side.relative_to(data)))
finally:
    held.rename(side)
phase("restored-sidecar","restore")
assert archive.is_file()
assert all(snapshot().get(k)==v for k,v in before.items())
phase("cold-repeat","restore")
assert report["phases"][-1]["snapshot"]==report["phases"][-2]["snapshot"]
report["passed"]=True
(out/"result.json").write_text(json.dumps(report,indent=2)+"\n")
PY
