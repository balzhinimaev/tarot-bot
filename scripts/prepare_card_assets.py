"""Подготовка ассетов карт после скачивания.

1. Нормализует assets/cards/*.jpg: высота ≤ 700px, JPEG q87, без метаданных.
2. Генерирует перевёрнутые версии (180°) в assets/cards/reversed/.

Запуск: python scripts/prepare_card_assets.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
CARDS_DIR = ROOT / "assets" / "cards"
REVERSED_DIR = CARDS_DIR / "reversed"

MAX_HEIGHT = 700
JPEG_QUALITY = 87


def main() -> int:
    sources = sorted(CARDS_DIR.glob("*.jpg"))
    if not sources:
        print(f"Нет картинок в {CARDS_DIR} — сначала scripts/fetch_card_images.py")
        return 1

    REVERSED_DIR.mkdir(parents=True, exist_ok=True)
    for path in sources:
        with Image.open(path) as img:
            image = img.convert("RGB")
        if image.height > MAX_HEIGHT:
            width = round(image.width * MAX_HEIGHT / image.height)
            image = image.resize((width, MAX_HEIGHT), Image.Resampling.LANCZOS)
        image.save(path, "JPEG", quality=JPEG_QUALITY, optimize=True)
        image.rotate(180).save(
            REVERSED_DIR / path.name, "JPEG", quality=JPEG_QUALITY, optimize=True
        )

    total_kib = sum(p.stat().st_size for p in CARDS_DIR.rglob("*.jpg")) // 1024
    print(f"Готово: {len(sources)} карт + перевёрнутые, всего {total_kib} KiB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
