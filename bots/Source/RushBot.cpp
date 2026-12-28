#include "RushBot.h"

#include <algorithm>
#include <climits>
#include <cstdlib>
#include <fstream>
#include <string>
#include <vector>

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

// Арбитр (наблюдатель); обзор ботам не даём
Player g_referee = nullptr;
bool g_setup_done = false;
TilePosition g_enemy_start = TilePositions::None;
int g_search_index = 0;
Position g_cam_target = Positions::Unknown;
int g_cam_score = 0;
// Арбитр (RefBot) не должен быть целью ботов
bool is_observer(Player player) {
  std::string name = player->getName();
  return name.find("Ref") != std::string::npos;
}

int kAttackSquad = 3;      // раш: идём в атаку уже с тремя морпехами
int kWorkerCap = 10;       // рабочих мало, всё в армию
const int kBuildRange = 20;      // радиус поиска места под здание, в тайлах
const int kDefendRadius = 500;   // пиксели: враг ближе — обороняемся
const int kAttackCooldown = 8;   // кадры между приказами атаки
int kAttackFrame = 1500;   // раш выходит раньше: ~100 с при 15 fps (5-мин матч)

// Настройки читаются из bwapi-data/results/bot_params_rush.txt (их подбирает тренер)
void load_rush_params() {
  std::ifstream in("bwapi-data/results/bot_params_rush.txt");
  if (!in) return;
  std::string line;
  while (std::getline(in, line)) {
    size_t eq = line.find('=');
    if (eq == std::string::npos) continue;
    std::string key = line.substr(0, eq);
    int value = atoi(line.substr(eq + 1).c_str());
    if (value <= 0) continue;
    if (key == "worker_cap") kWorkerCap = value;
    else if (key == "attack_squad") kAttackSquad = value;
    else if (key == "attack_frame") kAttackFrame = value;
  }
}

// Врага не видно из тумана: запоминаем его базу, как только заметили здание.
bool update_enemy_start() {
  if (g_enemy_start.isValid()) return false;
  for (Player enemy_player : Broodwar->enemies()) {
    if (enemy_player == g_referee) continue;
    if (is_observer(enemy_player)) continue;
    for (Unit u : enemy_player->getUnits()) {
      if (!u->exists()) continue;
      if (!u->getType().isBuilding()) continue;
      TilePosition t = u->getTilePosition();
      if (t.isValid()) {
        g_enemy_start = t;
        return true;
      }
    }
  }
  return false;
}

// Куда вести армию, если враг пока не виден: обходим старты карты по кругу.
Position next_search_point(Position center) {
  TilePosition own = Broodwar->self()->getStartLocation();
  if (g_enemy_start.isValid()) {
    Position ep(g_enemy_start);
    if (!center.isValid() || center.getDistance(ep) > 180) return ep;
    g_enemy_start = TilePositions::None;
  }
  std::vector<TilePosition> others;
  for (TilePosition t : Broodwar->getStartLocations()) {
    if (t != own) others.push_back(t);
  }
  if (others.empty()) return Position(own);
  std::sort(others.begin(), others.end(), [own](TilePosition a, TilePosition b) {
    return a.getDistance(own) < b.getDistance(own);
  });
  if (g_search_index < 0 || g_search_index >= static_cast<int>(others.size())) g_search_index = 0;
  Position target(others[g_search_index]);
  if (center.isValid() && center.getDistance(target) < 180) {
    g_search_index = (g_search_index + 1) % static_cast<int>(others.size());
    target = Position(others[g_search_index]);
  }
  return target;
}

}  // namespace

void RushBot::onStart() {
  {
    std::ifstream in("bwapi-data/results/referee.txt");
    std::string refname;
    if (in >> refname) {
      for (Player p : Broodwar->getPlayers()) {
        if (p->getName() == refname) { g_referee = p; break; }
      }
    }
  }
  load_rush_params();
  Broodwar->sendText("Арена-раш: бот запущен");

  std::ofstream out;
  std::string path = "bwapi-data/results/start_rush.txt";
  out.open(path.c_str(), std::ios::trunc);
  if (out) {
    out << "map=" << Broodwar->mapFileName() << "\n"
        << "player=" << Broodwar->self()->getName() << "\n"
        << "bot=rush\n";
  }
}

void RushBot::onEnd(bool isWinner) {
  Broodwar->sendText(isWinner ? "Арена-раш: победа" : "Арена-раш: поражение");

  std::ofstream out;
  std::string path = "bwapi-data/results/result_rush_" +
                     std::to_string(Broodwar->getFrameCount()) + ".txt";
  out.open(path.c_str(), std::ios::trunc);
  if (out) {
    out << "winner=" << (isWinner ? 1 : 0) << "\n"
        << "frame=" << Broodwar->getFrameCount() << "\n"
        << "player=" << Broodwar->self()->getName() << "\n"
        << "bot=rush\n";
  }
}

void RushBot::onFrame() {
  // Общего обзора у играющих ботов нет — туман войны как в обычной игре.
  // Полную карту имеет только наблюдатель RefBot (CompleteMapInformation).
  if (!g_setup_done && Broodwar->getFrameCount() >= 30) {
    if (g_referee != nullptr) Broodwar->setAlliance(g_referee, true, false);  // арбитра (если есть) не бьём
    g_setup_done = true;
  }
  if (Broodwar->isReplay()) return;
  update_enemy_start();

  // Диагностика обзора: что реально видит этот бот у стартовых баз других
  if (Broodwar->getFrameCount() % 120 == 0) {
    std::ofstream diag("bwapi-data/results/vision_rush.txt", std::ios::trunc);
    if (diag) {
      diag << "frame=" << Broodwar->getFrameCount() << "\n";
      diag << "vision_shared=0\n";
      TilePosition own_start = Broodwar->self()->getStartLocation();
      diag << "self_start=" << own_start.x << "," << own_start.y << "\n";
      diag << "map_starts=";
      for (TilePosition t : Broodwar->getStartLocations()) diag << t.x << "," << t.y << ";";
      diag << "\n";
      for (Player p : Broodwar->getPlayers()) {
        if (p == Broodwar->self() || p->isNeutral()) continue;
        TilePosition s = p->getStartLocation();
        int seen = 0;
        if (s.isValid()) {
          for (int dx = -2; dx <= 2; ++dx) for (int dy = -2; dy <= 2; ++dy)
            if (Broodwar->isVisible(TilePosition(s.x + dx, s.y + dy))) ++seen;
        }
        int visible_units = 0;
        for (Unit u : p->getUnits()) if (u->exists()) ++visible_units;
        diag << "player=" << p->getName() << " ally=" << (Broodwar->self()->isAlly(p) ? 1 : 0)
             << " start=" << s.x << "," << s.y << " valid=" << (s.isValid() ? 1 : 0)
             << " seen=" << seen << "/25 units_visible=" << visible_units << "\n";
      }
    }
  }
  // Подпись бота: заголовок окна и надпись в углу экрана (остаётся на записи)
  if (Broodwar->getFrameCount() % 120 == 0) label_window("RushBot (Terran)");
  Broodwar->drawTextScreen(4, 4, "\x02 RushBot (Terran)");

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
  if (Broodwar->self() == nullptr) return;

  handle_supply_depot();
  handle_production();
  handle_economy();
  handle_army();
  write_status();
}

void RushBot::write_status() {
  if (Broodwar->getFrameCount() % 120 != 0) return;
  int workers = 0, army = 0, buildings = 0;
  for (Unit unit : Broodwar->self()->getUnits()) {
    if (unit->getType().isWorker()) {
      ++workers;
    } else if (unit->getType().isBuilding()) {
      ++buildings;
    } else {
      ++army;
    }
  }
  std::ofstream out;
  out.open("bwapi-data/results/status_rush.txt", std::ios::trunc);
  if (out) {
    out << "frame=" << Broodwar->getFrameCount() << "\n"
        << "workers=" << workers << "\n"
        << "army=" << army << "\n"
        << "buildings=" << buildings << "\n"
        << "minerals=" << Broodwar->self()->minerals() << "\n";

  // Диагностика: что видит бот и где ближайший враг
  int enemy_visible = 0;
  Unit nearest = nullptr;
  int best_dist = INT_MAX;
  Position home(Broodwar->self()->getStartLocation());
  for (Player enemy_player : Broodwar->enemies()) {
    if (enemy_player == g_referee) continue;
    if (is_observer(enemy_player)) continue;
    for (Unit enemy : enemy_player->getUnits()) {
      if (!enemy->exists()) continue;
      ++enemy_visible;
      int d = enemy->getDistance(home);
      if (d < best_dist) { best_dist = d; nearest = enemy; }
    }
  }
  // Свои здания и центр армии — чтобы понять, где стоит последняя база
  for (Unit own : Broodwar->self()->getUnits()) {
    if (!own->exists()) continue;
    if (!own->getType().isBuilding()) continue;
    out << "own_building=" << own->getType().c_str()
        << "@" << own->getTilePosition().x << "," << own->getTilePosition().y << "\n";
  }
  int mx = 0, my = 0, mn = 0;
  for (Unit unit : Broodwar->self()->getUnits()) {
    if (unit->getType() != UnitTypes::Terran_Marine) continue;
    mx += unit->getPosition().x;
    my += unit->getPosition().y;
    ++mn;
  }
  if (mn > 0) out << "army_center=" << (mx / mn) << "," << (my / mn) << "\n";
  out << "enemy_visible=" << enemy_visible << "\n";
  if (nearest != nullptr) {
    out << "nearest_enemy=" << nearest->getType().c_str()
        << "@" << nearest->getPosition().x << "," << nearest->getPosition().y
        << " dist=" << best_dist << "\n";
  }
  }
}
void RushBot::handle_economy() {
  Player self = Broodwar->self();

  for (Unit unit : self->getUnits()) {
    if (!unit->getType().isWorker()) continue;
    if (unit->isConstructing()) continue;
    if (!unit->isIdle()) continue;
    Unit mineral = Broodwar->getClosestUnit(unit->getPosition(), Filter::IsMineralField);
    if (mineral != nullptr) unit->gather(mineral);
  }

  int workers = 0;
  for (Unit unit : self->getUnits()) {
    if (unit->getType().isWorker()) ++workers;
  }
  if (workers >= kWorkerCap) return;

  for (Unit unit : self->getUnits()) {
    if (unit->getType() != UnitTypes::Terran_Command_Center) continue;
    if (!unit->isCompleted()) continue;
    if (unit->isTraining()) continue;
    if (self->supplyUsed() + 1 > self->supplyTotal()) continue;
    if (self->minerals() < 50) continue;
    unit->train(UnitTypes::Terran_SCV);
  }
}

bool RushBot::try_build(UnitType type, TilePosition near) {
  Player self = Broodwar->self();

  Unit worker = nullptr;
  for (Unit unit : self->getUnits()) {
    if (!unit->getType().isWorker()) continue;
    if (!unit->isCompleted()) continue;
    if (unit->isConstructing()) continue;
    worker = unit;
    break;
  }
  if (worker == nullptr) return false;

  for (int radius = 0; radius <= kBuildRange; ++radius) {
    for (int dx = -radius; dx <= radius; ++dx) {
      for (int dy = -radius; dy <= radius; ++dy) {
        if (std::max(std::abs(dx), std::abs(dy)) != radius) continue;

        TilePosition spot(near.x + dx, near.y + dy);
        if (!spot.isValid()) continue;
        if (!Broodwar->canBuildHere(spot, type, worker, true)) continue;

        if (worker->build(type, spot)) {
          last_build_frame_ = Broodwar->getFrameCount();
          return true;
        }
      }
    }
  }
  // Резерв: штатный поиск BWAPI с большим радиусом
  TilePosition fallback = Broodwar->getBuildLocation(type, near, 32);
  if (fallback != TilePositions::None && Broodwar->canBuildHere(fallback, type, worker, true)) {
    if (worker->build(type, fallback)) {
      last_build_frame_ = Broodwar->getFrameCount();
      return true;
    }
  }
  return false;
}

void RushBot::handle_supply_depot() {
  Player self = Broodwar->self();

  if (self->supplyTotal() - self->supplyUsed() > 2) return;
  if (self->minerals() < 100) return;
  if (Broodwar->getFrameCount() - last_build_frame_ < 16) return;

  for (Unit unit : self->getUnits()) {
    if (unit->getType() != UnitTypes::Terran_Supply_Depot) continue;
    if (!unit->isCompleted()) return;
  }

  try_build(UnitTypes::Terran_Supply_Depot, self->getStartLocation());
}

void RushBot::handle_production() {
  Player self = Broodwar->self();

  int barracks = 0;
  for (Unit unit : self->getUnits()) {
    if (unit->getType() == UnitTypes::Terran_Barracks) ++barracks;
  }

  if (barracks == 0 && self->minerals() >= 150) {
    try_build(UnitTypes::Terran_Barracks, self->getStartLocation());
  }
  // Вторая казарма: к 3-4 минутам позволяет держать темп с ArenaBot.
  if (barracks == 1 && self->minerals() >= 300) {
    try_build(UnitTypes::Terran_Barracks, self->getStartLocation());
  }

  for (Unit unit : self->getUnits()) {
    if (unit->getType() != UnitTypes::Terran_Barracks) continue;
    if (!unit->isCompleted()) continue;
    if (unit->isTraining()) continue;
    if (self->supplyUsed() + 1 > self->supplyTotal()) continue;
    if (self->minerals() < 50) continue;
    unit->train(UnitTypes::Terran_Marine);
  }
}

void RushBot::handle_army() {
  Player self = Broodwar->self();
  const int frame = Broodwar->getFrameCount();
  if (frame - last_attack_frame_ < kAttackCooldown) return;

  Unitset marines;
  for (Unit unit : self->getUnits()) {
    if (unit->getType() == UnitTypes::Terran_Marine) marines.insert(unit);
  }
  if (marines.empty()) {
    last_attack_frame_ = frame;
    return;
  }

  Position base(self->getStartLocation());

  // Оборона: враг подошёл к базе
  Unit intruder = Broodwar->getClosestUnit(base, Filter::IsEnemy, kDefendRadius);
  if (intruder != nullptr) {
    for (Unit unit : marines) unit->attack(intruder);
    last_attack_frame_ = frame;
    return;
  }


  // Фаза развития: до kAttackFrame сидим у базы, копим армию и техимся
  if (frame < kAttackFrame) {
    for (Unit unit : marines) {
      if (unit->isIdle() && unit->getDistance(base) > 160) unit->move(base);
    }
    last_attack_frame_ = frame;
    return;
  }
  // Раш: как только набралось три морпеха — идём на ближайшую видимую цель
  if (marines.size() >= (size_t)kAttackSquad) {
    int sx = 0, sy = 0;
    for (Unit unit : marines) {
      sx += unit->getPosition().x;
      sy += unit->getPosition().y;
    }
    Position center(sx / (int)marines.size(), sy / (int)marines.size());

    Unit target = nullptr;
    int best = INT_MAX;
    for (Player enemy_player : Broodwar->enemies()) {
      if (enemy_player == g_referee) continue;
      if (is_observer(enemy_player)) continue;
      for (Unit enemy : enemy_player->getUnits()) {
        if (!enemy->exists()) continue;
        int dist = enemy->getDistance(center);
        if (dist < best) {
          best = dist;
          target = enemy;
        }
      }
    }

    if (target != nullptr) {
      for (Unit unit : marines) unit->attack(target);
    } else {
      // Ничего не видно — раскрываем карту: группы идут к разным стартам.
      TilePosition own = self->getStartLocation();
      std::vector<TilePosition> others;
      for (TilePosition t : Broodwar->getStartLocations()) {
        if (t != own) others.push_back(t);
      }
      if (g_enemy_start.isValid() && center.getDistance(Position(g_enemy_start)) < 400) {
        g_enemy_start = TilePositions::None;
      }
      if (g_enemy_start.isValid()) {
        Position point(g_enemy_start);
        for (Unit unit : marines) unit->attack(point);
      } else if (!others.empty()) {
        std::sort(others.begin(), others.end(), [own](TilePosition a, TilePosition b) {
          return a.getDistance(own) < b.getDistance(own);
        });
        int k = 0;
        for (Unit unit : marines) {
          unit->attack(Position(others[k % others.size()]));
          ++k;
        }
      } else {
        Position point(own);
        for (Unit unit : marines) unit->attack(point);
      }
    }
  }
  last_attack_frame_ = frame;
}



