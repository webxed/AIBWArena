#include "IdleBot.h"

#include <fstream>

using namespace BWAPI;

void IdleBot::onStart() {
  Broodwar->sendText("Arena: human client (no AI)");
  std::ofstream out("bwapi-data/results/idle_start.txt", std::ios::trunc);
  if (out) {
    out << "map=" << Broodwar->mapFileName() << "\n"
        << "player=" << Broodwar->self()->getName() << "\n";
  }
}

void IdleBot::onFrame() {
  // Ничего не делает: за человека играет человек.
}

void IdleBot::onEnd(bool isWinner) {
  (void)isWinner;
}
