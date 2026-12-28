#pragma once

#include <BWAPI.h>

/** Арена: раш-бот. Второй эталон для проверки сетки.
 *  Играет грубо и быстро: мало рабочих, ранняя казарма, атака с трёх морпехов.
 */
class RushBot : public BWAPI::AIModule {
 public:
  void onStart() override;
  void onEnd(bool isWinner) override;
  void onFrame() override;

 private:
  void handle_economy();
  void handle_supply_depot();
  void handle_production();
  void handle_army();
  void write_status();

  bool try_build(BWAPI::UnitType type, BWAPI::TilePosition near);

  int last_attack_frame_ = 0;
  int last_build_frame_ = 0;
};

