"""Win32-автоматика Battle.net-клиента AIBWArena: кнопки, поля, окна, вход.

Использует только stdlib (ctypes). Управляет окнами StarCraft по PID,
поэтому не зависит от фокуса и может вести сразу два клиента.
"""
import ctypes
import ctypes.wintypes as wt
import csv
import io
import os
import subprocess
import time
import winreg
from pathlib import Path

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [EnumWindowsProc, wt.LPARAM]
user32.EnumWindows.restype = wt.BOOL
user32.EnumChildWindows.argtypes = [wt.HWND, EnumWindowsProc, wt.LPARAM]
user32.EnumChildWindows.restype = wt.BOOL
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.SendMessageW.restype = wt.LPARAM
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.PostMessageW.restype = wt.BOOL
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.IsIconic.argtypes = [wt.HWND]
user32.BringWindowToTop.argtypes = [wt.HWND]
user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.MoveWindow.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.BOOL]
user32.GetForegroundWindow.restype = wt.HWND
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
kernel32.GetCurrentThreadId.restype = wt.DWORD


def _text(hwnd, fn, size=512):
    buf = ctypes.create_unicode_buffer(size)
    fn(hwnd, buf, size)
    return buf.value


def get_class(hwnd):
    return _text(hwnd, user32.GetClassNameW, 256)


def get_text(hwnd):
    return _text(hwnd, user32.GetWindowTextW, 512)


def get_rect(hwnd):
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right - r.left, r.bottom - r.top)


def norm(text):
    return (text or "").replace("&", "").replace(" ", "").strip(" :").lower()


def make_node(hwnd, pid, top):
    x, y, w, h = get_rect(hwnd)
    return {
        "hwnd": hwnd,
        "pid": pid,
        "cls": get_class(hwnd),
        "text": get_text(hwnd),
        "rect": (x, y, w, h),
        "visible": bool(user32.IsWindowVisible(hwnd)),
        "top": top,
        "kids": [],
    }


def window_pids(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def windows(pid=None, children=True):
    """Все top-level окна (опционально только pid) с дочерними контролами."""
    result = []

    def cb(hwnd, lparam):
        p = window_pids(hwnd)
        if pid is not None and p != pid:
            return True
        node = make_node(hwnd, p, True)
        if children:
            def kb(child, lp):
                node["kids"].append(make_node(child, p, False))
                return True
            user32.EnumChildWindows(hwnd, EnumWindowsProc(kb), 0)
        result.append(node)
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return result


def find_buttons(pid=None, text=None, cls_suffix="Button"):
    want = norm(text) if text is not None else None
    found = []
    for top in windows(pid):
        for k in top["kids"]:
            if not k["cls"].endswith(cls_suffix):
                continue
            if want is not None and norm(k["text"]) != want:
                continue
            found.append((top, k))
    return found


def press_button(pid, text, timeout=0.0):
    """Нажать кнопку по её тексту через BM_CLICK. Не зависит от фокуса."""
    deadline = time.time() + timeout
    while True:
        for top, k in find_buttons(pid, text):
            if top["visible"] and k["visible"]:
                user32.PostMessageW(k["hwnd"], 0x00F5, 0, 0)
                return k["hwnd"]
        if time.time() >= deadline:
            return None
        time.sleep(0.2)


def set_text(hwnd, text):
    buf = ctypes.create_unicode_buffer(text or "")
    return user32.SendMessageW(hwnd, 0x000C, 0, ctypes.cast(buf, ctypes.c_void_p).value or 0)


def starcraft_pids():
    out = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq StarCraft.exe", "/FO", "CSV", "/NH"],
        capture_output=True, text=True, errors="replace",
    ).stdout
    pids = set()
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith('"'):
            continue
        row = next(csv.reader(io.StringIO(line)))
        if len(row) >= 2 and row[0].lower() == "starcraft.exe":
            try:
                pids.add(int(row[1]))
            except ValueError:
                pass
    return pids


def image_path(pid):
    """Полный путь исполняемого файла процесса (через QueryFullProcessImageNameW)."""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel32.OpenProcess.restype = wt.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
    kernel32.QueryFullProcessImageNameW.restype = wt.BOOL
    kernel32.CloseHandle.argtypes = [wt.HANDLE]
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return None
        return buf.value
    finally:
        kernel32.CloseHandle(handle)


def game_window(pid):
    for w in windows(pid, children=False):
        if w["cls"] == "SWarClass":
            return w
    return None


def focus_game(pid):
    w = game_window(pid)
    if not w:
        return False
    h = w["hwnd"]
    if user32.IsIconic(h):
        user32.ShowWindow(h, 9)
    user32.ShowWindow(h, 5)
    user32.SetWindowPos(h, wt.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
    user32.SetWindowPos(h, wt.HWND(-2), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
    user32.BringWindowToTop(h)
    tid = user32.GetWindowThreadProcessId(h, None)
    cur = kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(cur, tid, True)
    user32.SetForegroundWindow(h)
    user32.AttachThreadInput(cur, tid, False)
    return windows_foreground() == h


def windows_foreground():
    return user32.GetForegroundWindow()


def move_game(pid, x, y, w=650, h=517):
    g = game_window(pid)
    if g:
        user32.MoveWindow(g["hwnd"], x, y, w, h, True)
        return True
    return False


def wait_for(desc, fn, timeout, interval=0.3):
    deadline = time.time() + timeout
    while True:
        value = fn()
        if value:
            return value
        if time.time() >= deadline:
            raise TimeoutError(desc)
        time.sleep(interval)


def find_login(pid):
    for top in windows(pid):
        if not top["visible"]:
            continue
        kids = top["kids"]
        edits = [k for k in kids if k["cls"] == "Edit" and k["visible"]]
        buttons = {norm(k["text"]): k for k in kids if k["cls"].endswith("Button")}
        if len(edits) >= 2 and (
            "newaccount" in buttons or "changepassword" in buttons or "recoverpassword" in buttons
        ):
            return top, edits, buttons
    return None


def do_login(pid, user, password, timeout=45):
    """Дождаться окна Battle.net Login, заполнить имя/пароль, нажать Ok."""
    def check():
        found = find_login(pid)
        return found
    top, edits, buttons = wait_for(f"login dialog pid={pid}", check, timeout)
    set_text(edits[0]["hwnd"], user)
    set_text(edits[1]["hwnd"], password)
    time.sleep(0.25)
    ok = None
    for k in top["kids"]:
        if k["cls"].endswith("Button") and norm(k["text"]) == "ok":
            ok = k
            break
    if not ok:
        raise RuntimeError("login: OK button not found")
    user32.PostMessageW(ok["hwnd"], 0x00F5, 0, 0)
    return True


def chat_dialog(pid):
    for top in windows(pid):
        if not top["visible"]:
            continue
        names = {norm(k["text"]) for k in top["kids"] if k["cls"].endswith("Button")}
        if "create" in names and "join" in names:
            return top
    return None


def wait_chat(pid, timeout=45):
    return wait_for(f"Battle.net channel pid={pid}", lambda: chat_dialog(pid), timeout)


def create_game_dialog(pid):
    for top in windows(pid):
        if not top["visible"]:
            continue
        kids = top["kids"]
        names = {norm(k["text"]) for k in kids if k["cls"].endswith("Button")}
        statics = {norm(k["text"]) for k in kids if k["cls"] in ("SDlgStatic", "Static")}
        edits = [k for k in kids if k["cls"] == "Edit" and k["visible"]]
        if "ok" in names and "cancel" in names and edits and ("gamename" in statics or "creategame" in statics):
            return top, edits
    return None


def lb_count(hwnd):
    return user32.SendMessageW(hwnd, 0x018B, 0, 0)


def lb_text(hwnd, index):
    buf = ctypes.create_unicode_buffer(512)
    user32.SendMessageW(hwnd, 0x0189, index, ctypes.cast(buf, ctypes.c_void_p).value or 0)
    return buf.value


def lb_item_height(hwnd, index=0):
    height = user32.SendMessageW(hwnd, 0x01A1, index, 0)
    return height if height > 0 else 16


def select_combo_item(pid, top, want):
    """Выбрать пункт StormCombobox в диалоге Create Game мышью.

    CB_SETCURSEL у Storm-комбо не обновляет связанный ComboStaticEdit,
    поэтому открываем список кликом и кликаем по строке списка.
    """
    want_norm = norm(want)
    target = None
    for k in top["kids"]:
        if k["cls"] != "ListBox":
            continue
        count = lb_count(k["hwnd"])
        for i in range(min(count, 50)):
            if norm(lb_text(k["hwnd"], i)) == want_norm:
                target = k
                break
        if target:
            break
    if not target:
        return False
    combo = None
    for k in top["kids"]:
        if k["cls"] == "StormCombobox" and k["visible"]:
            combo = k
        if k is target:
            break
    if not combo:
        return False
    cx, cy, cw, ch = combo["rect"]
    g = game_window(pid)
    point = wt.POINT(cx + cw // 2, cy + ch // 2)
    user32.ScreenToClient(g["hwnd"], ctypes.byref(point))
    click_client(pid, point.x, point.y)
    time.sleep(0.8)
    found = create_game_dialog(pid)
    top2 = found[0] if found else top
    lb2 = None
    idx2 = None
    for k in top2["kids"]:
        if k["cls"] == "ListBox" and k["visible"]:
            count = lb_count(k["hwnd"])
            for i in range(min(count, 50)):
                if norm(lb_text(k["hwnd"], i)) == want_norm:
                    lb2, idx2 = k, i
                    break
        if lb2:
            break
    if not lb2:
        return False
    lx, ly, lw, lh = lb2["rect"]
    item_h = lb_item_height(lb2["hwnd"], idx2)
    point = wt.POINT(lx + lw // 2, ly + item_h // 2 + idx2 * item_h)
    user32.ScreenToClient(g["hwnd"], ctypes.byref(point))
    click_client(pid, point.x, point.y)
    time.sleep(0.7)
    found3 = create_game_dialog(pid)
    if not found3:
        return False
    return any(
        k["cls"] == "ComboStaticEdit" and k["visible"] and norm(k["text"]) == want_norm
        for k in found3[0]["kids"]
    )


GAME_SPEEDS = ("Slowest", "Slower", "Slow", "Normal", "Fast", "Faster", "Fastest")


def game_speed_label(top):
    wanted = {norm(s) for s in GAME_SPEEDS}
    for k in top["kids"]:
        if k["cls"] == "SDlgStatic" and k["visible"] and norm(k["text"]) in wanted:
            return k
    return None


def set_game_speed(pid, want="Fastest", top=None):
    """Двигает StormSlider в диалоге Create Game и проверяет подпись скорости."""
    if top is None:
        found = create_game_dialog(pid)
        if not found:
            return False
        top = found[0]
    label = game_speed_label(top)
    if label is not None and norm(label["text"]) == norm(want):
        return True
    if norm(want) != norm("Fastest"):
        return False
    slider = next((k for k in top["kids"] if k["cls"] == "StormSlider" and k["visible"]), None)
    g = game_window(pid)
    if not slider or not g:
        return False
    sx, sy, sw, sh = slider["rect"]  # экранные координаты
    cy = sy + sh // 2
    start = wt.POINT(sx + sw // 2, cy)
    end = wt.POINT(sx + sw - 4, cy)
    user32.ScreenToClient(g["hwnd"], ctypes.byref(start))
    user32.ScreenToClient(g["hwnd"], ctypes.byref(end))
    click_client(pid, start.x, start.y)
    time.sleep(0.3)
    user32.SetCursorPos(sx + sw // 2, cy)
    time.sleep(0.2)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.3)
    for frac in (0.35, 0.65, 0.85, 1.0):
        user32.SetCursorPos(int(sx + sw // 2 + (sw // 2 - 4) * frac), cy)
        time.sleep(0.2)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.8)
    found = create_game_dialog(pid)
    label = game_speed_label(found[0]) if found else None
    return bool(label and norm(label["text"]) == norm(want))


def _create_game_dialog_cancel(pid):
    found = create_game_dialog(pid)
    if not found:
        return
    cancel = next((k for k in found[0]["kids"]
                   if k["cls"].endswith("Button") and norm(k["text"]) == "cancel"), None)
    if cancel:
        user32.PostMessageW(cancel["hwnd"], 0x00F5, 0, 0)
        time.sleep(0.8)


def _create_game_once(pid, name, game_type="", game_speed="Fastest"):
    chat = wait_chat(pid)
    btn = None
    for k in chat["kids"]:
        if k["cls"].endswith("Button") and norm(k["text"]) == "create":
            btn = k
            break
    if not btn:
        return "Create button not found"
    user32.PostMessageW(btn["hwnd"], 0x00F5, 0, 0)
    top, edits = wait_for(f"Create Game dialog pid={pid}", lambda: create_game_dialog(pid), 15)
    if game_type:
        if not select_combo_item(pid, top, game_type):
            return f"не удалось выбрать Game Type {game_type!r}"
        time.sleep(0.3)
        top, edits = wait_for(f"Create Game dialog pid={pid}", lambda: create_game_dialog(pid), 15)
    if game_speed:
        if not set_game_speed(pid, game_speed, top):
            return f"не удалось выбрать Game Speed {game_speed!r}"
        top, edits = wait_for(f"Create Game dialog pid={pid}", lambda: create_game_dialog(pid), 15)
    set_text(edits[0]["hwnd"], name)
    time.sleep(0.3)
    ok = next((k for k in top["kids"] if k["cls"].endswith("Button") and norm(k["text"]) == "ok"), None)
    if not ok:
        return "OK not found"
    user32.PostMessageW(ok["hwnd"], 0x00F5, 0, 0)
    return None


def create_game(pid, name, game_type="", game_speed="Fastest", attempts=3):
    """Create Game с повторами: Storm-комбо иногда не открывается с первого клика."""
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            error = _create_game_once(pid, name, game_type, game_speed)
        except Exception as exc:  # noqa: BLE001
            error = repr(exc)
        if error is None:
            return True
        last_error = error
        print(f"[bnet] create_game попытка {attempt}/{attempts}: {error}", flush=True)
        _create_game_dialog_cancel(pid)
        time.sleep(1.2)
    raise RuntimeError(f"Create Game: {last_error}")


def join_game_dialog(pid):
    """Окно списка игр Battle.net (после нажатия &Join)."""
    for top in windows(pid):
        if not top["visible"]:
            continue
        kids = top["kids"]
        classes = {k["cls"] for k in kids}
        names = {norm(k["text"]) for k in kids if k["cls"].endswith("Button")}
        if "ok" in names and ("ListBox" in classes):
            if "creategame" in names or "join" in names or "cancel" in names:
                # не путать с Login/Create
                statics = {norm(k["text"]) for k in kids if k["cls"] in ("SDlgStatic", "Static")}
                if "gamename" not in statics and "creategame" not in statics:
                    return top
    return None


def click_join(pid):
    chat = wait_chat(pid)
    btn = next((k for k in chat["kids"] if k["cls"].endswith("Button") and norm(k["text"]) == "join"), None)
    if not btn:
        raise RuntimeError("Join button not found")
    user32.PostMessageW(btn["hwnd"], 0x00F5, 0, 0)
    return True


def join_dialog(pid):
    """Диалог Battle.net 'Join Game': Game name + Private game password."""
    for top in windows(pid):
        if not top["visible"]:
            continue
        kids = top["kids"]
        statics = {norm(k["text"]) for k in kids if k["cls"] in ("SDlgStatic", "Static")}
        names = {norm(k["text"]) for k in kids if k["cls"].endswith("Button")}
        edits = [k for k in kids if k["cls"] == "Edit" and k["visible"]]
        if "ok" in names and "cancel" in names and edits and (
            "gamename" in statics or "privategamepassword" in statics
        ):
            return top, edits
    return None


def submit_join(pid, game_name):
    top, edits = wait_for(f"Join Game dialog pid={pid}", lambda: join_dialog(pid), 15)
    set_text(edits[0]["hwnd"], game_name)
    time.sleep(0.25)
    ok = next((k for k in top["kids"] if k["cls"].endswith("Button") and norm(k["text"]) == "ok"), None)
    if not ok:
        raise RuntimeError("Join Game: OK not found")
    user32.PostMessageW(ok["hwnd"], 0x00F5, 0, 0)
    return True


user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.ScreenToClient.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.mouse_event.argtypes = [wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t]


def click_client(pid, x, y, ensure_foreground=True, tries=8):
    """Клик по координатам клиента окна StarCraft (для лобби, нарисованного в игре)."""
    g = game_window(pid)
    if not g:
        raise RuntimeError("game window not found")
    h = g["hwnd"]
    if ensure_foreground:
        ok = False
        for _ in range(tries):
            user32.ShowWindow(h, 5)
            user32.SetWindowPos(h, wt.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
            user32.SetWindowPos(h, wt.HWND(-2), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
            user32.BringWindowToTop(h)
            tid = user32.GetWindowThreadProcessId(h, None)
            cur = kernel32.GetCurrentThreadId()
            user32.AttachThreadInput(cur, tid, True)
            user32.SetForegroundWindow(h)
            user32.AttachThreadInput(cur, tid, False)
            time.sleep(0.25)
            fg = user32.GetForegroundWindow()
            if fg == h:
                ok = True
                break
            # фокус мог уйти на один из SDlgDialog этого же процесса — это тоже годится
            if fg and window_pids(fg) == pid:
                ok = True
                break
        if not ok:
            pass  # клик может сработать и без строгой проверки
    pt = wt.POINT(x, y)
    user32.ClientToScreen(h, ctypes.byref(pt))
    user32.SetCursorPos(pt.x, pt.y)
    time.sleep(0.15)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.08)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    return (pt.x, pt.y)


# ---------------------------------------------------------------------------
# Конфигурация Battle.net
# ---------------------------------------------------------------------------
GATEWAY = "185.255.132.239"
CHAOS = r"C:\Program Files (x86)\Chaoslauncher\Chaoslauncher - MultiInstance.exe"


def set_gateway(host=GATEWAY):
    subprocess.run(
        ["reg", "add", r"HKCU\Software\Battle.net\Configuration", "/v", "Battle.net Gateways",
         "/t", "REG_MULTI_SZ", "/d", f"1001\\001\\0{host}\\01\\0AIBWArena", "/f"],
        check=True, capture_output=True,
    )
    # плагины Chaoslauncher: BWAPI + оконный режим
    for name in ("BWAPI 4.4.0 Injector [RELEASE]", "W-MODE 1.02"):
        subprocess.run(
            ["reg", "add", r"HKCU\Software\Chaoslauncher\PluginsEnabled", "/v", name,
             "/t", "REG_SZ", "/d", "1", "/f"],
            check=True, capture_output=True,
        )


def set_install_path(game_dir):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                        r"Software\Blizzard Entertainment\Starcraft", 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "InstallPath", 0, winreg.REG_SZ, str(game_dir))
    # Chaoslauncher (32-битный) читает путь именно отсюда.
    for sub in (r"SOFTWARE\WOW6432Node\Blizzard Entertainment\Starcraft",
                r"SOFTWARE\Blizzard Entertainment\Starcraft"):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, "InstallPath", 0, winreg.REG_SZ, str(game_dir))
        except OSError:
            pass


def set_ini(game_dir, *, account, host, bot, race, map_name, game_name,
            wait_ms=30000, min_players=2, max_players=4):
    path = Path(game_dir) / "bwapi-data" / "bwapi.ini"
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    sections = {
        "auto_menu": {
            "auto_menu": "BATTLE_NET",
            "character_name": account,
            "auto_restart": "OFF",
            "map": map_name,
            "game": game_name,
            "race": race,
            "game_type": "MELEE",
            "wait_for_min_players": str(min_players),
            "wait_for_max_players": str(max_players),
            "wait_for_time": str(wait_ms),
        },
        "ai": {"ai": f"bwapi-data/AI/{bot}"},
    }
    out = []
    current = None
    seen = {k: set() for k in sections}
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            if current in sections:
                for k, v in sections[current].items():
                    if k not in seen[current]:
                        out.append(f"{k} = {v}")
            current = s[1:-1].strip().lower()
            if current in sections:
                seen.setdefault(current, set())
            out.append(line)
            continue
        if current in sections and "=" in s:
            key = s.split("=", 1)[0].strip().lower()
            if key in sections[current]:
                out.append(f"{key} = {sections[current][key]}")
                seen[current].add(key)
                continue
        out.append(line)
    if current in sections:
        for k, v in sections[current].items():
            if k not in seen[current]:
                out.append(f"{k} = {v}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def set_speed_override(game_dir, ms):
    """Force BWAPI frame interval (ms per frame): 16 → ~60 fps instead of 15–24."""
    path = Path(game_dir) / "bwapi-data" / "bwapi.ini"
    if not path.exists():
        return False
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    out = []
    done = False
    for line in lines:
        s = line.strip()
        if s.startswith("speed_override") or s.startswith(";speed_override"):
            if not done:
                out.append(f"speed_override = {int(ms)}")
                done = True
            continue
        out.append(line)
    if not done:
        out.append(f"speed_override = {int(ms)}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return True


class BattleNetClient:
    def __init__(self, name, game_dir, account, password, bot, race, is_host):
        self.name = name
        self.game_dir = Path(game_dir)
        self.account = account
        self.password = password
        self.bot = bot
        self.race = race
        self.is_host = is_host
        self.pid = None
        self.chaos_proc = None

    def configure(self, map_path, game_name="AIBWArena", wait_ms=30000,
                  min_players=2, max_players=4):
        # ВАЖНО: auto_menu оставляем только для логина/выбора персонажа и расы.
        # Создание, Join и старт делает наш Win32-сценарий (кнопки). Если задать
        # map/game, BWAPI на Battle.net сам начинает игру, не дожидаясь второго
        # игрока (открытые слоты в BNET-лобби он считает закрытыми).
        set_ini(self.game_dir, account=self.account, host=GATEWAY, bot=self.bot,
                race=self.race, map_name="", game_name="", wait_ms=wait_ms,
                min_players=min_players if self.is_host else 2,
                max_players=max_players)

    def launch(self, launcher, timeout=30):
        self.pid = launcher.start(self.game_dir, timeout=timeout)
        wait_for(f"{self.name}: game window", lambda: game_window(self.pid), 30)
        return self.pid

    def login(self, timeout=45):
        do_login(self.pid, self.account, self.password, timeout=timeout)
        wait_chat(self.pid, timeout=timeout)

    def create(self, name="AIBWArena"):
        create_game(self.pid, name)

    def click_join(self):
        click_join(self.pid)

    def kill(self):
        try:
            subprocess.run(["taskkill", "/F", "/PID", str(self.pid)], capture_output=True)
        except Exception:
            pass
        self.pid = None


class Launcher:
    """Запуск StarCraft через свежий Chaoslauncher.

    Chaoslauncher запоминает путь к StarCraft при запуске и не даёт открыть
    второй экземпляр ('Already running'). Поэтому для каждого клиента:
    выставить HKCU\\...\\Starcraft\\InstallPath → запустить лаунчер → Start →
    дождаться StarCraft → закрыть лаунчер. StarCraft остаётся работать.
    """

    def __init__(self):
        self.proc = None

    def start(self, game_dir, timeout=30):
        # Убить оставшиеся лаунчеры (StarCraft не трогаем)
        for image in ("Chaoslauncher - MultiInstance.exe", "Chaoslauncher.exe"):
            subprocess.run(["taskkill", "/F", "/IM", image], capture_output=True)
        time.sleep(1.0)
        set_install_path(game_dir)
        self.proc = subprocess.Popen(
            [CHAOS], cwd=str(Path(CHAOS).parent),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        wait_for("chaoslauncher window",
                 lambda: any(w["cls"].startswith("TChaoslauncher") for w in windows(self.proc.pid, children=False)),
                 20)
        before = starcraft_pids()
        pressed = False
        deadline = time.time() + timeout
        while time.time() < deadline and not pressed:
            for top, k in find_buttons(self.proc.pid, "start"):
                if top["visible"] and k["visible"]:
                    user32.PostMessageW(k["hwnd"], 0x00F5, 0, 0)
                    pressed = True
                    break
            if not pressed:
                time.sleep(0.3)
        if not pressed:
            raise RuntimeError("Chaoslauncher: Start button not found")

        def new_pid():
            now = starcraft_pids() - before
            return next(iter(now)) if now else None
        pid = wait_for("new StarCraft process", new_pid, timeout)
        # Проверить, что StarCraft действительно запущен из нужной копии игры
        def right_dir():
            p = image_path(pid)
            return p and Path(p).parent == Path(game_dir)
        try:
            wait_for(f"StarCraft from {game_dir}", right_dir, 15)
        except TimeoutError:
            p = image_path(pid) or "?"
            raise RuntimeError(f"StarCraft запущен не из {game_dir}: {p}")
        time.sleep(0.7)
        # Лаунчер больше не нужен; StarCraft продолжает работать.
        self.kill()
        return pid

    def kill(self):
        try:
            if self.proc.poll() is None:
                self.proc.kill()
        except Exception:
            pass


def kill_all_starcraft():
    subprocess.run(["taskkill", "/F", "/IM", "StarCraft.exe"], capture_output=True)
    subprocess.run(["taskkill", "/F", "/IM", "Chaoslauncher - MultiInstance.exe"], capture_output=True)
    subprocess.run(["taskkill", "/F", "/IM", "Chaoslauncher.exe"], capture_output=True)


if __name__ == "__main__":
    # Небольшая диагностическая CLI: python bnet.py list [pid]
    import sys
    if len(sys.argv) >= 2 and sys.argv[1] == "list":
        target = int(sys.argv[2]) if len(sys.argv) > 2 else None
        for w in windows(target):
            if not w["visible"]:
                continue
            print(f"TOP {w['hwnd']} pid={w['pid']} {w['cls']} '{w['text']}' rect={w['rect']} vis={w['visible']}")
            for k in w["kids"]:
                if k["visible"]:
                    print(f"   {k['hwnd']} {k['cls']} '{k['text']}' rect={k['rect']}")
    else:
        print("usage: python bnet.py list [pid]")
