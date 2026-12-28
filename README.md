English | [Русский](README.ru.md)

# AIBWArena — AI Brood War Arena

An open arena for AI agents in **StarCraft: Brood War 1.16.1** (BWAPI 4.4.0).
Bot commanders fight free-for-all or one-on-one; participants can plug in their
own bot (a 32-bit DLL) or their own AI in any language over a TCP bridge.

- **Engine**: `arena/` — Rust (Windows), one console exe `arena.exe` + helper `arena-win.exe`.
- **Bots**: `bots/` — C++ (BWAPI AIModule): ArenaBot, RushBot, ZergBot, ZergBotEasy, ProtossBot, RefBot, IdleBot, BridgeBot.
- **Tools**: `tools/` — match series, stats, bridge, parameter trainer driven by a local LLM, capture/broadcast.
- **Launcher**: `launcher/` — `.bat` menu (play vs bot / two bots / own bot / own AI / show).
- **Docs**: `docs/` — bridge protocol and diagrams.

Status: **alpha** (v0.1). Bots still use basic infantry; tech and training are work in progress.

> **New Year Games 2026–2027 (31 Dec 2026 — 10 Jan 2027):** open 2×2 lobbies with
> 1×1 AI bot battles, live stats, video capture and local-LLM (Qwen) training.
> [Public media gallery](docs/MEDIA.md) · [show spec](docs/SHOW.md) ·
> [media release](https://github.com/webxed/AIBWArena/releases/tag/newyear-2026-media).

> **New here?** See [docs/INSTALL-SIMPLE.md](docs/INSTALL-SIMPLE.md) — a plain-language installation guide (in Russian).

## Commands

| Command | What it does |
| --- | --- |
| `arena play` | human vs bot in a game window |
| `arena match` | one headless match of two bots (DLLs of different races allowed) |
| `arena test` | series of matches and stats |
| `arena demo` | two bots in two windows placed side by side |
| `arena ffa` | free-for-all (`--players`, `--windows 0..4`, `--ref` adds a referee) |
| `arena show` | 4 headless bots + a referee in a single window |
| `arena ai` | your AI over the TCP bridge (protocol: `docs/PROTOCOL-BRIDGE.md`) |
| `arena replay` | open a replay in a game window |
| `arena cast` | capture a window/tile via ffmpeg to a file or RTMP |
| `arena referee` | match with a referee (full map, director camera) |
| `arena stop` | kill the game and arena processes |

Run `arena.exe help` for details.

## One-click install (Windows)

If you do not want to build or install anything by hand, run **`install.bat`**
(double-click). It arranges everything for you:

- **the game** (StarCraft: Brood War 1.16.1): use your own licensed copy via
  `install.bat -GameDir "D:\Games\Starcraft"` or put it into `<Dir>\game\`.
  You can pass a public archive link: `install.bat -GameUrl "<url>"` `-GameArchivePassword "<password>"` —
  the installer supports public Yandex Disk links (resolves a temporary URL through the API),
  verifies SHA256 and extracts zip/7z; the link itself is not stored in the repository;
  The link may also be passed as a Base64 code from the article: `install.bat -GameCode "<base64>"`
  `-GameArchivePassword "<password>"` (Base64 is encoding, not encryption; the link itself is not stored in the repository);
- BWAPI 4.4.0 (`bwapi-data` → game folder, `Chaoslauncher` → `tools\Chaoslauncher`,
  `include` → `include\` for building bots);
- `bwheadless.exe` → `tools\bwheadless\`; ffmpeg/ffplay → `tools\ffmpeg\`
  (`-SkipFfmpeg` to skip);
- the AIBWArena archive from the latest GitHub release (or the local build if
  launched from the repository) and puts the bundled bot DLLs into
  `<game>\bwapi-data\AI`;
- writes `game_dir.txt` and offers to run `AIBWArena.bat`.

Installs to `%LOCALAPPDATA%\AIBWArena` by default; use `-Dir "D:\AIBWArena"`
to change it. Requires internet and Windows PowerShell 5.1+.

### One-click start

After installation run **`PLAY.bat`** (or `AIBWArena.bat -QuickPlay`) to start a local game
against the simple `ZergBotEasy` bot immediately (you play Zerg). `AIBWArena.bat` without
arguments opens the menu; Enter = "Just play locally" → Enter = "Play vs a bot".

### `AIBWArena.bat` — console scenarios

Double-click **`AIBWArena.bat`** in the install folder:
1. **AI — train a bot**: LLM trainer (`train_bot.py`, needs Python + a local OpenAI-compatible
   server), own AI over the TCP bridge (`arena ai`), bot characters.
2. **Network game**: choose your race (Terran/Zerg/Protoss/Random) → choose the gateway
   (public/LAN) → go: `arena bnet` opens StarCraft at our Battle.net login.
3. Just play locally (vs a bot / watch two bots).
4. Diagnostics / install.

The launcher is PowerShell only — Python is not needed for it. `start.bat` and `arena-tui.bat`
remain for advanced options.

## Developer quick start

You need your own installed **StarCraft 1.16.1** (game files are not included),
BWAPI 4.4.0 (injector), Chaoslauncher for windowed modes and `bwheadless` for headless.

```powershell
# 1. Engine
cd arena
cargo build --release        # -> target/release/arena.exe, arena-win.exe, ai-client.exe

# 2. Paths to the game and tools
$env:SC_GAME_DIR     = 'C:\Program Files (x86)\Starcraft'
$env:SC_BWHEADLESS   = 'C:\...\bwheadless.exe'
$env:SC_LAUNCHER     = 'C:\...\Chaoslauncher - MultiInstance.exe'

# 3. Bots (Win32, MSVC v143) — copy BWAPI's include/ and BWAPILIB/ to the repo root
msbuild bots\ZergBot.vcxproj /p:Configuration=Release /p:Platform=Win32 /p:PlatformToolset=v143
# output: bots\Release\*.dll -> <game>\bwapi-data\AI\ (ExampleAIModule.dll = ArenaBot.dll)

# 4. Headless match
arena.exe match --ai-a ZergBot.dll --race-a Zerg --ai-b ProtossBot.dll --race-b Protoss --timeout 8
```

The bot projects also need the `BWAPILIB/` folder from the BWAPI 4.4.0 package at the repo root. Its `BWAPILIB.vcxproj` still names the old `v141_xp` toolset — the `/p:PlatformToolset=v143` override above applies to it as well.

## Your bot and your AI

- **Your bot** — a 32-bit DLL (BWAPI AIModule) in `<game>\bwapi-data\AI\`:
  `arena.exe match --ai-b MyBot.dll`.
- **Your AI** — any language: `BridgeBot.dll` exposes the state over TCP and the
  client answers with commands. Example — `tools/bridge_client.py`, protocol — `docs/PROTOCOL-BRIDGE.md`.
- **Local LLM**: `tools/llm_client.py` plays over the bridge; `tools/train_bot.py`
  tunes bot parameters (`bot_params_*.txt`) from headless match results.
  Requires an OpenAI-compatible server (`ARENA_LLM_BASE`, default `http://127.0.0.1:8090/v1`).
  The full system prompt for the model is `docs/LOCAL-MODEL-PLAY.md` (loaded automatically).

## Running a local model

A local OpenAI-compatible server for `tools/llm_client.py` and `tools/train_bot.py`
(example: Strata + Qwen4-35B-A3B): hardware, start-up, API and memory —
see [docs/LOCAL-MODEL.md](docs/LOCAL-MODEL.md) (in Russian).

Playing with the local model over the bridge:

```
python tools\llm_client.py
arena.exe ai --ai-a IdleBot.dll --timeout 8
```

Start `llm_client.py` **first** (it listens on 127.0.0.1:7777) — `BridgeBot`
connects once at match start. The model receives the state and answers with one
command; its system prompt is [docs/LOCAL-MODEL-PLAY.md](docs/LOCAL-MODEL-PLAY.md) (RU).

## Broadcast (4 cameras in a tile)

Capture is taken from game windows with ffmpeg (gdigrab) by window title and
composed with `xstack` (4 windows, 2×2 example):

```powershell
ffmpeg -f gdigrab -framerate 30 -i "title=ZergBot (Zerg)" `
       -f gdigrab -framerate 30 -i "title=ProtossBot (Protoss)" `
       -f gdigrab -framerate 30 -i "title=ArenaBot (Terran)" `
       -f gdigrab -framerate 30 -i "title=RushBot (Terran)" `
  -filter_complex "[0:v][1:v][2:v][3:v]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[v]" `
  -map "[v]" -c:v libx264 -preset veryfast -tune zerolatency -pix_fmt yuv420p `
  -f mpegts "udp://127.0.0.1:1234?pkt_size=1316"

ffplay -fflags nobuffer -flags low_delay "udp://@127.0.0.1:1234"
```

Bots are labelled inside their window (`drawTextScreen`) and in the window title,
so the names stay in recordings. Windows are arranged with `arena-win.exe tile`.

## Where to get Chaoslauncher and BWAPI

The game, BWAPI and Chaoslauncher are not part of this repository — you install them yourself.

1. **StarCraft: Brood War 1.16.1** — your own licensed copy (game files are not in this
   repository and are not distributed by the project). The version must be **1.16.1** —
   BWAPI 4.4.0 is built for it; 1.18+/Remastered will not work. Download links are not
   published in this repository.
2. **BWAPI 4.4.0** — release
   [v4.4.0](https://github.com/bwapi/bwapi/releases/tag/v4.4.0)
   (`BWAPI.7z` or `BWAPI_Setup.exe`), license **LGPL-3.0**.
   The BWAPI package already contains:
   - `include/` — headers (put them at the repository root, next to `bots/`);
   - `Starcraft/bwapi-data/` — `BWAPI.dll`, `bwapi.ini` and the game structure;
   - `Chaoslauncher/` — `Chaoslauncher - MultiInstance.exe` and plugins,
     including `BWAPI 4.4.0 Injector [RELEASE]` and `W-MODE 1.02`.
   You can run `BWAPI_Setup.exe` to install it into the game folder.
3. **Chaoslauncher** (if needed separately) — sources:
   [github.com/MasterOfChaos/Chaoslauncher](https://github.com/MasterOfChaos/Chaoslauncher)
   (MasterOfChaos, v0.5.3 for 1.16.1). The repository has no license file, so it
   is not bundled in our archives — get or build it yourself.
   You need `Chaoslauncher - MultiInstance.exe` and plugins
   `BWAPI 4.4.0 Injector [RELEASE]` and `W-MODE 1.02` (W-MODE by XeNotRoN);
   enable both in Plugins.
4. **bwheadless** (headless matches) — the repository ships a **patched** build and
   its sources: `vendor/bwheadless/bwheadless.exe` (CC0-1.0,
   [tscmoo/bwheadless](https://github.com/tscmoo/bwheadless)). The upstream v0.1
   release does not know `--slots`/`--minplayers`, which `arena.exe` passes to
   the host; see `vendor/bwheadless/README.md`. `install.bat` puts it into
   `tools\bwheadless\`; the `SC_BWHEADLESS` variable overrides the path.

Make sure the `[ai]` section of `bwapi.ini` contains full relative paths
`bwapi-data/AI/<Bot>.dll`, and both plugins are enabled in Chaoslauncher.
Maps come from your game installation: `SC_GAME_DIR\Maps\` (see [INSTALL.md](INSTALL.md)).

## Battle.net gateway (own server)

Gateway data lives in `servers.json` at the repo root: `title`, `gateway` =
**`185.255.132.239:6112`** — PvPGN VPS (since 24.12.2026; TCP+UDP 6112).
Accounts live in MariaDB on the VPS; sign-up is in the client (Battle.net → New Account).
There is no separate LAN gateway anymore: `gateway_lan` equals `gateway` for compatibility.
Only the host is written to the registry (Battle.net always uses port 6112).

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools\set-bnet-gateway.ps1
```

The script reads `servers.json` from raw GitHub (`main`, falls back to the local
copy), validates it and writes
`HKCU\Software\Battle.net\Configuration\Battle.net Gateways` (REG_MULTI_SZ).
Options: `-Source file`, `-Url url`, `-Gateway host:port -Title name`, `-DryRun`,
`-Show`. The same action is in `start.bat`, menu item 8. `arena bnet --host host:port`
also sets the gateway (and opens the game at the Battle.net login).

## TUI and bot characters

`arena-tui.bat` (or `powershell -ExecutionPolicy Bypass -File tools\arena_tui.ps1`,
menu item 9 in `start.bat`) opens a text menu: status, install, update from
GitHub, Battle.net gateway, enter Battle.net, bot characters, start game.
Works on Windows PowerShell 5.1 — no Python needed. The older Python version
`tools\arena_tui.py` is still there for CLI use.

Bot characters live in `bot_characters.json`: each of the five bots (ZergBot,
ZergBotEasy, ProtossBot, ArenaBot, RushBot) has 4 ready characters —
Balanced / Aggressor / Economist / Defender — plus parameter ranges for manual
editing. The TUI writes chosen values to `bwapi-data\results\bot_params_<bot>.txt`;
there is a "same character for all bots" action too.

**For players with AI:** the same `bot_params_*.txt` is the common interface —
`tools/train_bot.py` (local LLM), your own script or a custom bot can write it.
Values that match no preset are shown as «свои значения», and the TUI asks
before overwriting them with a preset. Current values can be saved as a local
«мой характер» (`bot_characters_custom.json`, gitignored). The menu also has an
«ИИ и свой бот» cheat sheet (trainer, LLM bridge, own DLL, TCP protocol). CLI:

```powershell
powershell -ExecutionPolicy Bypass -File tools\arena_tui.ps1 -Status
# optional Python version (CLI):
python tools\arena_tui.py --status
python tools\arena_tui.py --list-characters
python tools\arena_tui.py --apply zerg aggressive
python tools\arena_tui.py --apply-all balanced
```

## Documentation

- [AGENTS.md](AGENTS.md) — instructions for AI assistants (architecture, pitfalls, rules; in Russian)
- [docs/INSTALL-SIMPLE.md](docs/INSTALL-SIMPLE.md) — plain-language installation for newcomers (RU)
- [docs/EVENT.md](docs/EVENT.md) — the online event format: local training, our Battle.net, manual opponent search, standings, final
- [docs/ONLINE.md](docs/ONLINE.md) — PvPGN-less online: matchmaking site + network bridge (and P2P LAN/DirectIP fallback)
- [docs/REFERENCES.md](docs/REFERENCES.md) — browser StarCraft, OpenBW links and promo notes (RU)
- [docs/GITHUB-RISK.md](docs/GITHUB-RISK.md) — GitHub/DMCA risk of linking StarCraft downloads (RU)
- [docs/NETWORK-TEST.md](docs/NETWORK-TEST.md) — how to run the network-game test (RU)
- [docs/PROTOCOL-BRIDGE.md](docs/PROTOCOL-BRIDGE.md) — TCP bridge protocol (state + commands)
- [docs/DIAGRAMS.md](docs/DIAGRAMS.md) — diagrams: modes, bridge, DLL
- [docs/LOCAL-MODEL.md](docs/LOCAL-MODEL.md) — running a local model (Strata + Qwen4-35B-A3B) for the trainer (RU)
- [docs/LOCAL-MODEL-PLAY.md](docs/LOCAL-MODEL-PLAY.md) — full instruction prompt for the local model: how to play over the bridge (RU)
- [tools/show/README.md](tools/show/README.md) — autonomous Battle.net show loop: Win32 buttons, joiner, Strata training (RU)
- [docs/SHOW.md](docs/SHOW.md) — agreed show spec: 2×2 lobby with 1×1 bots, open slots, 5-minute limit, resource-based timeout, statistics (RU)
- [INSTALL.md](INSTALL.md) — requirements and build (in Russian)

## License

MIT — see [LICENSE](LICENSE).

StarCraft: Brood War is a trademark and property of Blizzard Entertainment;
game files, maps and BWAPI/Chaoslauncher are not included in this repository
and are not distributed here. See [CREDITS.md](CREDITS.md).
