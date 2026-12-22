#include "local_tournament_session_coordinator.hpp"
#include <cstdio>
#include <filesystem>
#include <string>
using namespace ur::product;
namespace fs = std::filesystem;
int main(int argc, char** argv) {
    if (argc != 3) return 2;
    const fs::path root = argv[1];
    LocalTournamentCoordinatorPaths paths{(root / "local-tournaments").string(), (root / "multiplayer-runs").string()};
    const std::vector<HostProfileCatalogEntry> catalog{
        {"alpha", {"MIKE", 0}}, {"beta", {"ANDREW", 1}}, {"gamma", {"ANNA", 2}}};
    auto result = restore_local_tournament_coordinator(paths, catalog);
    std::printf("status=%d detail=%s usable=%d\n", int(result.status), result.detail.c_str(), int(result.usable()));
    if (std::string(argv[2]) == "reject")
        return result.status == LocalTournamentCoordinatorStatus::EvidenceRejected && !result.usable() ? 0 : 1;
    if (!result.usable() || !local_tournament_coordinator_complete(*result.session)) return 1;
    const auto& state = result.session->results;
    if (state.results.size() != 3 || state.entrants != std::vector<std::string>{"alpha","beta","gamma"}) return 1;
    for (const auto& r : state.results) if (!r) return 1;
    std::size_t points=0;
    for (const auto& row : local_tournament_standings(state)) points += row.points;
    const auto history = load_completed_local_tournament_history(paths);
    std::printf("results=%zu points=%zu history=%zu unavailable=%zu\n",state.results.size(),points,history.completed.size(),history.unavailable_instances);
    return points == 9 && history.scanned && !history.truncated && history.completed.size() == 1 &&
        history.unavailable_instances == 0 &&
        history.completed[0].definition.instance_id == result.session->definition.instance_id &&
        local_tournament_coordinator_complete(history.completed[0]) ? 0 : 1;
}
