#include <BWAPI.h>
#include <Windows.h>

#if defined(ARENA_ZERG_EASY)
#include "ZergBot.h"
#elif defined(ARENA_ZERG)
#include "ZergBot.h"
#elif defined(ARENA_PROTOSS)
#include "ProtossBot.h"
#elif defined(ARENA_BRIDGE)
#include "BridgeBot.h"
#elif defined(ARENA_RUSH)
#include "RushBot.h"
#elif defined(ARENA_IDLE)
#include "IdleBot.h"
#elif defined(ARENA_REF)
#include "RefBot.h"
#else
#include "ExampleAIModule.h"
#endif

extern "C" __declspec(dllexport) void gameInit(BWAPI::Game* game) {
  BWAPI::BroodwarPtr = game;
}

BOOL APIENTRY DllMain(HANDLE hModule, DWORD ul_reason_for_call, LPVOID lpReserved) {
  (void)hModule;
  (void)lpReserved;
  switch (ul_reason_for_call) {
    case DLL_PROCESS_ATTACH:
      break;
    case DLL_PROCESS_DETACH:
      break;
  }
  return TRUE;
}

extern "C" __declspec(dllexport) BWAPI::AIModule* newAIModule() {
#if defined(ARENA_ZERG_EASY) || defined(ARENA_ZERG)
  return new ZergBot();
#elif defined(ARENA_PROTOSS)
  return new ProtossBot();
#elif defined(ARENA_BRIDGE)
  return new BridgeBot();
#elif defined(ARENA_RUSH)
  return new RushBot();
#elif defined(ARENA_IDLE)
  return new IdleBot();
#elif defined(ARENA_REF)
  return new RefBot();
#else
  return new ArenaBot();
#endif
}
