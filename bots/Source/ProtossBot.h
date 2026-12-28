#pragma once

#include <BWAPI.h>

/** Арена: бот за протоссов.
 *  Экономика: пробы, пилоны, врата; армия: зилоты; атака по базе врага.
 */
class ProtossBot : public BWAPI::AIModule {
 public:
  void onStart() override;
  void onEnd(bool isWinner) override;
  void onFrame() override;

 private:
  void gather_idle_probes();
  void handle_economy();
  void handle_army();
  void write_status();
  bool try_build(BWAPI::UnitType type);
  bool try_build_on_geyser(BWAPI::UnitType type);

  int last_attack_frame_ = 0;
};

