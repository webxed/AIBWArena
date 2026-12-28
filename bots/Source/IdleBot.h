#pragma once

#include <BWAPI.h>

/** Арена: пустой модуль для клиента человека.
 *  Загружается первым в списке `ai`, чтобы клиент человека не получил
 *  бота-соперника и не показывал ошибку загрузки модуля.
 */
class IdleBot : public BWAPI::AIModule {
 public:
  void onStart() override;
  void onEnd(bool isWinner) override;
  void onFrame() override;
};
