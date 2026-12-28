#include "RefBot.h"

#include <fstream>
#include <string>

using namespace BWAPI;

void RefBot::onStart() {
  // Главное: арбитр видит всю карту, а не только свой туман
  Broodwar->enableFlag(Flag::CompleteMapInformation);
  // Снимает туман и на самом экране арбитра: API-флаг экран не чистит
  Broodwar->setRevealAll(true);
  Broodwar->sendText("Арбитр: полная карта включена");
  write_state("ref_start.txt");

  // Имя игрока-арбитра: боты читают его и отдают ему свой обзор
  {
    std::ofstream out("bwapi-data/results/referee.txt", std::ios::trunc);
    if (out) out << Broodwar->self()->getName() << "\n";
  }
}

// Общий обзор: просим у каждого игрока shared vision — иначе экран арбитра остаётся в тумане
void RefBot::share_vision() {
  for (Player player : Broodwar->getPlayers()) {
    if (player == Broodwar->self() || player->isNeutral()) continue;
    Broodwar->setVision(player, true);
  }
}

void RefBot::onFrame() {
  if (Broodwar->isReplay()) return;
  if (Broodwar->getFrameCount() % 120 == 0) share_vision();
  // Камера-режиссёр выключена: арбитр не дёргает обзор, можно двигать карту вручную
  // direct_camera();
  if (Broodwar->getFrameCount() % 120 != 0) return;
  write_state("ref_state.txt");
}

// Камера-режиссёр: ведёт обзор к месту боя, а если боя нет — к самой большой армии
void RefBot::direct_camera() {
  if (Broodwar->getFrameCount() % 8 != 0) return;

  Position target = Positions::Unknown;
  int best = 0;

  for (Player player : Broodwar->getPlayers()) {
    if (player->isNeutral()) continue;
    for (Unit unit : player->getUnits()) {
      if (!unit->exists()) continue;
      if (unit->getType().isBuilding() || unit->getType().isWorker()) continue;
      Position pos = unit->getPosition();
      int enemies = 0;
      for (Player other : Broodwar->getPlayers()) {
        if (other == player || other->isNeutral()) continue;
        for (Unit foe : other->getUnits()) {
          if (!foe->exists()) continue;
          if (foe->getType().isBuilding()) continue;
          if (foe->getDistance(pos) < 500) ++enemies;
        }
      }
      if (enemies > best) {
        best = enemies;
        target = pos;
      }
    }
  }

  if (best == 0) {
    // Боя нет: показываем самую большую армию
    int biggest = 0;
    for (Player player : Broodwar->getPlayers()) {
      if (player->isNeutral()) continue;
      int sx = 0, sy = 0, count = 0;
      for (Unit unit : player->getUnits()) {
        if (!unit->exists()) continue;
        if (unit->getType().isBuilding() || unit->getType().isWorker()) continue;
        sx += unit->getPosition().x;
        sy += unit->getPosition().y;
        ++count;
      }
      if (count > biggest && count > 0) {
        biggest = count;
        target = Position(sx / count, sy / count);
      }
    }
  }

  if (!target.isValid()) {
    // Нет армий — показываем свою стартовую базу, иначе камера стоит в пустоте
    TilePosition start = Broodwar->self()->getStartLocation();
    target = Position(start.x * 32 + 320, start.y * 32 + 240);
  }

  // Размер игрового экрана 640x480 (окно W-MODE)
  const int sw = 640;
  const int sh = 480;
  int x = target.x - sw / 2;
  int y = target.y - sh / 2;
  if (x < 0) x = 0;
  if (y < 0) y = 0;
  Broodwar->setScreenPosition(x, y);
}

void RefBot::onEnd(bool isWinner) {
  Broodwar->sendText(isWinner ? "Арбитр: конец, победа" : "Арбитр: конец, поражение");

  std::ofstream out("bwapi-data/results/ref_result.txt", std::ios::trunc);
  if (!out) return;

  out << "frame=" << Broodwar->getFrameCount() << "\n"
      << "map=" << Broodwar->mapFileName() << "\n";

  for (Player player : Broodwar->getPlayers()) {
    if (player->isNeutral()) continue;

    int workers = 0, army = 0, buildings = 0;
    for (Unit unit : player->getUnits()) {
      if (!unit->exists()) continue;
      if (unit->getType().isWorker()) {
        ++workers;
      } else if (unit->getType().isBuilding()) {
        ++buildings;
      } else {
        ++army;
      }
    }

    out << "player=" << player->getName()
        << " workers=" << workers
        << " army=" << army
        << " buildings=" << buildings
        << " minerals=" << player->minerals()
        << "\n";
  }
}

void RefBot::write_state(const char* file) {
  std::string path = std::string("bwapi-data/results/") + file;
  std::ofstream out(path.c_str(), std::ios::trunc);
  if (!out) return;

  out << "frame=" << Broodwar->getFrameCount() << "\n"
      << "map=" << Broodwar->mapFileName() << "\n";

  for (Player player : Broodwar->getPlayers()) {
    if (player->isNeutral()) continue;

    int workers = 0, army = 0, buildings = 0;
    for (Unit unit : player->getUnits()) {
      if (!unit->exists()) continue;
      if (unit->getType().isWorker()) {
        ++workers;
      } else if (unit->getType().isBuilding()) {
        ++buildings;
      } else {
        ++army;
      }
    }

    out << "player=" << player->getName()
        << " workers=" << workers
        << " army=" << army
        << " buildings=" << buildings
        << " minerals=" << player->minerals()
        << " supply=" << player->supplyUsed() << "/" << player->supplyTotal()
        << " start=" << player->getStartLocation().x << "," << player->getStartLocation().y
        << "\n";
  }
}







