import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


class LocalTournamentPanelCppTests(unittest.TestCase):
    def test_setup_overview_and_fixture_selection_model(self):
        compilers = [c for c in ("g++", "clang++") if shutil.which(c)]
        self.assertTrue(compilers)
        for compiler in compilers:
            with self.subTest(compiler=compiler), \
                    tempfile.TemporaryDirectory() as work:
                exe = pathlib.Path(work) / "tournament-panel"
                subprocess.run(
                    [
                        compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror",
                        "-pedantic",
                        "-I", str(ROOT / "native/product"),
                        "-I", str(ROOT / "native/title"),
                        str(ROOT / "tests/native/local_tournament_panel_test.cpp"),
                        "-o", str(exe),
                    ],
                    check=True, cwd=ROOT,
                )
                subprocess.run([str(exe)], check=True, cwd=ROOT)


    def test_native_history_notice_survives_browsing_until_page_exit(self):
        # Exercise the shipping host's actual navigation block with the
        # production panel model, without needing SDL or a guest ROM.
        host = (ROOT / "tools/baldosa_native_modern_root.cpp").read_text(
            encoding="utf-8")
        begin = host.index("void tournament_navigate(")
        end = host.index("void join_confirm(", begin)
        body = host[begin:end]
        previous = body.index("    const auto previous = g_tournament_panel.page;")
        receipt_end = "        return;\n    }\n"
        begin = body.rindex(receipt_end, 0, previous) + len(receipt_end)
        end = body.index("    if (request.kind == Request::Close)", begin)
        block = body[begin:end]
        source = r'''
#include "local_tournament_panel.hpp"
#include <cassert>
using namespace ur::product;
using Nav = LocalTournamentPanelNav;
using Page = LocalTournamentPanelPage;
LocalTournamentPanelState g_tournament_panel;
std::vector<std::string> g_tournament_history;
std::size_t g_tournament_history_cursor = 0;
std::string g_tournament_notice;
struct Session { LocalTournamentState results; };
std::optional<Session> g_tournament_session;
bool scan_incomplete = true;
void tournament_refresh_history() {
    g_tournament_history_cursor = 0;
    if (scan_incomplete) g_tournament_notice = "HISTORY INCOMPLETE";
}
void navigate(Nav nav) {
''' + block + r'''
    (void)request;
}
int main() {
    g_tournament_panel.page = Page::Standings;
    g_tournament_notice = "OLD NOTICE";
    g_tournament_history = {"EVENT ONE", "EVENT TWO"};
    navigate(Nav::Left);
    assert(g_tournament_panel.page == Page::History);
    assert(g_tournament_notice == "HISTORY INCOMPLETE");
    navigate(Nav::Down);
    assert(g_tournament_history_cursor == 1);
    assert(g_tournament_notice == "HISTORY INCOMPLETE");
    navigate(Nav::Up);
    assert(g_tournament_history_cursor == 0);
    assert(g_tournament_notice == "HISTORY INCOMPLETE");
    navigate(Nav::Confirm);
    assert(g_tournament_notice == "HISTORY INCOMPLETE");
    g_tournament_history.clear();
    navigate(Nav::Down);
    navigate(Nav::Up);
    navigate(Nav::Confirm);
    assert(g_tournament_panel.page == Page::History);
    assert(g_tournament_notice == "HISTORY INCOMPLETE");
    navigate(Nav::Back);
    assert(g_tournament_panel.page == Page::Standings);
    assert(g_tournament_notice.empty());
    scan_incomplete = false;
    navigate(Nav::Left);
    assert(g_tournament_panel.page == Page::History);
    assert(g_tournament_notice.empty());
    navigate(Nav::Right);
    assert(g_tournament_panel.page == Page::Standings);
    g_tournament_notice = "OLD NOTICE";
    navigate(Nav::Down);
    assert(g_tournament_notice.empty());
}
'''
        compilers = [c for c in ("g++", "clang++") if shutil.which(c)]
        self.assertTrue(compilers)
        for compiler in compilers:
            with self.subTest(compiler=compiler), \
                    tempfile.TemporaryDirectory() as work:
                path = pathlib.Path(work) / "history.cpp"
                path.write_text(source, encoding="utf-8")
                exe = pathlib.Path(work) / "history"
                subprocess.run(
                    [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror",
                     "-pedantic", "-I", str(ROOT / "native/product"),
                     "-I", str(ROOT / "native/title"), str(path), "-o", str(exe)],
                    cwd=ROOT, check=True)
                subprocess.run([str(exe)], cwd=ROOT, check=True)


if __name__ == "__main__":
    unittest.main()
