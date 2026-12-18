# -*- coding: utf-8 -*-
"""生成应用图标：内嵌到程序和安装包里的 app/web_ui/icon.ico，以及文档用 PNG。"""
from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SCALE = 4
SIZE = 256 * SCALE


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def gradient(size: int, top_left: tuple[int, int, int], bottom_right: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGB", (size, size))
    pixels = img.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * size - 2)
            pixels[x, y] = tuple(int(lerp(top_left[i], bottom_right[i], t)) for i in range(3))
    return img


def build() -> Image.Image:
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))

    # 深色圆角底板
    board_mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(board_mask).rounded_rectangle([18, 18, SIZE - 18, SIZE - 18], radius=190, fill=255)
    board = Image.new("RGBA", (SIZE, SIZE), (18, 18, 21, 255))
    canvas.paste(board, (0, 0), board_mask)

    draw = ImageDraw.Draw(canvas)
    # 柔和边框
    draw.rounded_rectangle([18, 18, SIZE - 18, SIZE - 18], radius=190, outline=(255, 255, 255, 28), width=8)

    # 聊天气泡 + 小尾巴，用渐变填充
    bubble_mask = Image.new("L", (SIZE, SIZE), 0)
    md = ImageDraw.Draw(bubble_mask)
    md.rounded_rectangle([180, 150, 844, 628], radius=150, fill=255)
    md.polygon([(300, 560), (250, 790), (480, 600)], fill=255)
    coral = gradient(SIZE, (255, 184, 172), (255, 86, 58)).convert("RGBA")
    bubble = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    bubble.paste(coral, (0, 0), bubble_mask)

    # 轻微高光
    shine = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shine)
    sd.ellipse([80, -260, 640, 250], fill=(255, 255, 255, 38))
    shine.putalpha(Image.composite(shine.getchannel("A"), Image.new("L", (SIZE, SIZE), 0), bubble_mask))
    bubble = Image.alpha_composite(bubble, shine)

    glow = bubble.filter(ImageFilter.GaussianBlur(28 * SCALE))
    glow.putalpha(glow.getchannel("A").point(lambda v: int(v * 0.35)))
    canvas.alpha_composite(glow, (0, 56 * SCALE))
    canvas.alpha_composite(bubble)

    # 气泡里的两条横线
    ld = ImageDraw.Draw(canvas)
    ink = (24, 12, 10, 255)
    ld.rounded_rectangle([312, 268, 696, 338], radius=35, fill=ink)
    ld.rounded_rectangle([312, 392, 560, 462], radius=35, fill=ink)

    return canvas.resize((256, 256), Image.LANCZOS)


def main() -> None:
    icon = build()
    ico_path = ROOT / "app" / "web_ui" / "icon.ico"
    icon.save(ico_path, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)])
    icon.save(ROOT / "docs" / "assets" / "app-icon.png")
    print(f"icon written: {ico_path} ({ico_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
