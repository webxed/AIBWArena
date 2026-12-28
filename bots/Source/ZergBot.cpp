#include "ZergBot.h"

#include <algorithm>
#include <climits>
#include <fstream>
#include <string>

using namespace BWAPI;
#include <windows.h>
#include <cstring>
// windows.h определяет near/far как макросы — снимаем, иначе ломает наш код
#undef near
#undef far

// Подпись бота: заголовок своего окна + надпись в углу игрового экрана
namespace {
struct OwnWindow { DWORD pid; HWND hwnd; };
BOOL CALLBACK own_window_proc(HWND h, LPARAM lp) {
  OwnWindow* ctx = (OwnWindow*)lp;
  DWORD pid = 0;
  GetWindowThreadProcessId(h, &pid);
  if (pid != ctx->pid) return TRUE;
  char cls[64];
  GetClassNameA(h, cls, sizeof(cls));
  if (std::strcmp(cls, "SWarClass") == 0) { ctx->hwnd = h; return FALSE; }
  return TRUE;
}
void label_window(const char* title) {
  OwnWindow ctx = { GetCurrentProcessId(), nullptr };
  EnumWindows(own_window_proc, (LPARAM)&ctx);
  if (ctx.hwnd != nullptr) SetWindowTextA(ctx.hwnd, title);
}
}  // namespace label


namespace {

// Арбитр, которому бот отдаёт свой обзор (setVision)
Player g_referee = nullptr;
bool g_vision_done = false;
Position g_cam_target = Positions::Unknown;
int g_cam_score = 0;

#ifdef ARENA_ZERG_EASY
const char* kParamsFile = "bwapi-data/results/bot_params_zerg_easy.txt";
#else
const char* kParamsFile = "bwapi-data/results/bot_params_zerg.txt";
#endif



#ifdef ARENA_ZERG_EASY
// Щадящий режим для новичка: один хатчери и маленький рой
int kDroneCap = 12;
int kLingSquad = 6;
int kHatcheryMax = 1;
int kLingCap = 14;
#else
int kDroneCap = 16;
int kLingSquad = 8;
int kHatcheryMax = 2;
int kLingCap = 40;
#endif

// Настройки читаются из файла параметров (их подбирает тренер)
int kAttackFrame = 8000;   // до этого кадра — фаза развития, без атаки
void load_zerg_params() {
  std::ifstream in(kParamsFile);
  if (!in) return;
  std::string line;
  while (std::getline(in, line)) {
    size_t eq = line.find('=');
    if (eq == std::string::npos) continue;
    std::string key = line.substr(0, eq);
    int value = atoi(line.substr(eq + 1).c_str());
    if (value <= 0) continue;
    if (key == "drone_cap") kDroneCap = value;
    else if (key == "ling_squad") kLingSquad = value;
    else if (key == "hatchery_max") kHatcheryMax = value;
    else if (key == "ling_cap") kLingCap = value;
    else if (key == "attack_frame") kAttackFrame = value;
  }
}
const int kDefendRadius = 600;
const int kAttackCooldown = 12;

bool is_observer(Player player) {
  std::string name = player->getName();
  return name.find("Ref") != std::string::npos;
}

TilePosition find_spot(UnitType type, TilePosition center, Unit worker) {
  for (int radius = 0; radius <= 24; ++radius) {
    for (int dx = -radius; dx <= radius; ++dx) {
      for (int dy = -radius; dy <= radius; ++dy) {
        if (std::max(std::abs(dx), std::abs(dy)) != radius) continue;
        int tx = center.x + dx;
        int ty = center.y + dy;
        if (tx < 0 || ty < 0) continue;
        TilePosition tile = TilePosition(tx, ty);
        if (!Broodwar->canBuildHere(tile, type, worker, true)) continue;
        return tile;
      }
    }
  }
  return TilePositions::None;
}

TilePosition enemy_start_fallback() {
  TilePosition own = Broodwar->self()->getStartLocation();
  TilePosition best_start = TilePositions::None;
  int best_dist = INT_MAX;
  for (Player enemy_player : Broodwar->enemies()) {
    if (enemy_player == g_referee) continue;
    if (is_observer(enemy_player)) continue;
    TilePosition start = enemy_player->getStartLocation();
    if (!start.isValid()) continue;
    int dist = start.getDistance(own);
    if (dist < best_dist) { best_dist = dist; best_start = start; }
  }
  if (best_start.isValid()) return best_start;
  int far = -1;
  for (TilePosition candidate : Broodwar->getStartLocations()) {
    int dist = candidate.getDistance(own);
    if (dist > far) { far = dist; best_start = candidate; }
  }
  return best_start;
}

}  // namespace

void ZergBot::onStart() {
  {
    std::ifstream in("bwapi-data/results/referee.txt");
    std::string refname;
    if (in >> refname) {
      for (Player p : Broodwar->getPlayers()) {
        if (p->getName() == refname) { g_referee = p; break; }
      }
    }
  }
  load_zerg_params();
  Broodwar->sendText("ZergBot: старт");
  std::ofstream out("bwapi-data/results/start_zerg.txt", std::ios::trunc);
  if (out) {
    out << "map=" << Broodwar->mapFileName() << "\n"
        << "player=" << Broodwar->self()->getName() << "\n";
  }
}

void ZergBot::onFrame() {
  // Наблюдение: один раз на старте включаем общий обзор со всеми игроками.
  // Повторно не зовём: в этой сборке BWAPI setVision ведёт себя как переключатель.
  if (!g_vision_done && Broodwar->getFrameCount() >= 30) {
    for (Player vis : Broodwar->getPlayers()) {
      if (vis == Broodwar->self() || vis->isNeutral()) continue;
      Broodwar->setVision(vis, true);
    }
    if (g_referee != nullptr) Broodwar->setAlliance(g_referee, true, false);  // арбитра (если есть) не бьём
    g_vision_done = true;
  }
  if (Broodwar->isReplay()) return;

  // Диагностика обзора: что реально видит этот бот у стартовых баз других
  if (Broodwar->getFrameCount() % 120 == 0) {
    std::ofstream diag("bwapi-data/results/vision_zerg.txt", std::ios::trunc);
    if (diag) {
      diag << "frame=" << Broodwar->getFrameCount() << "\n";
      diag << "vision_done=" << (g_vision_done ? 1 : 0) << "\n";
      for (Player p : Broodwar->getPlayers()) {
        if (p == Broodwar->self() || p->isNeutral()) continue;
        TilePosition s = p->getStartLocation();
        int seen = 0;
        for (int dx = -2; dx <= 2; ++dx) for (int dy = -2; dy <= 2; ++dy)
          if (Broodwar->isVisible(TilePosition(s.x + dx, s.y + dy))) ++seen;
        diag << "player=" << p->getName() << " ally=" << (Broodwar->self()->isAlly(p) ? 1 : 0)
             << " seen=" << seen << "/25\\n";
      }
    }
  }
  // Подпись бота: заголовок окна и надпись в углу экрана (остаётся на записи)
#ifdef ARENA_ZERG_EASY
  if (Broodwar->getFrameCount() % 120 == 0) label_window("ZergBotEasy (Zerg)");
  Broodwar->drawTextScreen(4, 4, "\x02 ZergBotEasy (Zerg)");
#else
  if (Broodwar->getFrameCount() % 120 == 0) label_window("ZergBot (Zerg)");
  Broodwar->drawTextScreen(4, 4, "\x02 ZergBot (Zerg)");
#endif

  // Камера-режиссёр: держим один бой, пока он идёт, и плавно едем к нему (без дрожи)
  if (Broodwar->getFrameCount() % 8 == 0) {
    Position best_pos = Positions::Unknown;
    int best = 0;
    for (Player p : Broodwar->getPlayers()) {
      if (p->isNeutral()) continue;
      for (Unit u : p->getUnits()) {
        if (!u->exists()) continue;
        if (u->getType().isBuilding() || u->getType().isWorker()) continue;
        int enemies = 0;
        for (Player q : Broodwar->getPlayers()) {
          if (q == p || q->isNeutral()) continue;
          for (Unit e : q->getUnits()) {
            if (!e->exists()) continue;
            if (e->getType().isBuilding()) continue;
            if (e->getDistance(u) < 400) ++enemies;
          }
        }
        if (enemies > best) { best = enemies; best_pos = u->getPosition(); }
      }
    }
    if (best >= 3) {
      // Меняем точку только если там заметно жарче, чем на текущей
      if (!g_cam_target.isValid() || best > g_cam_score + 3) {
        g_cam_target = best_pos;
        g_cam_score = best;
      }
    } else {
      g_cam_score = 0;
      int sx = 0, sy = 0, n = 0;
      for (Unit u : Broodwar->self()->getUnits()) {
        if (!u->exists()) continue;
        if (u->getType().isBuilding() || u->getType().isWorker()) continue;
        sx += u->getPosition().x; sy += u->getPosition().y; ++n;
      }
      if (n > 0) g_cam_target = Position(sx / n, sy / n);
      else g_cam_target = Position(Broodwar->self()->getStartLocation().x * 32, Broodwar->self()->getStartLocation().y * 32);
    }
    if (g_cam_target.isValid()) {
      int tx = g_cam_target.x - 320, ty = g_cam_target.y - 240;
      if (tx < 0) tx = 0;
      if (ty < 0) ty = 0;
      Position cur = Broodwar->getScreenPosition();
      int nx = tx, ny = ty;
      if (cur.isValid()) {
        nx = cur.x + (tx - cur.x) / 4;
        ny = cur.y + (ty - cur.y) / 4;
        int dx = tx - cur.x; if (dx < 0) dx = -dx;
        int dy = ty - cur.y; if (dy < 0) dy = -dy;
        if (dx < 12) nx = tx;
        if (dy < 12) ny = ty;
      }
      Broodwar->setScreenPosition(nx, ny);
    }
  }
  gather_idle_drones();
  handle_economy();
  handle_army();
  write_status();
}

void ZergBot::gather_idle_drones() {
  if (Broodwar->getFrameCount() % 10 != 0) return;
  for (Unit unit : Broodwar->self()->getUnits()) {
    if (!unit->exists()) continue;
    if (!unit->getType().isWorker()) continue;
    if (!unit->isIdle()) continue;
    Unit mineral = Broodwar->getClosestUnit(unit->getPosition(), Filter::IsMineralField);
    if (mineral != nullptr) unit->gather(mineral);
  }
}

bool ZergBot::try_build(UnitType type) {
  Player self = Broodwar->self();
  Unit drone = nullptr;
  for (Unit unit : self->getUnits()) {
    if (!unit->exists()) continue;
    if (!unit->getType().isWorker()) continue;
    if (!unit->isCompleted()) continue;
    if (unit->isConstructing()) continue;
    drone = unit;
    break;
  }
  if (drone == nullptr) return false;

  TilePosition spot = find_spot(type, self->getStartLocation(), drone);
  if (spot == TilePositions::None) return false;
  return drone->build(type, spot);
}

void ZergBot::handle_economy() {
  Player self = Broodwar->self();
  int drones = 0, pools = 0, lings = 0;
  for (Unit unit : self->getUnits()) {
    if (!unit->exists()) continue;
    if (unit->getType() == UnitTypes::Zerg_Drone) ++drones;
    if (unit->getType() == UnitTypes::Zerg_Spawning_Pool) ++pools;
    if (unit->getType() == UnitTypes::Zerg_Zergling) ++lings;
  }

  // Тратим личинок постоянно, иначе экономика застревает
  if (Broodwar->getFrameCount() % 6 != 0) return;

  // Оверлорды: без них лимит упирается и всё встаёт
  const int supply_left = self->supplyTotal() - self->supplyUsed();
  if (supply_left <= 2 && self->minerals() >= 100) {
    for (Unit unit : self->getUnits()) {
      if (unit->getType() != UnitTypes::Zerg_Larva) continue;
      if (unit->morph(UnitTypes::Zerg_Overlord)) return;
    }
  }

  // Второй и третий хатчери: больше личинок — больше армии
  int hatcheries = 0;
  for (Unit unit : self->getUnits()) {
    if (!unit->exists()) continue;
    if (unit->getType() == UnitTypes::Zerg_Hatchery || unit->getType() == UnitTypes::Zerg_Lair || unit->getType() == UnitTypes::Zerg_Hive) ++hatcheries;
  }
  if (hatcheries < kHatcheryMax && drones >= 10 && self->minerals() >= 300 && Broodwar->getFrameCount() > 2000) {
    if (Broodwar->getFrameCount() % 120 == 0) try_build(UnitTypes::Zerg_Hatchery);
  }

  for (Unit unit : self->getUnits()) {
    if (unit->getType() != UnitTypes::Zerg_Larva) continue;
    if (pools == 0 && drones >= 9 && self->minerals() >= 200) {
      if (unit->morph(UnitTypes::Zerg_Spawning_Pool)) return;
    }
    if (pools > 0 && lings < kLingCap && self->minerals() >= 50 && self->supplyUsed() + 1 <= self->supplyTotal()) {
      if (unit->morph(UnitTypes::Zerg_Zergling)) return;
    }
    if (drones < kDroneCap && self->minerals() >= 50 && self->supplyUsed() + 1 <= self->supplyTotal()) {
      if (unit->morph(UnitTypes::Zerg_Drone)) return;
    }
  }

  // Пул, если лярвы не справились (например, все заняты)
  if (pools == 0 && drones >= 9 && self->minerals() >= 200) {
    try_build(UnitTypes::Zerg_Spawning_Pool);
  }
}

void ZergBot::handle_army() {
  Player self = Broodwar->self();
  const int frame = Broodwar->getFrameCount();
  if (frame - last_attack_frame_ < kAttackCooldown) return;

  Unitset lings;
  for (Unit unit : self->getUnits()) {
    if (unit->getType() == UnitTypes::Zerg_Zergling) lings.insert(unit);
  }
  if (lings.empty()) return;

  Position base(self->getStartLocation());

  Unit intruder = Broodwar->getClosestUnit(base, Filter::IsEnemy, kDefendRadius);
  if (intruder != nullptr) {
    for (Unit unit : lings) unit->attack(intruder);
    last_attack_frame_ = frame;
    return;
  }

  if ((int)lings.size() < kLingSquad) {
    for (Unit unit : lings) {
      if (unit->isIdle() && unit->getDistance(base) > 120) unit->move(base);
    }
    last_attack_frame_ = frame;
    return;
  }

  // Фаза развития: до kAttackFrame сидим у базы, копим армию и техимся
  if (frame < kAttackFrame) {
    for (Unit unit : lings) {
      if (unit->isIdle() && unit->getDistance(base) > 120) unit->move(base);
    }
    last_attack_frame_ = frame;
    return;
  }

  Unit target = nullptr;
  int best = INT_MAX;
  // Рубилово: врагов несколько — бьём ближайшего из всех (арбитра пропускаем)
  for (Player enemy_player : Broodwar->enemies()) {
    if (enemy_player == g_referee) continue;
    if (is_observer(enemy_player)) continue;
    for (Unit enemy : enemy_player->getUnits()) {
      if (!enemy->exists()) continue;
      int dist = enemy->getDistance(base);
      if (dist < best) {
        best = dist;
        target = enemy;
      }
    }
  }

  if (target != nullptr) {
    for (Unit unit : lings) unit->attack(target);
  } else {
    Position point(enemy_start_fallback());
    for (Unit unit : lings) unit->attack(point);
  }
  last_attack_frame_ = frame;
}

void ZergBot::write_status() {
  if (Broodwar->getFrameCount() % 120 != 0) return;
  int drones = 0, army = 0, buildings = 0;
  for (Unit unit : Broodwar->self()->getUnits()) {
    if (!unit->exists()) continue;
    if (unit->getType().isWorker()) {
      ++drones;
    } else if (unit->getType().isBuilding()) {
      ++buildings;
    } else {
      ++army;
    }
  }
  std::ofstream out("bwapi-data/results/status_zerg.txt", std::ios::trunc);
  if (out) {
    out << "frame=" << Broodwar->getFrameCount() << "\n"
        << "workers=" << drones << "\n"
        << "army=" << army << "\n"
        << "buildings=" << buildings << "\n"
        << "minerals=" << Broodwar->self()->minerals() << "\n";
  }
}

void ZergBot::onEnd(bool isWinner) {
  std::ofstream out("bwapi-data/results/result_zerg_" +
                        std::to_string(Broodwar->getFrameCount()) + ".txt",
                    std::ios::trunc);
  if (out) {
    out << "winner=" << (isWinner ? 1 : 0) << "\n"
        << "frame=" << Broodwar->getFrameCount() << "\n"
        << "player=" << Broodwar->self()->getName() << "\n"
        << "map=" << Broodwar->mapFileName() << "\n";
  }
}









