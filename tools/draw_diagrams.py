"""Рисует схемы взаимодействия с ботом арены Brood War.

Запуск:
    python draw_diagrams.py

Результат: docs/diagrams/*.png
"""

import os

from PIL import Image, ImageDraw, ImageFont

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "diagrams")
FONT_BOLD = r"C:\Windows\Fonts\arialbd.ttf"
FONT_REG = r"C:\Windows\Fonts\arial.ttf"

W, H = 1600, 900
BG = (248, 250, 252)
INK = (15, 23, 42)
MUTED = (71, 85, 105)

BLUE = (37, 99, 235)
GREEN = (22, 163, 74)
AMBER = (217, 119, 6)
VIOLET = (124, 58, 237)
GRAY = (100, 116, 139)


def font(size, bold=False):
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)


def canvas(title, subtitle=""):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((60, 40), title, font=font(44, True), fill=INK)
    if subtitle:
        d.text((60, 96), subtitle, font=font(22), fill=MUTED)
    return img, d


def box(d, xy, text, color=BLUE, fill_alpha=0.12, radius=18, size=24, bold=False):
    x0, y0, x1, y1 = xy
    fill = tuple(int(c + (255 - c) * 0.88) for c in color)
    d.rounded_rectangle(xy, radius=radius, fill=fill, outline=color, width=3)
    lines = text.split("\n")
    total = len(lines) * (size + 8)
    ty = (y0 + y1) / 2 - total / 2
    for line in lines:
        f = font(size, bold)
        tw = d.textlength(line, font=f)
        d.text(((x0 + x1) / 2 - tw / 2, ty), line, font=f, fill=INK)
        ty += size + 8


def arrow(d, p1, p2, color=GRAY, width=3, label="", label_offset=(0, -18), dashed=False, label_bg=False):
    if dashed:
        # пунктиром: рисуем сегментами
        import math
        x1, y1 = p1
        x2, y2 = p2
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, int(dist // 18))
        for i in range(steps):
            if i % 2:
                continue
            t0, t1 = i / steps, (i + 1) / steps
            d.line(
                [(x1 + (x2 - x1) * t0, y1 + (y2 - y1) * t0),
                 (x1 + (x2 - x1) * t1, y1 + (y2 - y1) * t1)],
                fill=color, width=width,
            )
    else:
        d.line([p1, p2], fill=color, width=width)
    # стрелка
    import math
    ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
    L = 16
    a1 = ang + math.radians(155)
    a2 = ang - math.radians(155)
    d.polygon([
        p2,
        (p2[0] + L * math.cos(a1), p2[1] + L * math.sin(a1)),
        (p2[0] + L * math.cos(a2), p2[1] + L * math.sin(a2)),
    ], fill=color)
    if label:
        f = font(20)
        tw = d.textlength(label, font=f)
        mx, my = (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2
        tx = mx - tw / 2 + label_offset[0]
        ty = my + label_offset[1]
        if label_bg:
            d.rectangle((tx - 8, ty - 4, tx + tw + 8, ty + 26), fill=BG)
        d.text((tx, ty), label, font=f, fill=color)


def save(img, name):
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, name)
    img.save(path)
    print(path)


def diagram_modes():
    img, d = canvas(
        "Как играют с ботом: четыре режима",
        "Один файл start.bat — и человек играет сам, своим ботом или своим ИИ",
    )

    box(d, (60, 200, 380, 330), "start.bat\n(файл, по которому тыкают)", GRAY, size=26, bold=True)
    box(d, (60, 380, 380, 620),
        "1  играю сам\n2  два бота\n3  мой бот (DLL)\n4  мой ИИ (мост)\n5  остановить всё",
        AMBER, size=24)

    box(d, (470, 200, 780, 300), "arena.exe\nдвижок матчей", BLUE, size=26, bold=True)
    box(d, (470, 340, 780, 440), "bwheadless\nигра без окон", VIOLET, size=24)
    box(d, (470, 480, 780, 580), "окно игры\n(человеку)", GREEN, size=24)
    box(d, (470, 620, 780, 720), "отчёт + повтор\nmatches", GRAY, size=24)

    box(d, (880, 170, 1200, 270), "бот-соперник (DLL)\nArenaBot / RushBot", GREEN, size=24)
    box(d, (880, 300, 1200, 400), "бот участника (DLL)\nProtossBot, свой", AMBER, size=24)
    box(d, (880, 430, 1200, 530), "ИИ участника\nai-client ↔ TCP", VIOLET, size=24)
    box(d, (880, 560, 1200, 660), "арбитр (DLL)\nRefBot — вся карта", BLUE, size=24)

    box(d, (1300, 360, 1540, 540), "StarCraft\n1.16.1\n+ BWAPI 4.4", GRAY, size=26, bold=True)

    arrow(d, (380, 265), (470, 250), label="режим", label_bg=True)
    arrow(d, (625, 300), (625, 340), label="запуск", label_bg=True)
    arrow(d, (625, 440), (625, 480), label="окно", label_bg=True)
    arrow(d, (780, 260), (880, 220), label="DLL 1")
    arrow(d, (780, 270), (880, 350), label="DLL 2")
    arrow(d, (780, 280), (880, 480), label="TCP")
    arrow(d, (780, 290), (880, 610), label="DLL 3")
    arrow(d, (1200, 220), (1300, 420), label="")
    arrow(d, (1200, 350), (1300, 440), label="")
    arrow(d, (1200, 480), (1300, 470), label="")
    arrow(d, (1200, 610), (1300, 500), label="")
    arrow(d, (625, 580), (625, 620), label="итог", label_bg=True)

    save(img, "01-modes.png")


def diagram_bridge():
    img, d = canvas(
        "Мост: свой ИИ играет через сеть",
        "Код ИИ работает у участника; в игру идут только команды",
    )

    box(d, (80, 300, 520, 560),
        "твой ИИ\n\nлюбой язык:\nPython, Rust, JS…\n\nлибо наш ai-client.exe",
        VIOLET, size=26, bold=True)
    box(d, (660, 300, 1080, 560),
        "BridgeBot.dll\n\nвнутри игры:\nотдаёт состояние,\nприменяет команды,\nбазовая механика",
        BLUE, size=26, bold=True)
    box(d, (1220, 300, 1540, 560),
        "StarCraft\n+ BWAPI\n\nюниты,\nздания,\nкарта",
        GRAY, size=26, bold=True)

    arrow(d, (520, 380), (660, 380), color=GREEN, label="состояние S {...}", label_offset=(0, -34), label_bg=True)
    arrow(d, (660, 480), (520, 480), color=AMBER, label="команды train/build/attack", label_offset=(0, 14), label_bg=True)
    arrow(d, (1080, 430), (1220, 430), color=GRAY, label="BWAPI", label_offset=(0, -34), label_bg=True)

    d.text((80, 640), "состояние: кадр, минералы, лимит, свои юниты, видимые враги, база врага",
           font=font(22), fill=MUTED)
    d.text((80, 680), "команды:  train Marine · build Barracks · attack 2720 736 · move x y · quit",
           font=font(22), fill=MUTED)
    d.text((80, 720), "порт: 127.0.0.1:7777 (ARENA_BRIDGE_PORT)", font=font(22), fill=MUTED)

    save(img, "02-bridge.png")


def diagram_dll():
    img, d = canvas(
        "Свой бот: DLL внутри игры",
        "Контракт: newAIModule, gameInit, onStart / onFrame / onEnd",
    )

    box(d, (70, 230, 470, 330), "StarCraft.exe\n(32-битный процесс)", GRAY, size=24, bold=True)
    box(d, (70, 380, 470, 480), "BWAPI 4.4.0\nинжектор + модуль", BLUE, size=24)
    box(d, (600, 230, 1000, 330), "твой бот = DLL\nnewAIModule() + gameInit()", AMBER, size=24, bold=True)
    box(d, (600, 380, 1000, 480), "onStart / onFrame / onEnd", GREEN, size=24)
    box(d, (1130, 230, 1530, 330), "управление\nюнитами и зданиями", VIOLET, size=24)
    box(d, (1130, 380, 1530, 530), "файлы для арены\nstatus_*.txt\nresult_*.txt", GRAY, size=24)

    arrow(d, (470, 280), (600, 280), label="загрузка")
    arrow(d, (470, 430), (600, 430), label="API")
    arrow(d, (1000, 430), (1130, 300), label="приказы")
    arrow(d, (1000, 300), (1130, 300), label="")
    arrow(d, (1000, 450), (1130, 450), label="итог")

    d.text((70, 600), "Куда положить: <игра>\\bwapi-data\\AI\\MyBot.dll", font=font(22), fill=MUTED)
    d.text((70, 640), "Запуск: arena.exe match --ai-a ArenaBot.dll --ai-b MyBot.dll", font=font(22), fill=MUTED)
    d.text((70, 680), "32 бита, MSVC, экспорт newAIModule — иначе игра модуль не увидит",
           font=font(22), fill=MUTED)

    save(img, "03-dll.png")


def main():
    diagram_modes()
    diagram_bridge()
    diagram_dll()


if __name__ == "__main__":
    main()



