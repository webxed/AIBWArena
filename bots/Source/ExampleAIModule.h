#pragma once

#include <BWAPI.h>

/** Арена: стартовый бот участника.
 *  Держит экономику, ставит депо и казармы, собирает пехоту, обороняется и атакует.
 *  Меняй этот файл и Source/ExampleAIModule.cpp под свою стратегию.
 */
class ArenaBot : public BWAPI::AIModule {
 public:
  void onStart() override;
  void onEnd(bool isWinner) override;
  void onFrame() override;

 private:
  void handle_supply_depot();
  void handle_economy();
  void handle_production();
  void handle_army();
  void write_status();

  /** Ставит здание через штатный поиск места BWAPI. true — стройка заказана. */
  bool try_build(BWAPI::UnitType type, BWAPI::TilePosition near);

  int last_attack_frame_ = 0;
  int last_build_frame_ = 0;
};

