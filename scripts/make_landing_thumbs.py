"""Лёгкие превью карт для лендинга: assets/cards/*.jpg → assets/cards/thumbs/.

Оригиналы ~120КБ (406x700) — для мобильного трафика Директа тяжело.
Превью шириной 300px, качество 82 (~25-35КБ) — вдвое больше отображаемого
размера, чтобы выглядело чётко на retina.

Запуск: python scripts/make_landing_thumbs.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "cards"
DST = SRC / "thumbs"
WIDTH = 300
QUALITY = 82


def main() -> None:
    DST.mkdir(exist_ok=True)
    total_src = 0
    total_dst = 0
    count = 0
    for src in sorted(SRC.glob("*.jpg")):
        dst = DST / src.name
        with Image.open(src) as im:
            ratio = WIDTH / im.width
            resized = im.resize((WIDTH, round(im.height * ratio)), Image.Resampling.LANCZOS)
            resized.save(dst, "JPEG", quality=QUALITY, optimize=True, progressive=True)
        total_src += src.stat().st_size
        total_dst += dst.stat().st_size
        count += 1
    print(
        f"Готово: {count} превью, {total_src / 1e6:.1f} МБ → {total_dst / 1e6:.1f} МБ "
        f"(в {total_src / max(total_dst, 1):.1f} раза легче)"
    )


if __name__ == "__main__":
    main()
