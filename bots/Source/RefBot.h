#pragma once

#include <BWAPI.h>

/** Арена: арбитр-наблюдатель.
 *  Видит всю карту (Flag::CompleteMapInformation), не воюет и не строит,
 *  пишет протокол матча: кто сколько имеет, кто выиграл.
 */
class RefBot : public BWAPI::AIModule {
 public:
  void onStart() override;
  void onEnd(bool isWinner) override;
  void onFrame() override;

 private:
  void write_state(const char* file);
  void direct_camera();
  void share_vision();
};


