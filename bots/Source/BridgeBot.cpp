#include "BridgeBot.h"

#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>

#include <cstdlib>
#include <fstream>
#include <sstream>
#include <string>

#pragma comment(lib, "ws2_32.lib")

using namespace BWAPI;

namespace {

SOCKET g_socket = INVALID_SOCKET;
std::string g_inbox;
DWORD g_last_build_ms = 0;
int g_builder_id = -1;
DWORD g_builder_set_ms = 0;

int bridge_port() {
  char buf[32] = {0};
  DWORD n = GetEnvironmentVariableA("ARENA_BRIDGE_PORT", buf, sizeof(buf) - 1);
  if (n > 0) return std::atoi(buf);
  return 7777;
}

void log_line(const std::string& text) {
  std::ofstream out("bwapi-data/results/bridge.log", std::ios::app);
  if (out) out << text << "\n";
}

const char* type_name(UnitType type) { return type.c_str(); }

// Поиск места спиралью: getBuildLocation иногда отдаёт недостижимые тайлы
TilePosition find_spot(UnitType type, TilePosition center, Unit worker) {
  for (int r = 0; r <= 24; ++r) {
    for (int dx = -r; dx <= r; ++dx) {
      for (int dy = -r; dy <= r; ++dy) {
        if (std::max(std::abs(dx), std::abs(dy)) != r) continue;
        int tx = center.x + dx;
        int ty = center.y + dy;
        if (tx < 0 || ty < 0) continue;
        TilePosition tile = TilePosition(tx, ty);
        if (!Broodwar->isBuildable(tile)) continue;
        if (!Broodwar->canBuildHere(tile, type, worker, true)) continue;
        return tile;
      }
    }
  }
  return TilePositions::None;
}

// BWAPI 4.4 не даёт тип по имени — держим короткий справочник для моста
UnitType type_by_name(const std::string& name) {
  if (name == "SCV") return UnitTypes::Terran_SCV;
  if (name == "Marine") return UnitTypes::Terran_Marine;
  if (name == "SupplyDepot") return UnitTypes::Terran_Supply_Depot;
  if (name == "Barracks") return UnitTypes::Terran_Barracks;
  if (name == "Refinery") return UnitTypes::Terran_Refinery;
  if (name == "Factory") return UnitTypes::Terran_Factory;
  if (name == "CommandCenter") return UnitTypes::Terran_Command_Center;
  return UnitTypes::None;
}

}  // namespace

void BridgeBot::onStart() {
  connect_to_bridge();
  log_line("started");
}

void BridgeBot::connect_to_bridge() {
  WSADATA wsa;
  if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) {
    log_line("wsa failed");
    return;
  }
  SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  if (s == INVALID_SOCKET) {
    log_line("socket failed");
    return;
  }
  sockaddr_in addr = {};
  addr.sin_family = AF_INET;
  addr.sin_port = htons((u_short)bridge_port());
  addr.sin_addr.s_addr = inet_addr("127.0.0.1");
  if (connect(s, (sockaddr*)&addr, sizeof(addr)) != 0) {
    log_line("connect failed");
    closesocket(s);
    return;
  }
  u_long nonblocking = 1;
  ioctlsocket(s, FIONBIO, &nonblocking);
  g_socket = s;
  std::string hello = "hello arena-bridge\n";
  send(g_socket, hello.c_str(), (int)hello.size(), 0);
  log_line("connected");
}

void BridgeBot::onFrame() {
  if (Broodwar->getFrameCount() % 120 == 0) {
    std::ofstream dump("bwapi-data/results/bridge_status.txt", std::ios::trunc);
    dump << "frame=" << Broodwar->getFrameCount() << "\n";
    for (Unit unit : Broodwar->self()->getUnits()) {
      if (!unit->exists()) continue;
      dump << unit->getType().c_str() << " " << (unit->isCompleted() ? "done" : "building") << "\n";
    }
  }

  // Базовая механика: свободные рабочие идут добывать минералы.
  if (Broodwar->getFrameCount() % 10 == 0 && GetTickCount() - g_last_build_ms > 400) {
    for (Unit unit : Broodwar->self()->getUnits()) {
      if (!unit->exists()) continue;
      if (!unit->getType().isWorker()) continue;
      if (!unit->isIdle()) continue;
      if (unit->getID() == g_builder_id && GetTickCount() - g_builder_set_ms < 20000) continue;
      Unit mineral = Broodwar->getClosestUnit(unit->getPosition(), Filter::IsMineralField);
      if (mineral != nullptr) unit->gather(mineral);
    }
  }

  if (g_socket == INVALID_SOCKET) return;
  if (Broodwar->getFrameCount() % 30 == 0) send_state();
  read_commands();
}

void BridgeBot::send_state() {
  // Стартовая позиция врага: если он ещё не разведан — самая далёкая точка карты
  TilePosition enemy_start = Broodwar->enemy()->getStartLocation();
  if (!enemy_start.isValid()) {
    int best_dist = -1;
    TilePosition own = Broodwar->self()->getStartLocation();
    for (TilePosition candidate : Broodwar->getStartLocations()) {
      int dist = candidate.getDistance(own);
      if (dist > best_dist) { best_dist = dist; enemy_start = candidate; }
    }
  }
  Player self = Broodwar->self();
  std::ostringstream out;
  out << "S {\"frame\":" << Broodwar->getFrameCount()
      << ",\"map\":[" << Broodwar->mapWidth() << "," << Broodwar->mapHeight() << "]"
      << ",\"enemy_start\":[" << enemy_start.x * 32
      << "," << enemy_start.y * 32 << "]"
      << ",\"minerals\":" << self->minerals()
      << ",\"gas\":" << self->gas()
      << ",\"supply\":[" << self->supplyUsed() << "," << self->supplyTotal() << "]"
      << ",\"units\":[";

  bool first = true;
  for (Unit unit : self->getUnits()) {
    if (!unit->exists()) continue;
    if (!first) out << ",";
    first = false;
    Position p = unit->getPosition();
    out << "[" << unit->getID() << ",\"" << type_name(unit->getType()) << "\","
        << p.x << "," << p.y << "]";
  }
  out << "],\"enemies\":[";

  first = true;
  for (Unit enemy : Broodwar->enemy()->getUnits()) {
    if (!enemy->exists()) continue;
    if (!first) out << ",";
    first = false;
    Position p = enemy->getPosition();
    out << "[" << enemy->getID() << ",\"" << type_name(enemy->getType()) << "\","
        << p.x << "," << p.y << "]";
  }
  out << "]}\n";

  std::string line = out.str();
  send(g_socket, line.c_str(), (int)line.size(), 0);
}

void BridgeBot::read_commands() {
  char buffer[4096];
  for (;;) {
    int received = recv(g_socket, buffer, sizeof(buffer) - 1, 0);
    if (received <= 0) break;
    buffer[received] = 0;
    g_inbox.append(buffer, received);
    if (g_inbox.size() > 65536) g_inbox.erase(0, 32768);
  }

  size_t newline;
  while ((newline = g_inbox.find('\n')) != std::string::npos) {
    std::string line = g_inbox.substr(0, newline);
    g_inbox.erase(0, newline + 1);
    if (!line.empty() && line.back() == '\r') line.pop_back();
    if (!line.empty()) { log_line("recv: " + line); apply_command(line); }
  }
}

void BridgeBot::apply_command(const std::string& line) {
  std::istringstream in(line);
  std::string verb;
  in >> verb;

  if (verb == "train") {
    std::string name;
    in >> name;
    UnitType type = type_by_name(name);
    for (Unit unit : Broodwar->self()->getUnits()) {
      if (!unit->exists()) continue;
      if (!unit->getType().isBuilding()) continue;
      if (unit->train(type)) break;
    }
    return;
  }

  if (verb == "build") {
    std::string name;
    in >> name;
    UnitType type = type_by_name(name);

    if (GetTickCount() - g_last_build_ms < 12000) {
      return;
    }
    if (Broodwar->self()->minerals() < type.mineralPrice()) {
      return;
    }
    for (Unit unit : Broodwar->self()->getUnits()) {
      if (unit->exists() && unit->getType() == type && unit->isBeingConstructed()) {
        return;
      }
    }

    Unit builder = nullptr;
    for (Unit unit : Broodwar->self()->getUnits()) {
      if (!unit->exists()) continue;
      if (!unit->getType().isWorker()) continue;
      if (unit->isConstructing()) continue;
      builder = unit;
      if (unit->isIdle()) break;
    }
    if (builder == nullptr) {
      log_line("build: нет свободного рабочего");
      return;
    }

    TilePosition start_tile = Broodwar->self()->getStartLocation();
    TilePosition spot = find_spot(type, start_tile, builder);
    if (spot == TilePositions::None) {
      log_line("build: нет места под " + name);
      return;
    }
    bool started = builder->build(type, spot);
    log_line("build: " + name + " рабочий=" + std::to_string(builder->getID()) +
             " место=" + std::to_string(spot.x) + "," + std::to_string(spot.y) +
             (started ? " старт" : " ОТКАЗ"));
    if (started) { g_last_build_ms = GetTickCount(); g_builder_id = builder->getID(); g_builder_set_ms = GetTickCount(); }
    return;
  }
  if (verb == "attack" || verb == "move") {
    int x = 0, y = 0;
    in >> x >> y;
    for (Unit unit : Broodwar->self()->getUnits()) {
      if (!unit->exists()) continue;
      if (unit->getType().isWorker()) continue;
      if (unit->getType().isBuilding()) continue;
      if (verb == "attack") {
        unit->attack(Position(x, y));
      } else {
        unit->move(Position(x, y));
      }
    }
    return;
  }

  if (verb == "quit") {
    log_line("client said quit");
  }
}

void BridgeBot::onEnd(bool isWinner) {
  log_line(isWinner ? "end win" : "end lose");

  // Результат для арены: такой же файл, как у остальных ботов
  std::string path = "bwapi-data/results/result_bridge_" +
                     std::to_string(Broodwar->getFrameCount()) + ".txt";
  std::ofstream res(path.c_str(), std::ios::trunc);
  if (res) {
    res << "winner=" << (isWinner ? 1 : 0) << "\n"
        << "frame=" << Broodwar->getFrameCount() << "\n"
        << "player=" << Broodwar->self()->getName() << "\n"
        << "map=" << Broodwar->mapFileName() << "\n";
  }
  if (g_socket != INVALID_SOCKET) {
    std::string bye = isWinner ? "bye win\n" : "bye lose\n";
    send(g_socket, bye.c_str(), (int)bye.size(), 0);
    closesocket(g_socket);
    g_socket = INVALID_SOCKET;
  }
  WSACleanup();
}
























