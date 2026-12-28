#pragma once

#include <BWAPI.h>

/** Арена: бот за зергов.
 *  Экономика: дроны, пул; армия: зерглинги; атака по базе врага.
 */
class ZergBot : public BWAPI::AIModule {
 public:
  void onStart() override;
  void onEnd(bool isWinner) override;
  void onFrame() override;

 private:
  void gather_idle_drones();
  void handle_economy();
  void handle_army();
  void write_status();
  bool try_build(BWAPI::UnitType type);

  int last_attack_frame_ = 0;
};
