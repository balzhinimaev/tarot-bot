"""Скачивает 78 карт колоды Райдера—Уэйта (1909, общественное достояние) с Wikimedia Commons.

Запуск: python scripts/fetch_card_images.py
Результат: assets/cards/<card_id>.jpg + image_path, проставленный в tarot/cards.json.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CARDS_JSON = ROOT / "tarot" / "cards.json"
OUT_DIR = ROOT / "assets" / "cards"

# width=600 — просим у Commons уменьшенное превью: для Telegram больше не нужно
FILEPATH_URL = "https://commons.wikimedia.org/wiki/Special:FilePath/{name}?width=600"
USER_AGENT = (
    "tarot-bot/1.0 (card image fetcher; public domain RWS deck; contact: sia.nimaev@gmail.com)"
)
MAX_ATTEMPTS = 5

MAJOR_FILES = {
    "major_00": "RWS_Tarot_00_Fool.jpg",
    "major_01": "RWS_Tarot_01_Magician.jpg",
    "major_02": "RWS_Tarot_02_High_Priestess.jpg",
    "major_03": "RWS_Tarot_03_Empress.jpg",
    "major_04": "RWS_Tarot_04_Emperor.jpg",
    "major_05": "RWS_Tarot_05_Hierophant.jpg",
    "major_06": "RWS_Tarot_06_Lovers.jpg",
    "major_07": "RWS_Tarot_07_Chariot.jpg",
    "major_08": "RWS_Tarot_08_Strength.jpg",
    "major_09": "RWS_Tarot_09_Hermit.jpg",
    "major_10": "RWS_Tarot_10_Wheel_of_Fortune.jpg",
    "major_11": "RWS_Tarot_11_Justice.jpg",
    "major_12": "RWS_Tarot_12_Hanged_Man.jpg",
    "major_13": "RWS_Tarot_13_Death.jpg",
    "major_14": "RWS_Tarot_14_Temperance.jpg",
    "major_15": "RWS_Tarot_15_Devil.jpg",
    "major_16": "RWS_Tarot_16_Tower.jpg",
    "major_17": "RWS_Tarot_17_Star.jpg",
    "major_18": "RWS_Tarot_18_Moon.jpg",
    "major_19": "RWS_Tarot_19_Sun.jpg",
    "major_20": "RWS_Tarot_20_Judgement.jpg",
    "major_21": "RWS_Tarot_21_World.jpg",
}

SUIT_FILES = {"wands": "Wands", "cups": "Cups", "swords": "Swords", "pentacles": "Pents"}
RANK_NUMBERS = {"page": 11, "knight": 12, "queen": 13, "king": 14}


def commons_filename(card_id: str) -> str:
    if card_id in MAJOR_FILES:
        return MAJOR_FILES[card_id]
    suit, rank = card_id.split("_")
    number = RANK_NUMBERS.get(rank) or int(rank)
    return f"{SUIT_FILES[suit]}{number:02d}.jpg"


def fetch(url: str) -> bytes:
    """Качает с ретраями: Commons агрессивно отвечает 429 на серии запросов."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or attempt == MAX_ATTEMPTS:
                raise
            delay = int(exc.headers.get("Retry-After") or 0) or 15 * attempt
            print(f"  429, жду {delay}с (попытка {attempt}/{MAX_ATTEMPTS})")
            time.sleep(delay)
    raise RuntimeError("unreachable")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    data = json.loads(CARDS_JSON.read_text(encoding="utf-8"))
    failed: list[str] = []

    for card in data["cards"]:
        card_id = card["id"]
        target = OUT_DIR / f"{card_id}.jpg"
        if not target.exists():
            url = FILEPATH_URL.format(name=commons_filename(card_id))
            try:
                payload = fetch(url)
            except Exception as exc:  # noqa: BLE001 — отчёт по всем ошибкам в конце
                print(f"FAIL {card_id}: {url} -> {exc}")
                failed.append(card_id)
                continue
            if len(payload) < 5000 or payload[:3] != b"\xff\xd8\xff":
                print(f"FAIL {card_id}: not a JPEG ({len(payload)} bytes)")
                failed.append(card_id)
                continue
            target.write_bytes(payload)
            print(f"OK   {card_id} ({len(payload) // 1024} KiB)")
            time.sleep(2.0)
        card["image_path"] = f"assets/cards/{card_id}.jpg"

    if failed:
        print(f"\n{len(failed)} карт не скачано: {', '.join(failed)}")
        return 1

    CARDS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nГотово: {len(data['cards'])} карт, image_path обновлён в cards.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
