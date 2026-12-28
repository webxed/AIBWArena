#pragma once

#include <BWAPI.h>

/** Арена: мост к внешнему ИИ.
 *
 *  Бот сам ничего не решает: раз в N кадров отдаёт состояние по TCP
 *  и применяет команды, которые присылает внешний клиент.
 *  Порт берётся из переменной окружения ARENA_BRIDGE_PORT (по умолчанию 7777).
 */
class BridgeBot : public BWAPI::AIModule {
 public:
  void onStart() override;
  void onEnd(bool isWinner) override;
  void onFrame() override;

 private:
  void connect_to_bridge();
  void send_state();
  void read_commands();
  void apply_command(const std::string& line);
};
