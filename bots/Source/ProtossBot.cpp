#include "ProtossBot.h"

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

// Настройки читаются из bwapi-data/results/bot_params_protoss.txt (их подбирает тренер)
int kProbeCap = 18;
int kZealotSquad = 4;
int kCannons = 2;
int kGateways = 2;
int kSupplyLow = 4;

int kAttackFrame = 1800;   // до этого кадра — фаза развития; ~2 мин при 15 fps (5-мин матч)
void load_params() {
  std::ifstream in("bwapi-data/results/bot_params_protoss.txt");
  if (!in) return;
  std::string line;
  while (std::getline(in, line)) {
    size_t eq = line.find('=');
    if (eq == std::string::npos) continue;
    std::string key = line.substr(0, eq);
    int value = atoi(line.substr(eq + 1).c_str());
    if (key == "cannons") { kCannons = value; continue; }  // 0 тоже читаем; минимум 1 гарантирован в экономике
    if (value <= 0) continue;
    if (key == "probe_cap") kProbeCap = value;
    else if (key == "zealot_squad") kZealotSquad = value;
    else if (key == "cannons") kCannons = value;
    else if (key == "gateways") kGateways = value;
    else if (key == "supply_low") kSupplyLow = value;
    else if (key == "attack_frame") kAttackFrame = value;
  }
  // Фаза развития: не атаковать раньше 5400 кадров (~86 с реального времени при 63 fps)
  if (kAttackFrame < 5400) kAttackFrame = 5400;
}
const int kDefendRadius = 600;
const int kAttackCooldown = 12;

bool is_observer(Player player) {
  std::string name = player->getName();
  return name.find("Ref") != std::string::npos;
}

// Спираль: ищем тайл, где игра реально разрешит стройку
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

void ProtossBot::onStart() {
  {
    std::ifstream in("bwapi-data/results/referee.txt");
    std::string refname;
    if (in >> refname) {
      for (Player p : Broodwar->getPlayers()) {
        if (p->getName() == refname) { g_referee = p; break; }
      }
    }
  }
  load_params();
  Broodwar->sendText("ProtossBot: старт");
  std::ofstream out("bwapi-data/results/start_protoss.txt", std::ios::trunc);
  if (out) {
    out << "map=" << Broodwar->mapFileName() << "\n"
        << "player=" << Broodwar->self()->getName() << "\n";
  }
}

void ProtossBot::onFrame() {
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
    std::ofstream diag("bwapi-data/results/vision_protoss.txt", std::ios::trunc);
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
  if (Broodwar->getFrameCount() % 120 == 0) label_window("ProtossBot (Protoss)");
  Broodwar->drawTextScreen(4, 4, "\x02 ProtossBot (Protoss)");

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
  gather_idle_probes();
  handle_economy();
  handle_army();
  write_status();
}

void ProtossBot::gather_idle_probes() {
  if (Broodwar->getFrameCount() % 10 != 0) return;
  for (Unit unit : Broodwar->self()->getUnits()) {
    if (!unit->exists()) continue;
    if (!unit->getType().isWorker()) continue;
    if (!unit->isIdle()) continue;
    Unit mineral = Broodwar->getClosestUnit(unit->getPosition(), Filter::IsMineralField);
    if (mineral != nullptr) unit->gather(mineral);
  }
}

bool ProtossBot::try_build(UnitType type) {
  Player self = Broodwar->self();
  Unit worker = nullptr;
  for (Unit unit : self->getUnits()) {
    if (!unit->exists()) continue;
    if (!unit->getType().isWorker()) continue;
    if (!unit->isCompleted()) continue;
    if (unit->isConstructing()) continue;
    worker = unit;
    break;
  }
  if (worker == nullptr) return false;

  TilePosition spot = find_spot(type, self->getStartLocation(), worker);
  if (spot == TilePositions::None) return false;
  return worker->build(type, spot);
}

bool ProtossBot::try_build_on_geyser(UnitType type) {
  Player self = Broodwar->self();
  Unit worker = nullptr;
  for (Unit unit : self->getUnits()) {
    if (!unit->exists()) continue;
    if (!unit->getType().isWorker()) continue;
    if (!unit->isCompleted()) continue;
    if (unit->isConstructing()) continue;
    worker = unit;
    break;
  }
  if (worker == nullptr) return false;

  for (Unit unit : Broodwar->getAllUnits()) {
    if (unit->getType() != UnitTypes::Resource_Vespene_Geyser) continue;
    return worker->build(type, unit->getTilePosition());
  }
  return false;
}

void ProtossBot::handle_economy() {
  Player self = Broodwar->self();
  static int defense_deadline = -1;

  int probes = 0, pylons = 0, gateways = 0, forges = 0, cannons = 0;
  int cores = 0, assimilators = 0;
  bool forge_ready = false, gateway_ready = false;
  for (Unit unit : self->getUnits()) {
    if (!unit->exists()) continue;
    UnitType type = unit->getType();
    if (type == UnitTypes::Protoss_Probe) ++probes;
    else if (type == UnitTypes::Protoss_Pylon) ++pylons;
    else if (type == UnitTypes::Protoss_Gateway) { ++gateways; if (unit->isCompleted()) gateway_ready = true; }
    else if (type == UnitTypes::Protoss_Forge) { ++forges; if (unit->isCompleted()) forge_ready = true; }
    else if (type == UnitTypes::Protoss_Photon_Cannon) ++cannons;
    else if (type == UnitTypes::Protoss_Cybernetics_Core) ++cores;
    else if (type == UnitTypes::Protoss_Assimilator) ++assimilators;
  }

  const int supply_left = self->supplyTotal() - self->supplyUsed();
  const int minerals = self->minerals();
  const int gas = self->gas();
  const bool leg_enhancements =
      Broodwar->self()->getUpgradeLevel(UpgradeTypes::Leg_Enhancements) > 0;

  // Газ: 2-3 пробы на каждый достроенный ассимилятор (иначе ядро и драгуны не появятся)
  for (Unit assimilator : self->getUnits()) {
    if (assimilator->getType() != UnitTypes::Protoss_Assimilator || !assimilator->isCompleted()) continue;
    int on_gas = 0;
    for (Unit worker : self->getUnits()) {
      if (worker->getType().isWorker() && worker->getTarget() == assimilator) ++on_gas;
    }
    if (on_gas >= 3) continue;
    for (Unit worker : self->getUnits()) {
      if (!worker->getType().isWorker()) continue;
      if (worker->isConstructing()) continue;
      if (worker->getTarget() == assimilator) continue;
      if (!worker->isGatheringMinerals() && !worker->isIdle()) continue;
      worker->gather(assimilator);
      return;
    }
  }

  // 1. Питание
  if (supply_left <= kSupplyLow && minerals >= 100 && try_build(UnitTypes::Protoss_Pylon)) return;

  // 2. Первый пилон — без него врата не поставить
  if (pylons == 0 && minerals >= 100 && try_build(UnitTypes::Protoss_Pylon)) return;

  // 3. Врата: после шести проб, чтобы армия появилась уже к ~1.5 минуте
  if (gateways == 0 && probes >= 6 && minerals >= 150 &&
      try_build(UnitTypes::Protoss_Gateway)) {
    return;
  }

  // 4. Пробы до шести — база экономики
  if (probes < 6 && minerals >= 50) {
    for (Unit unit : self->getUnits()) {
      if (unit->getType() != UnitTypes::Protoss_Nexus) continue;
      if (unit->train(UnitTypes::Protoss_Probe)) return;
    }
  }

  // 4b. Статичная оборона обязательна: форж + минимум одна фотонная пушка.
  // Пока обороны нет — копим на неё: не тратим на лишние врата, зилотов/пробы.
  const int wantCannons = kCannons < 1 ? 1 : kCannons;
  if (forges == 0 && gateways >= 1 && minerals >= 150 && probes >= 6 &&
      try_build(UnitTypes::Protoss_Forge)) {
    return;
  }
  if (forge_ready && cannons < 1 && minerals >= 150 &&
      try_build(UnitTypes::Protoss_Photon_Cannon)) {
    return;
  }
  const bool defense_done = forge_ready && cannons >= 1;
  if (!defense_done) {
    if (defense_deadline < 0) defense_deadline = Broodwar->getFrameCount() + 1500;
    if (Broodwar->getFrameCount() < defense_deadline) return;  // копим на форж и пушку
  } else {
    defense_deadline = -1;
  }

  // 4c. Газ и ядро — раньше лишних врат и зилотов: без них драгунов не будет.
  if (assimilators == 0 && forges > 0 && minerals >= 100 && probes >= 6 &&
      try_build_on_geyser(UnitTypes::Protoss_Assimilator)) {
    return;
  }
  if (cores == 0 && gateway_ready && minerals >= 200 &&
      try_build(UnitTypes::Protoss_Cybernetics_Core)) {
    return;
  }
  if (cores == 0 && gateway_ready) {
    return;  // копим 200 минералов на ядро, не тратя на зилотов/проб
  }

  // 4d. Дополнительные врата — уже после ядра, когда есть газ/драгуны.
  if (gateways >= 1 && gateways < kGateways && minerals >= 150 &&
      try_build(UnitTypes::Protoss_Gateway)) {
    return;
  }

  // 5. Зилоты — приоритет после первых врат: 5-минутный матч не ждёт,
  // пока экономика дорастёт до потолка.
  for (Unit unit : self->getUnits()) {
    if (unit->getType() != UnitTypes::Protoss_Gateway) continue;
    if (cores > 0 && gas >= 50 && minerals >= 125 && unit->train(UnitTypes::Protoss_Dragoon)) return;
    if (unit->train(UnitTypes::Protoss_Zealot)) return;
  }

  // 6. Добираем экономику до probe_cap, когда армия уже строится.
  // Порог 150: иначе пробы (50) съедают все минералы и врата никогда не
  // накопят 100 на зилота / 125 на драгуна (при газальной экономике — баг).
  if (probes < kProbeCap && gateways > 0 && minerals >= 150) {
    for (Unit unit : self->getUnits()) {
      if (unit->getType() != UnitTypes::Protoss_Nexus) continue;
      if (unit->train(UnitTypes::Protoss_Probe)) return;
    }
  }

  // 7. Статичная оборона (форж + пушки) уже обработана выше в 4c;
  // kCannons задаёт, сколько пушек строить (минимум одна).

  // 8. Газ, ядро, скорость зилотов
  if (assimilators == 0 && forges > 0 && minerals >= 150 &&
      try_build_on_geyser(UnitTypes::Protoss_Assimilator)) {
    return;
  }
  if (cores == 0 && assimilators > 0 && minerals >= 250 &&
      try_build(UnitTypes::Protoss_Cybernetics_Core)) {
    return;
  }
  if (cores > 0 && !leg_enhancements && gas >= 100 && minerals >= 100) {
    for (Unit unit : self->getUnits()) {
      if (unit->getType() != UnitTypes::Protoss_Cybernetics_Core) continue;
      if (!unit->isCompleted()) continue;
      if (unit->upgrade(UpgradeTypes::Leg_Enhancements)) return;
    }
  }

  // 9. Газовые пробы
  for (Unit unit : self->getUnits()) {
    if (unit->getType() != UnitTypes::Protoss_Assimilator) continue;
    if (!unit->isCompleted()) continue;
    int on_gas = 0;
    for (Unit worker : self->getUnits()) {
      if (!worker->getType().isWorker()) continue;
      if (worker->getTarget() == unit) ++on_gas;
    }
    if (on_gas >= 3) continue;
    for (Unit worker : self->getUnits()) {
      if (!worker->getType().isWorker()) continue;
      if (!worker->isIdle()) continue;
      if (worker->gather(unit)) break;
    }
  }

  // Доп. пушки (по параметрам) — без приоритета, по остаткам бюджета
  if (forge_ready && cannons < wantCannons && minerals >= 150) {
    try_build(UnitTypes::Protoss_Photon_Cannon);
  }
}
void ProtossBot::handle_army() {
  Player self = Broodwar->self();
  const int frame = Broodwar->getFrameCount();
  if (frame - last_attack_frame_ < kAttackCooldown) return;

  Unitset zealots;
  for (Unit unit : self->getUnits()) {
    if (unit->getType() == UnitTypes::Protoss_Zealot ||
        unit->getType() == UnitTypes::Protoss_Dragoon) zealots.insert(unit);
  }

  Position base(self->getStartLocation());

  // Враг у базы: зилоты дерутся, пробы убегают от него
  Unit intruder = Broodwar->getClosestUnit(base, Filter::IsEnemy, kDefendRadius);
  if (intruder != nullptr) {
    for (Unit unit : zealots) unit->attack(intruder);
    for (Unit worker : self->getUnits()) {
      if (!worker->getType().isWorker()) continue;
      if (worker->getDistance(intruder) > 400) continue;
      if (zealots.size() >= 2) {
        // Есть прикрытие: пробы дерутся вместе с зилотами (проба-пул)
        Unit nearest = Broodwar->getClosestUnit(worker->getPosition(), Filter::IsEnemy, 300);
        if (nearest != nullptr) {
          worker->attack(nearest);
          continue;
        }
      }
      Position flee = worker->getPosition();
      int dx = flee.x - intruder->getPosition().x;
      int dy = flee.y - intruder->getPosition().y;
      if (dx == 0 && dy == 0) dx = 32;
      flee.x = base.x + dx * 3;
      flee.y = base.y + dy * 3;
      worker->move(flee);
    }
    last_attack_frame_ = frame;
    return;
  }

  if (zealots.empty()) return;

  if (static_cast<int>(zealots.size()) < kZealotSquad) {
    for (Unit unit : zealots) {
      if (unit->isIdle()) unit->move(base);
    }
    last_attack_frame_ = frame;
    return;
  }

  // Фаза развития: до kAttackFrame сидим у базы, копим армию и техимся
  if (frame < kAttackFrame) {
    for (Unit unit : zealots) {
      if (unit->isIdle() && unit->getDistance(base) > 160) unit->move(base);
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
    for (Unit unit : zealots) unit->attack(target);
  } else {
    TilePosition own = self->getStartLocation();
    std::vector<TilePosition> others;
    for (TilePosition t : Broodwar->getStartLocations()) {
      if (t != own) others.push_back(t);
    }
    Position center(0, 0);
    int n = 0;
    for (Unit unit : zealots) {
      if (!unit->exists()) continue;
      center.x += unit->getPosition().x;
      center.y += unit->getPosition().y;
      ++n;
    }
    if (n == 0) { last_attack_frame_ = frame; return; }
    center.x /= n;
    center.y /= n;
    if (g_enemy_start.isValid() && center.getDistance(Position(g_enemy_start)) < 400) {
      g_enemy_start = TilePositions::None;
    }
    if (g_enemy_start.isValid()) {
      Position point(g_enemy_start);
      for (Unit unit : zealots) unit->attack(point);
    } else if (!others.empty()) {
      std::sort(others.begin(), others.end(), [own](TilePosition a, TilePosition b) {
        return a.getDistance(own) < b.getDistance(own);
      });
      int k = 0;
      for (Unit unit : zealots) {
        unit->attack(Position(others[k % others.size()]));
        ++k;
      }
    } else {
      Position point(own);
      for (Unit unit : zealots) unit->attack(point);
    }
  }
  last_attack_frame_ = frame;
}
void ProtossBot::write_status() {
  if (Broodwar->getFrameCount() % 120 != 0) return;
  int probes = 0, army = 0, buildings = 0;
  for (Unit unit : Broodwar->self()->getUnits()) {
    if (!unit->exists()) continue;
    if (unit->getType().isWorker()) {
      ++probes;
    } else if (unit->getType().isBuilding()) {
      ++buildings;
    } else {
      ++army;
    }
  }
  // Трассировка развития: по ней видно, на что уходят деньги
  {
    int gateways = 0, cannons = 0, forges = 0, cores = 0, zealots = 0, assimilators = 0, dragoons = 0;
    for (Unit unit : Broodwar->self()->getUnits()) {
      UnitType type = unit->getType();
      if (type == UnitTypes::Protoss_Gateway) ++gateways;
      else if (type == UnitTypes::Protoss_Photon_Cannon) ++cannons;
      else if (type == UnitTypes::Protoss_Forge) ++forges;
      else if (type == UnitTypes::Protoss_Cybernetics_Core) ++cores;
      else if (type == UnitTypes::Protoss_Zealot) ++zealots;
      else if (type == UnitTypes::Protoss_Dragoon) ++dragoons;
      else if (type == UnitTypes::Protoss_Assimilator) ++assimilators;
    }
    std::ofstream trace("bwapi-data/results/protoss_trace.txt", std::ios::app);
    trace << Broodwar->getFrameCount()
          << " пробы=" << probes
          << " зилоты=" << zealots
          << " драгуны=" << dragoons
          << " врата=" << gateways
          << " пушки=" << cannons
          << " форж=" << forges
          << " ядро=" << cores
          << " газ=" << Broodwar->self()->gas()
          << " мин=" << Broodwar->self()->minerals()
          << " скорость=" << Broodwar->self()->getUpgradeLevel(UpgradeTypes::Leg_Enhancements)
          << "\n";
  }

  std::ofstream out("bwapi-data/results/status_protoss.txt", std::ios::trunc);
  if (out) {
    out << "frame=" << Broodwar->getFrameCount() << "\n"
        << "workers=" << probes << "\n"
        << "army=" << army << "\n"
        << "buildings=" << buildings << "\n"
        << "minerals=" << Broodwar->self()->minerals() << "\n";
  }
}

void ProtossBot::onEnd(bool isWinner) {
  std::ofstream out("bwapi-data/results/result_protoss_" +
                        std::to_string(Broodwar->getFrameCount()) + ".txt",
                    std::ios::trunc);
  if (out) {
    out << "winner=" << (isWinner ? 1 : 0) << "\n"
        << "frame=" << Broodwar->getFrameCount() << "\n"
        << "player=" << Broodwar->self()->getName() << "\n"
        << "map=" << Broodwar->mapFileName() << "\n";
  }
}








