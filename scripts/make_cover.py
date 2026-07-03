"""Генерирует обложку бота assets/cover.jpg: тёмный фон, веер карт, заголовок.

Запуск: python scripts/make_cover.py [заголовок] [подзаголовок]
"""

from __future__ import annotations

import math
import secrets
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
CARDS_DIR = ROOT / "assets" / "cards"
OUT = ROOT / "assets" / "cover.jpg"

WIDTH, HEIGHT = 1280, 720
FAN_CARDS = ["major_17", "major_19", "major_18"]  # Звезда, Солнце, Луна
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
FONT_BOOK = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"

# Палитра: глубокий ночной фиолетовый + золото
TOP_COLOR = (24, 16, 48)
BOTTOM_COLOR = (58, 32, 86)
GOLD = (212, 175, 105)


def vertical_gradient() -> Image.Image:
    base = Image.new("RGB", (WIDTH, HEIGHT))
    pixels = []
    for y in range(HEIGHT):
        t = y / (HEIGHT - 1)
        row = tuple(round(a + (b - a) * t) for a, b in zip(TOP_COLOR, BOTTOM_COLOR, strict=True))
        pixels.extend([row] * WIDTH)
    base.putdata(pixels)
    return base


def scatter_stars(draw: ImageDraw.ImageDraw) -> None:
    rng = secrets.SystemRandom()
    for _ in range(90):
        x, y = rng.randrange(WIDTH), rng.randrange(HEIGHT)
        r = rng.choice([1, 1, 1, 2, 2, 3])
        alpha = rng.randrange(70, 200)
        color = (*GOLD, alpha) if rng.random() < 0.35 else (235, 230, 255, alpha)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=color)


def rounded_card(path: Path, height: int) -> Image.Image:
    with Image.open(path) as img:
        card = img.convert("RGB")
    width = round(card.width * height / card.height)
    card = card.resize((width, height), Image.Resampling.LANCZOS)
    radius = 18
    mask = Image.new("L", card.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, *card.size), radius=radius, fill=255)
    framed = Image.new("RGBA", (card.width + 8, card.height + 8), (0, 0, 0, 0))
    ImageDraw.Draw(framed).rounded_rectangle(
        (0, 0, framed.width - 1, framed.height - 1), radius=radius + 4, fill=(*GOLD, 255)
    )
    framed.paste(card, (4, 4), mask)
    return framed


def paste_with_shadow(base: Image.Image, card: Image.Image, center: tuple[int, int]) -> None:
    shadow = Image.new("RGBA", (card.width + 60, card.height + 60), (0, 0, 0, 0))
    alpha = card.split()[3].point(lambda v: v * 130 // 255)
    shadow.paste((0, 0, 0, 255), (30, 38), alpha)
    shadow = shadow.filter(ImageFilter.GaussianBlur(14))
    base.alpha_composite(shadow, (center[0] - shadow.width // 2, center[1] - shadow.height // 2))
    base.alpha_composite(card, (center[0] - card.width // 2, center[1] - card.height // 2))


def main() -> int:
    title = sys.argv[1] if len(sys.argv) > 1 else "Таролог Астро"
    subtitle = sys.argv[2] if len(sys.argv) > 2 else "Расклады таро\nс персональным толкованием"

    missing = [c for c in FAN_CARDS if not (CARDS_DIR / f"{c}.jpg").exists()]
    if missing:
        print(f"Нет карт для веера: {missing} — сначала scripts/fetch_card_images.py")
        return 1

    base = vertical_gradient().convert("RGBA")
    stars_layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    scatter_stars(ImageDraw.Draw(stars_layer))
    base.alpha_composite(stars_layer)

    # Веер из трёх карт справа
    fan_center_x, fan_center_y, card_height = 970, 400, 400
    for card_id, angle in zip(FAN_CARDS, (-14, 0, 14), strict=True):
        card = rounded_card(CARDS_DIR / f"{card_id}.jpg", card_height)
        rotated = card.rotate(-angle, expand=True, resample=Image.Resampling.BICUBIC)
        offset_x = round(math.sin(math.radians(angle)) * 180)
        paste_with_shadow(base, rotated, (fan_center_x + offset_x, fan_center_y))

    draw = ImageDraw.Draw(base)
    title_font = ImageFont.truetype(FONT_BOLD, 72)
    subtitle_font = ImageFont.truetype(FONT_BOOK, 32)

    # Золотая линия с ромбом вместо звёздочек: символов ✶ нет в DejaVu Serif
    text_x = 80
    draw.line((text_x, 280, text_x + 220, 280), fill=(*GOLD, 220), width=2)
    draw.polygon(
        (text_x + 110, 272, text_x + 118, 280, text_x + 110, 288, text_x + 102, 280),
        fill=(*GOLD, 255),
    )
    draw.text((text_x, 308), title, font=title_font, fill=(245, 240, 255, 255))
    draw.multiline_text(
        (text_x, 412), subtitle, font=subtitle_font, fill=(200, 190, 225, 255), spacing=12
    )

    # Тонкая золотая рамка по периметру
    draw.rounded_rectangle(
        (24, 24, WIDTH - 25, HEIGHT - 25), radius=18, outline=(*GOLD, 200), width=3
    )

    base.convert("RGB").save(OUT, "JPEG", quality=90, optimize=True)
    print(f"Обложка сохранена: {OUT} ({OUT.stat().st_size // 1024} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
