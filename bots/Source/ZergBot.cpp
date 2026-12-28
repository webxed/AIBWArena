#include "ZergBot.h"

#include <algorithm>
#include <climits>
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
int kSunken = 1;   // статичная оборона: солнечные колонии (минимум 1)
int kSpore = 0;    // споровые колонии (воздух) — новичку не обязательны
int kHydras = 0;   // гидр для простого бота нет
#else
int kDroneCap = 16;
int kLingSquad = 8;
int kHatcheryMax = 2;
int kLingCap = 40;
int kSunken = 1;   // статичная оборона: солнечные колонии (минимум 1)
int kSpore = 1;    // споровые колонии (воздух; нужен эволюционный зал)
int kHydras = 6;   // гидрaлиски (0-10)
#endif

// Настройки читаются из файла параметров (их подбирает тренер)
int kAttackFrame = 1800;   // до этого кадра — фаза развития; ~2 мин при 15 fps (5-мин матч)
void load_zerg_params() {
  std::ifstream in(kParamsFile);
  if (!in) return;
  std::string line;
  while (std::getline(in, line)) {
    size_t eq = line.find('=');
    if (eq == std::string::npos) continue;
    std::string key = line.substr(0, eq);
    int value = atoi(line.substr(eq + 1).c_str());
    if (key == "spore") { kSpore = value < 0 ? 0 : value; continue; }  // 0 разрешён
    if (key == "hydras") { kHydras = value < 0 ? 0 : value; continue; }  // 0 разрешён
    if (value <= 0) continue;
    if (key == "drone_cap") kDroneCap = value;
    else if (key == "ling_squad") kLingSquad = value;
    else if (key == "hatchery_max") kHatcheryMax = value;
    else if (key == "ling_cap") kLingCap = value;
    else if (key == "attack_frame") kAttackFrame = value;
    else if (key == "sunken") kSunken = value;
  }
  // Фаза развития: не атаковать раньше 5400 кадров (~86 с при 63 fps)
  if (kAttackFrame < 5400) kAttackFrame = 5400;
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

// Куда вести армию, если враг пока не виден: обходим старты карты по кругу
// (свой исключаем). Ближе 180 px и врага не видно — точка пуста, идём дальше.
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
    std::ofstream diag("bwapi-data/results/vision_zerg.txt", std::ios::trunc);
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
  static int defense_deadline = -1;
  int drones = 0, pools = 0, lings = 0, hydras = 0;
  for (Unit unit : self->getUnits()) {
    if (!unit->exists()) continue;
    if (unit->getType() == UnitTypes::Zerg_Drone) ++drones;
    if (unit->getType() == UnitTypes::Zerg_Spawning_Pool) ++pools;
    if (unit->getType() == UnitTypes::Zerg_Zergling) ++lings;
    if (unit->getType() == UnitTypes::Zerg_Hydralisk) ++hydras;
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

  // --- Статичная оборона: колонии крипа -> Sunken (земля) / Spore (воздух) ---
  // Как только пул готов, пока обороны нет — копим на неё и не тратим личинок
  // на линг/дронов (иначе все минералы уходят в рой и колоний не видно).
  int creeps = 0, sunkens = 0, spores = 0, evos = 0;
  bool pool_done = false, evo_done = false;
  for (Unit unit : self->getUnits()) {
    if (!unit->exists()) continue;
    UnitType type = unit->getType();
    if (type == UnitTypes::Zerg_Creep_Colony) ++creeps;
    else if (type == UnitTypes::Zerg_Sunken_Colony) ++sunkens;
    else if (type == UnitTypes::Zerg_Spore_Colony) ++spores;
    else if (type == UnitTypes::Zerg_Evolution_Chamber) {
      ++evos;
      if (unit->isCompleted()) evo_done = true;
    } else if (type == UnitTypes::Zerg_Spawning_Pool && unit->isCompleted()) {
      pool_done = true;
    }
  }
  const int wantSunken = kSunken < 1 ? 1 : kSunken;
  const int wantSpore = kSpore < 0 ? 0 : kSpore;
  const int wantColonies = wantSunken + wantSpore;
  // Приоритет — только минимальная оборона (1 Sunken): быстро, без застоя.
  if (pool_done && sunkens < 1) {
    if (creeps == 0 && sunkens == 0 && self->minerals() >= 75) {
      if (try_build(UnitTypes::Zerg_Creep_Colony)) return;
    }
    if (self->minerals() >= 50) {
      for (Unit unit : self->getUnits()) {
        if (!unit->exists()) continue;
        if (unit->getType() != UnitTypes::Zerg_Creep_Colony) continue;
        if (!unit->isCompleted() || unit->isMorphing()) continue;
        if (unit->morph(UnitTypes::Zerg_Sunken_Colony)) return;
      }
    }
    if (defense_deadline < 0) defense_deadline = Broodwar->getFrameCount() + 1800;
    if (Broodwar->getFrameCount() < defense_deadline) return;  // копим на оборону
  } else if (pool_done) {
    defense_deadline = -1;
  }

  // --- Газ и техника: Extractor -> Lair -> Hydralisk Den -> гидрaлиски ---
  const int wantHydras = kHydras < 0 ? 0 : kHydras;
  int extractors = 0, extractors_pending = 0, lairs = 0, dens = 0;
  bool lair_done = false, den_done = false;
  if (wantHydras > 0) {
    for (Unit unit : self->getUnits()) {
      if (!unit->exists()) continue;
      UnitType type = unit->getType();
      if (type == UnitTypes::Zerg_Extractor) {
        if (unit->isCompleted()) ++extractors; else ++extractors_pending;
      } else if (type == UnitTypes::Zerg_Lair || type == UnitTypes::Zerg_Hive) {
        ++lairs;
        if (unit->isCompleted()) lair_done = true;
      } else if (type == UnitTypes::Zerg_Hydralisk_Den) {
        ++dens;
        if (unit->isCompleted()) den_done = true;
      }
    }
  }
  if (pool_done && wantHydras > 0 && hydras < wantHydras) {
    // Extractor на ближайшем гейзере
    if (extractors + extractors_pending == 0 && self->minerals() >= 50) {
      Unit drone = nullptr;
      for (Unit unit : self->getUnits()) {
        if (unit->getType() != UnitTypes::Zerg_Drone) continue;
        if (!unit->isCompleted() || unit->isConstructing()) continue;
        if (!unit->isGatheringMinerals() && !unit->isIdle()) continue;
        drone = unit;
        break;
      }
      if (drone != nullptr) {
        for (Unit geyser : Broodwar->getAllUnits()) {
          if (geyser->getType() != UnitTypes::Resource_Vespene_Geyser) continue;
          if (geyser->getTilePosition().getDistance(self->getStartLocation()) > 14) continue;
          if (drone->build(UnitTypes::Zerg_Extractor, geyser->getTilePosition())) return;
        }
      }
    }
    // 2 дрона на газ
    for (Unit extractor : self->getUnits()) {
      if (extractor->getType() != UnitTypes::Zerg_Extractor || !extractor->isCompleted()) continue;
      int on_gas = 0;
      for (Unit worker : self->getUnits()) {
        if (worker->getType().isWorker() && worker->getTarget() == extractor) ++on_gas;
      }
      if (on_gas >= 2) continue;
      for (Unit worker : self->getUnits()) {
        if (!worker->getType().isWorker()) continue;
        if (worker->isConstructing()) continue;
        if (worker->getTarget() == extractor) continue;
        if (!worker->isGatheringMinerals() && !worker->isIdle()) continue;
        worker->gather(extractor);
        return;
      }
    }
    // Lair из хатчери
    if (lairs == 0 && self->minerals() >= 150 && self->gas() >= 100) {
      for (Unit unit : self->getUnits()) {
        if (unit->getType() != UnitTypes::Zerg_Hatchery) continue;
        if (!unit->isCompleted() || unit->isMorphing()) continue;
        if (unit->morph(UnitTypes::Zerg_Lair)) return;
        break;
      }
    }
    // Hydralisk Den
    if (lair_done && dens == 0 && self->minerals() >= 100 && self->gas() >= 50) {
      if (try_build(UnitTypes::Zerg_Hydralisk_Den)) return;
    }
  }

  for (Unit unit : self->getUnits()) {
    if (unit->getType() != UnitTypes::Zerg_Larva) continue;
    if (pools == 0 && drones >= 9 && self->minerals() >= 200) {
      if (unit->morph(UnitTypes::Zerg_Spawning_Pool)) return;
    }
    if (den_done && hydras < wantHydras && self->minerals() >= 75 && self->gas() >= 25 &&
        self->supplyUsed() + 1 <= self->supplyTotal()) {
      if (unit->morph(UnitTypes::Zerg_Hydralisk)) return;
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

  // Доп. колонии (Sunken/Spore сверх минимума) и эво-зал — по остаткам бюджета
  if (pool_done && self->minerals() >= 150) {
    if (sunkens + spores + creeps < wantColonies) {
      if (try_build(UnitTypes::Zerg_Creep_Colony)) return;
    }
    if (wantSpore > 0 && spores < wantSpore && evos == 0) {
      if (try_build(UnitTypes::Zerg_Evolution_Chamber)) return;
    }
    for (Unit unit : self->getUnits()) {
      if (!unit->exists()) continue;
      if (unit->getType() != UnitTypes::Zerg_Creep_Colony) continue;
      if (!unit->isCompleted() || unit->isMorphing()) continue;
      if (sunkens < wantSunken) {
        if (unit->morph(UnitTypes::Zerg_Sunken_Colony)) return;
      } else if (spores < wantSpore && evo_done) {
        if (unit->morph(UnitTypes::Zerg_Spore_Colony)) return;
      }
    }
  }
}

void ZergBot::handle_army() {
  Player self = Broodwar->self();
  const int frame = Broodwar->getFrameCount();
  if (frame - last_attack_frame_ < kAttackCooldown) return;

  Unitset lings;
  for (Unit unit : self->getUnits()) {
    if (unit->getType() == UnitTypes::Zerg_Zergling ||
        unit->getType() == UnitTypes::Zerg_Hydralisk) lings.insert(unit);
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
    TilePosition own = self->getStartLocation();
    std::vector<TilePosition> others;
    for (TilePosition t : Broodwar->getStartLocations()) {
      if (t != own) others.push_back(t);
    }
    Position center(0, 0);
    int n = 0;
    for (Unit unit : lings) {
      if (!unit->exists()) continue;
      center.x += unit->getPosition().x;
      center.y += unit->getPosition().y;
      ++n;
    }
    if (n == 0) return;
    center.x /= n;
    center.y /= n;
    if (g_enemy_start.isValid() && center.getDistance(Position(g_enemy_start)) < 400) {
      // дошли до запомненной базы, врага не видно — база пуста или уничтожена
      g_enemy_start = TilePositions::None;
    }
    if (g_enemy_start.isValid()) {
      Position point(g_enemy_start);
      for (Unit unit : lings) unit->attack(point);
    } else if (!others.empty()) {
      // Раскрываем карту: группы идут к разным стартам одновременно.
      std::sort(others.begin(), others.end(), [own](TilePosition a, TilePosition b) {
        return a.getDistance(own) < b.getDistance(own);
      });
      int k = 0;
      for (Unit unit : lings) {
        unit->attack(Position(others[k % others.size()]));
        ++k;
      }
    } else {
      Position point(own);
      for (Unit unit : lings) unit->attack(point);
    }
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
    int nlings = 0;
    int nhydras = 0;
    long lx = 0, ly = 0;
    for (Unit unit : Broodwar->self()->getUnits()) {
      if (!unit->exists()) continue;
      if (unit->getType() == UnitTypes::Zerg_Hydralisk) ++nhydras;
      if (unit->getType() != UnitTypes::Zerg_Zergling) continue;
      ++nlings;
      lx += unit->getPosition().x;
      ly += unit->getPosition().y;
    }
    out << "frame=" << Broodwar->getFrameCount() << "\n"
        << "workers=" << drones << "\n"
        << "army=" << army << "\n"
        << "buildings=" << buildings << "\n"
        << "minerals=" << Broodwar->self()->minerals() << "\n"
        << "lings=" << nlings << "\n"
        << "hydras=" << nhydras << "\n";
    if (nlings > 0) out << "army_center=" << (lx / nlings) << "," << (ly / nlings) << "\n";
    int n_sunken = 0, n_spore = 0;
    for (Unit unit : Broodwar->self()->getUnits()) {
      if (!unit->exists()) continue;
      if (unit->getType() == UnitTypes::Zerg_Sunken_Colony) ++n_sunken;
      else if (unit->getType() == UnitTypes::Zerg_Spore_Colony) ++n_spore;
    }
    out << "sunken=" << n_sunken << "\n"
        << "spore=" << n_spore << "\n";
    out << "search_index=" << g_search_index << "\n"
        << "enemy_start_valid=" << (g_enemy_start.isValid() ? 1 : 0) << "\n"
        << "last_attack_frame=" << last_attack_frame_ << "\n";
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
