"""Render the demo GIFs used in the README / release notes.

Everything is synthetic: no desktop content, account names or files are used.
Run with the Pillow-enabled Python, then keep the generated files under
docs/demos/.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 960, 540
OUT = Path(__file__).resolve().parents[1] / "docs" / "demos"
OUT.mkdir(parents=True, exist_ok=True)

GOLD = (255, 190, 96)
WHITE = (238, 244, 250)
CYAN = (150, 225, 255)
RED = (255, 122, 107)
GREEN = (125, 225, 160)
BG = (6, 10, 14)
PANEL = (12, 19, 25)
PANEL2 = (17, 27, 34)
MUTED = (120, 140, 155)

FONT_DIR = Path(r"C:\Windows\Fonts")
F_REG = FONT_DIR / "segoeui.ttf"
F_BOLD = FONT_DIR / "segoeuib.ttf"
F_MONO = FONT_DIR / "consola.ttf"
F_CN = FONT_DIR / "msyh.ttc"


def font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


def label(draw: ImageDraw.ImageDraw, xy, text, f, fill=WHITE, anchor="la"):
    draw.text(xy, text, font=f, fill=fill, anchor=anchor)


def rrect(draw, box, radius, fill=None, outline=None, width=1):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def canvas() -> Image.Image:
    image = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(image)
    for y in range(H):
        shade = int(6 + 7 * y / H)
        d.line((0, y, W, y), fill=(shade, shade + 2, shade + 5))
    for x in range(0, W, 40):
        d.line((x, 0, x, H), fill=(12, 26, 32))
    for y in range(0, H, 40):
        d.line((0, y, W, y), fill=(12, 26, 32))
    label(d, (24, 20), "DEEP PING // DSH DEMO", font(F_MONO, 13), GOLD)
    label(d, (24, 38), "synthetic capture, no desktop content", font(F_MONO, 10), MUTED)
    return image


def cursor(d, xy, pressed=False):
    x, y = xy
    d.polygon(
        [(x, y), (x, y + 24), (x + 6, y + 18), (x + 11, y + 29),
         (x + 16, y + 26), (x + 11, y + 16), (x + 20, y + 16)],
        fill=(250, 250, 250), outline=(20, 24, 28),
    )
    if pressed:
        d.ellipse((x - 4, y - 4, x + 4, y + 4), fill=GOLD)


def wheel(d, center, radius, hover=-1, open_t=1.0, alpha=1.0):
    cx, cy = center
    r = radius * (0.75 + 0.25 * open_t)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(5, 9, 12, 210), outline=(GOLD[0], GOLD[1], GOLD[2], 220), width=2)
    for i in range(8):
        a0 = i * 45 - 22.5
        a1 = a0 + 45
        if i == hover:
            ld.pieslice((cx - r, cy - r, cx + r, cy + r), a0, a1, fill=(255, 190, 96, 105))
        ld.line((cx, cy, cx + math.cos(math.radians(a0)) * r, cy + math.sin(math.radians(a0)) * r), fill=(110, 150, 170, 100), width=1)
        mid = math.radians(a0 + 22.5)
        tx = cx + math.cos(mid) * r * 0.72
        ty = cy + math.sin(mid) * r * 0.72
        names = ["ON MY WAY", "ALL-IN", "ASSIST", "VISION", "MISSING", "ENEMY VISION", "DANGER", "PUSH"]
        ld.text((tx, ty), names[i], font=font(F_MONO, 9), fill=(230, 240, 250, 220), anchor="mm")
    ld.ellipse((cx - 68, cy - 68, cx + 68, cy + 68), fill=(6, 11, 15, 235), outline=(255, 190, 96, 180), width=2)
    if hover >= 0:
        label_name = ["On My Way", "All-In", "Assist Me", "Need Vision", "Enemy Missing", "Enemy Vision", "Danger", "Push"][hover]
        ld.text((cx, cy), label_name, font=font(F_BOLD, 12), fill=(255, 246, 220, 255), anchor="mm")
    # corner HUD hints
    for (sx, sy, ex, ey) in ((cx - r - 18, cy - 12, cx - r + 2, cy - 12), (cx + r - 2, cy - 12, cx + r + 18, cy - 12)):
        ld.line((sx, sy, ex, ey), fill=(150, 225, 255, 180), width=1)
    if alpha < 1.0:
        layer.putalpha(int(255 * alpha))
    base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    base.alpha_composite(layer)
    return base


def selector(d, rect, stage=1.0):
    x, y, w, h = rect
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rectangle((0, 0, W, H), fill=(0, 0, 0, 155))
    od.rectangle((x, y, x + w, y + h), fill=(18, 27, 33, 255))
    # corner brackets
    for cx, cy, dx, dy in ((x, y, 1, 1), (x + w, y, -1, 1), (x, y + h, 1, -1), (x + w, y + h, -1, -1)):
        od.line((cx, cy, cx + dx * 24, cy), fill=(255, 190, 96, 255), width=2)
        od.line((cx, cy, cx, cy + dy * 24), fill=(255, 190, 96, 255), width=2)
    od.rectangle((x, y, x + w, y + h), outline=(255, 190, 96, 170), width=1)
    for hx, hy in ((x + w // 2, y), (x + w // 2, y + h), (x, y + h // 2), (x + w, y + h // 2)):
        od.rectangle((hx - 4, hy - 4, hx + 4, hy + 4), fill=(6, 12, 16, 255), outline=(255, 190, 96, 220))
    strip_y = min(H - 92, y + h + 12) if y + h + 92 < H else max(8, y - 92)
    od.rounded_rectangle((x, strip_y, x + max(w, 460), strip_y + 80), radius=5, fill=(6, 12, 16, 245), outline=(255, 190, 96, 160))
    od.text((x + 16, strip_y + 14), "DEEP PING // AREA CAPTURE", font=font(F_MONO, 9), fill=(170, 220, 235, 220))
    od.text((x + 16, strip_y + 36), "DRAG  ·  RESIZE", font=font(F_MONO, 8), fill=(150, 225, 255, 150))
    bx = x + max(w, 460) - 150
    cy = strip_y + 28
    od.ellipse((bx - 18, cy - 18, bx + 18, cy + 18), fill=(255, 190, 96, 255), outline=(255, 220, 150, 255))
    od.line((bx - 8, cy, bx - 2, cy + 7), fill=(8, 12, 14), width=3)
    od.line((bx - 2, cy + 7, bx + 10, cy - 7), fill=(8, 12, 14), width=3)
    od.text((bx, cy + 24), "CAPTURE", font=font(F_MONO, 8), fill=(255, 190, 96), anchor="ma")
    od.text((bx, cy + 36), "ENTER", font=font(F_MONO, 7), fill=(170, 220, 235, 190), anchor="ma")
    bx2 = bx + 90
    od.ellipse((bx2 - 18, cy - 18, bx2 + 18, cy + 18), fill=(40, 12, 12, 220), outline=(255, 122, 107), width=2)
    od.line((bx2 - 8, cy - 8, bx2 + 8, cy + 8), fill=(255, 122, 107), width=2)
    od.line((bx2 + 8, cy - 8, bx2 - 8, cy + 8), fill=(255, 122, 107), width=2)
    od.text((bx2, cy + 24), "CANCEL", font=font(F_MONO, 8), fill=(255, 122, 107), anchor="ma")
    od.text((bx2, cy + 36), "ESC", font=font(F_MONO, 7), fill=(170, 220, 235, 190), anchor="ma")
    return overlay


def dsh_panel(d, x, y, w, h, title="DEEPSEEK HARNESS"):
    rrect(d, (x, y, x + w, y + h), 8, fill=(10, 15, 20), outline=(60, 130, 155))
    rrect(d, (x, y, x + w, y + 34), 8, fill=(20, 31, 38), outline=(60, 130, 155))
    d.rectangle((x, y + 26, x + w, y + 34), fill=(20, 31, 38))
    label(d, (x + 14, y + 17), title, font(F_BOLD, 10), CYAN, "lm")
    label(d, (x + w - 14, y + 17), "desktop profile", font(F_MONO, 8), MUTED, "rm")
    # sidebar
    rrect(d, (x + 10, y + 44, x + 150, y + h - 10), 6, fill=(13, 20, 26), outline=(45, 85, 100))
    label(d, (x + 20, y + 58), "WORKSPACE", font(F_MONO, 7), MUTED)
    for i, name in enumerate(("Ping system", "Plugin debug", "Dual View", "Capture test")):
        yy = y + 78 + i * 30
        rrect(d, (x + 18, yy, x + 142, yy + 22), 4, fill=(22, 34, 42) if i == 0 else (14, 22, 28))
        label(d, (x + 26, yy + 11), name, font(F_REG, 8), WHITE if i == 0 else MUTED, "lm")
    return (x + 160, y + 48, x + w - 10, y + h - 10)


def chat_message(d, box, text, image=False, tool=False, align="left"):
    x0, y0, x1, y1 = box
    fill = (22, 36, 44) if not tool else (18, 28, 36)
    outline = (55, 120, 145) if tool else (40, 70, 85)
    rrect(d, (x0, y0, x1, y1), 7, fill=fill, outline=outline)
    if image:
        rrect(d, (x0 + 10, y0 + 10, x0 + 100, y0 + 82), 4, fill=(8, 14, 18), outline=(80, 150, 175))
        d.rectangle((x0 + 26, y0 + 28, x0 + 84, y0 + 66), fill=(30, 58, 72), outline=(150, 225, 255))
        label(d, (x0 + 55, y0 + 47), "capture.png", font(F_MONO, 6), CYAN, "mm")
        tx = x0 + 108
    else:
        tx = x0 + 12
    label(d, (tx, y0 + 12), text, font(F_REG, 9), WHITE)
    return tx


def build_ping_to_dsh() -> list[Image.Image]:
    frames = []
    center = (330, 280)
    for i in range(34):
        image = canvas()
        d = ImageDraw.Draw(image)
        t = i / 33
        # fake desktop window
        rrect(d, (170, 80, 790, 470), 10, fill=(9, 15, 20), outline=(40, 80, 95))
        rrect(d, (170, 80, 790, 116), 10, fill=(17, 29, 36), outline=(40, 80, 95))
        d.rectangle((170, 105, 790, 116), fill=(17, 29, 36))
        label(d, (190, 98), "QQ // group chat", font(F_BOLD, 11), WHITE, "lm")
        for row in range(5):
            rrect(d, (200, 140 + row * 42, 730, 168 + row * 42), 4, fill=(18, 27, 33))
            d.rectangle((214, 150 + row * 42, 250, 158 + row * 42), fill=(90, 120, 135) if row % 2 else (160, 90, 80))
        # wheel phases
        if 3 <= i <= 20:
            open_t = ease((i - 3) / 4)
            hover = -1
            if i >= 9:
                hover = 4
            layer = wheel(d, center, 180, hover, open_t, 1.0 if i < 19 else max(0.0, (22 - i) / 3))
            image = Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB")
            d = ImageDraw.Draw(image)
            px = center[0] - 120 if i >= 9 else center[0] - 12 + 8 * math.sin(i)
            py = center[1] if i >= 9 else center[1] + 20
            cursor(d, (px, py))
        elif 18 <= i <= 27:
            # selector; crop follows pointer
            k = ease((i - 18) / 5)
            w = int(500 - 120 * k)
            h = int(300 - 80 * k)
            rect = (240, 150, w, h)
            image = Image.alpha_composite(image.convert("RGBA"), selector(d, rect)).convert("RGB")
            d = ImageDraw.Draw(image)
            cursor(d, (rect[0] + rect[2] + 20, rect[1] + rect[3] + 50), pressed=i == 26)
        elif i >= 27:
            # DSH receives the follow-up
            a = ease((i - 27) / 4)
            x = 520
            y = 94
            dsh_panel(d, x, y, 390, 330)
            chat_message(d, (x + 160, y + 54, x + 380, y + 148), "Enemy Missing", image=True)
            label(d, (x + 172, y + 162), "CURRENT SESSION", font(F_MONO, 8), GOLD)
            label(d, (x + 168, y + 178), "capture delivered · window context: full", font(F_MONO, 8), GREEN)
            if i >= 30:
                label(d, (x + 168, y + 198), "agent: screenshot attached as a durable image", font(F_REG, 8), CYAN)
            cursor(d, (450, 400))
        frames.append(image.convert("P", palette=Image.Palette.ADAPTIVE, colors=128))
    return frames


def build_agent_tools() -> list[Image.Image]:
    frames = []
    for i in range(30):
        image = canvas()
        d = ImageDraw.Draw(image)
        x, y, w, h = 80, 70, 800, 400
        content = dsh_panel(d, x, y, w, h)
        cx0, cy0, cx1, cy1 = content
        label(d, (cx0 + 12, cy0 + 8), "从零开发 LOL Ping 系统筹备", font(F_CN, 10), WHITE)
        label(d, (cx0 + 12, cy0 + 28), "CURRENT SESSION  ·  DeepSeek-V4.1-Flash", font(F_MONO, 8), MUTED)
        tools = [
            ("deepping_context", "latest ping · window · screenshot"),
            ("deepping_screenshot", "focus / titlebar / window"),
            ("deepping_reply", "reverse ping card"),
        ]
        for idx, (name, desc) in enumerate(tools):
            appear = 3 + idx * 6
            if i < appear:
                continue
            pulse = 1.0 if i < appear + 2 else 0.0
            yy = cy0 + 58 + idx * 64
            rrect(d, (cx0 + 12, yy, cx1 - 12, yy + 50), 6, fill=(19, 31, 39), outline=GOLD if pulse else (50, 100, 120))
            rrect(d, (cx0 + 22, yy + 10, cx0 + 38, yy + 26), 4, fill=GOLD if pulse else (30, 60, 75))
            label(d, (cx0 + 48, yy + 14), name, font(F_MONO, 10), GOLD if pulse else CYAN)
            label(d, (cx0 + 48, yy + 30), desc, font(F_REG, 8), MUTED)
            if i >= appear + 4:
                label(d, (cx1 - 22, yy + 25), "OK", font(F_MONO, 8), GREEN, "rm")
        # result card
        if i >= 22:
            rrect(d, (cx0 + 12, cy0 + 260, cx1 - 12, cy0 + 340), 7, fill=(14, 23, 29), outline=(60, 150, 175))
            label(d, (cx0 + 26, cy0 + 274), "deepping_context", font(F_MONO, 9), CYAN)
            label(d, (cx0 + 26, cy0 + 292), '{"label":"Enemy Missing","window":{"app":"QQ.exe"}}', font(F_MONO, 8), WHITE)
            rrect(d, (cx1 - 180, cy0 + 270, cx1 - 26, cy0 + 330), 4, fill=(8, 14, 18), outline=(80, 150, 175))
            d.rectangle((cx1 - 150, cy0 + 282, cx1 - 56, cy0 + 318), fill=(25, 46, 58), outline=(150, 225, 255))
            label(d, (cx1 - 103, cy0 + 300), "screenshot", font(F_MONO, 7), CYAN, "mm")
        # reverse ping card
        if i >= 25:
            px, py = 760, 430
            rrect(d, (px - 150, py - 42, px + 150, py + 42), 9, fill=(20, 16, 10), outline=GOLD, width=2)
            label(d, (px - 132, py - 22), "DeepPing", font(F_BOLD, 10), GOLD)
            label(d, (px - 132, py - 4), "Agent bridge verified", font(F_REG, 9), WHITE)
            label(d, (px - 132, py + 14), "context · screenshot · reply", font(F_MONO, 8), CYAN)
            cursor(d, (850, 430))
        frames.append(image.convert("P", palette=Image.Palette.ADAPTIVE, colors=128))
    return frames


def build_bilingual() -> list[Image.Image]:
    frames = []
    en_labels = [
        "Language:", "Capture cache folder:", "Screenshot size:", "Allow agent tools",
        "Choose capture area for Enemy Missing", "Choose capture area for On My Way",
    ]
    zh_labels = [
        "语言：", "截图缓存目录：", "截图尺寸：", "允许 Agent 工具",
        "为 Enemy Missing 选择截图区域", "为 On My Way 选择截图区域",
    ]
    for i in range(18):
        image = canvas()
        d = ImageDraw.Draw(image)
        rrect(d, (130, 64, 830, 476), 10, fill=(17, 25, 31), outline=(60, 120, 145))
        label(d, (154, 88), "DeepPing settings", font(F_BOLD, 16), WHITE)
        label(d, (154, 114), "Settings -> System", font(F_MONO, 9), MUTED)
        # rows
        t = ease((i - 6) / 4) if i >= 6 else 0.0
        current = zh_labels if t > 0.5 else en_labels
        f_cn = font(F_CN, 10)
        for row, text in enumerate(current):
            yy = 156 + row * 48
            rrect(d, (154, yy, 806, yy + 34), 5, fill=(13, 21, 27), outline=(40, 80, 95))
            label(d, (170, yy + 17), text, f_cn if t > 0.5 else font(F_REG, 10), WHITE, "lm")
            if row == 0:
                # language dropdown
                rrect(d, (520, yy + 5, 680, yy + 29), 4, fill=(22, 36, 44), outline=GOLD)
                label(d, (532, yy + 17), "中文" if t > 0.5 else "English", f_cn if t > 0.5 else font(F_REG, 9), GOLD, "lm")
                d.polygon([(662, yy + 14), (672, yy + 14), (667, yy + 21)], fill=GOLD)
        # toggle caption
        if i >= 12:
            label(d, (480, 440), "一键切换 / one-click switch", font(F_CN if t > 0.5 else F_REG, 10), GOLD, "ma")
        cursor(d, (640 + int(20 * math.sin(i / 2)), 180), pressed=(6 <= i <= 8))
        frames.append(image.convert("P", palette=Image.Palette.ADAPTIVE, colors=128))
    return frames


def save_gif(name: str, frames: list[Image.Image], duration: int) -> None:
    path = OUT / name
    frames[0].save(
        path,
        save_all=True,
        append_images=frames[1:],
        duration=duration,
        loop=0,
        optimize=True,
        disposal=2,
    )
    print(path, path.stat().st_size // 1024, "KB")


def main() -> None:
    save_gif("ping-to-dsh.gif", build_ping_to_dsh(), 100)
    save_gif("agent-tools.gif", build_agent_tools(), 120)
    save_gif("bilingual.gif", build_bilingual(), 140)


if __name__ == "__main__":
    main()
