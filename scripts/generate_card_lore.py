"""Одноразовая генерация базы знаний карт tarot/card_lore.json через OpenAI.

Для каждой из 78 карт колоды Райдера—Уэйта запрашивает у сильной модели
(env LORE_MODEL, по умолчанию gpt-5) подробную справку: символика изображения,
стихия/астрология/нумерология, архетип, теневая сторона, ракурс совета и
значения по пяти сферам (общие/любовь/карьера/деньги/духовность) в прямом
и перевёрнутом положении. Structured output (json_schema) — парсинг не падает.

Скрипт резюмируемый: карты, уже присутствующие в card_lore.json, пропускаются;
файл дописывается после каждой карты. Результат коммитится как статический
JSON — в рантайме ничего не генерируется.

Запуск: OPENAI_API_KEY=... python scripts/generate_card_lore.py
        (ключ также подхватывается из .env в корне проекта)
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from openai import AsyncOpenAI
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
CARDS_JSON = ROOT / "tarot" / "cards.json"
LORE_JSON = ROOT / "tarot" / "card_lore.json"

MODEL = os.environ.get("LORE_MODEL", "gpt-5")
CONCURRENCY = 4
MAX_ATTEMPTS = 3


class DomainMeaning(BaseModel):
    upright: str = Field(min_length=40)
    reversed: str = Field(min_length=40)


class Domains(BaseModel):
    general: DomainMeaning
    love: DomainMeaning
    career: DomainMeaning
    money: DomainMeaning
    spirituality: DomainMeaning


class CardLoreModel(BaseModel):
    imagery: str = Field(min_length=80)
    element: str = Field(min_length=2)
    astrology: str = Field(min_length=2)
    numerology: str = Field(min_length=2)
    archetype: str = Field(min_length=2)
    shadow: str = Field(min_length=40)
    advice_angle: str = Field(min_length=20)
    domains: Domains


SYSTEM = """\
Ты — экспертный таролог и историк колоды Райдера—Уэйта (Rider–Waite–Smith, 1909).
Ты составляешь справочную статью о карте для базы знаний профессионального
таролога. Пиши на русском, точно и содержательно, без воды и без обращения
к читателю. Опирайся на классическую иконографию Памелы Колман Смит и
традицию Golden Dawn (соответствия стихий и астрологии).

Требования к полям:
- imagery: 2–3 предложения — что изображено на карте и что означают ключевые
  символы (конкретные детали сцены: фигуры, предметы, цвета, пейзаж).
- element: стихия карты одним словом (огонь/вода/воздух/земля; для старших
  арканов — стихия или планета по Golden Dawn).
- astrology: астрологическое соответствие (знак, планета или их сочетание).
- numerology: число карты и его краткий смысл (например «7 — испытание, выбор»).
- archetype: архетип карты в 2–5 словах.
- shadow: 1–2 предложения о теневой стороне карты (как её энергия искажается).
- advice_angle: 1 предложение — как эта карта советует действовать.
- domains: для каждой из 5 сфер (general, love, career, money, spirituality)
  по 2–3 предложения для прямого (upright) и перевёрнутого (reversed)
  положения. Конкретно и практично, без общих фраз «возможны перемены».\
"""

USER_TEMPLATE = """\
Карта: {name_ru} ({name_en}). Аркан: {arcana}{suit_part}.
Канонические ключевые слова (прямое): {upright}.
Канонические ключевые слова (перевёрнутое): {reversed}.

Составь справочную статью по схеме. Ключевые слова используй как якоря смысла,
но не ограничивайся ими."""


def load_existing() -> dict[str, dict]:
    if LORE_JSON.exists():
        return json.loads(LORE_JSON.read_text(encoding="utf-8"))
    return {}


def save(lore: dict[str, dict]) -> None:
    LORE_JSON.write_text(
        json.dumps(lore, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def api_key() -> str:
    if key := os.environ.get("OPENAI_API_KEY"):
        return key
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("OPENAI_API_KEY="):
                return line.split("=", 1)[1].strip()
    sys.exit("OPENAI_API_KEY не найден ни в окружении, ни в .env")


async def generate_card(client: AsyncOpenAI, card: dict) -> dict:
    suit_part = f", масть {card['suit']}" if card.get("suit") else ""
    user = USER_TEMPLATE.format(
        name_ru=card["name_ru"],
        name_en=card["name_en"],
        arcana="старший" if card["arcana"] == "major" else "младший",
        suit_part=suit_part,
        upright=card["upright"],
        reversed=card["reversed"],
    )
    last_error: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = await client.responses.parse(
                model=MODEL,
                instructions=SYSTEM,
                input=user,
                text_format=CardLoreModel,
                reasoning={"effort": "high"},
                max_output_tokens=16000,
            )
            parsed = response.output_parsed
            if parsed is None:
                raise RuntimeError("empty parsed output")
            return parsed.model_dump()
        except Exception as e:  # noqa: BLE001 - одноразовый скрипт, ретраим всё
            last_error = e
            print(f"  ! {card['id']} попытка {attempt}: {type(e).__name__}: {e}")
            await asyncio.sleep(2 * attempt)
    raise RuntimeError(f"{card['id']}: не удалось после {MAX_ATTEMPTS} попыток") from last_error


async def main() -> None:
    cards = json.loads(CARDS_JSON.read_text(encoding="utf-8"))["cards"]
    lore = load_existing()
    todo = [c for c in cards if c["id"] not in lore]
    print(f"Карт всего: {len(cards)}, уже готово: {len(lore)}, к генерации: {len(todo)}")
    if not todo:
        return

    client = AsyncOpenAI(api_key=api_key(), timeout=300.0)
    sem = asyncio.Semaphore(CONCURRENCY)
    lock = asyncio.Lock()
    done = 0

    async def worker(card: dict) -> None:
        nonlocal done
        async with sem:
            entry = await generate_card(client, card)
        async with lock:
            lore[card["id"]] = entry
            save(lore)  # пишем после каждой карты — обрыв не теряет прогресс
            done += 1
            print(f"  ✓ {card['id']} {card['name_ru']} ({done}/{len(todo)})")

    await asyncio.gather(*(worker(c) for c in todo))
    print(f"Готово: {len(lore)} карт в {LORE_JSON}")


if __name__ == "__main__":
    asyncio.run(main())
