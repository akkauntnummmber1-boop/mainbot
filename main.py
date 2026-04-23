import asyncio
import os
import random
from dataclasses import dataclass
from typing import List, Dict, Optional

import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.enums import ChatType
from aiogram.filters import CommandStart
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton

# =========================
# НАСТРОЙКИ
# =========================

BOT_TOKEN = "8004806135:AAENuVKg7tFaYmhjWEDEcZbmUhbA9L0SBlM"

DB_DIR = "data"
DB_PATH = os.path.join(DB_DIR, "players.db")

os.makedirs(DB_DIR, exist_ok=True)

# =========================
# МОДЕЛЬ ДРОПА
# =========================

@dataclass
class LootMessage:
    text: str
    rarity: str


MESSAGES: List[LootMessage] = [
    # common
    LootMessage("Обычное сообщение: сегодня тебе просто повезло на базу.", "common"),
    LootMessage("Обычное сообщение: стандартный дроп без сюрпризов.", "common"),
    LootMessage("Обычное сообщение: спокойно, но приятно.", "common"),
    LootMessage("Обычное сообщение: классика тоже ценится.", "common"),

    # rare
    LootMessage("Редкое сообщение: удача посмотрела в твою сторону.", "rare"),
    LootMessage("Редкое сообщение: уже заметно интереснее.", "rare"),
    LootMessage("Редкое сообщение: хороший дроп, поздравляю.", "rare"),

    # epic
    LootMessage("Эпическое сообщение: это уже серьёзная находка.", "epic"),
    LootMessage("Эпическое сообщение: очень сочный дроп.", "epic"),

    # legendary
    LootMessage("ЛЕГЕНДАРНОЕ сообщение: шанс был мал, но ты его поймал.", "legendary"),
]

RARITY_CHANCES: Dict[str, int] = {
    "common": 70,
    "rare": 20,
    "epic": 8,
    "legendary": 2,
}

RARITY_LABELS: Dict[str, str] = {
    "common": "Обычная",
    "rare": "Редкая",
    "epic": "Эпическая",
    "legendary": "Легендарная",
}

# =========================
# БАЗА ДАННЫХ
# =========================

async def init_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS players (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                opens_count INTEGER DEFAULT 0,
                common_count INTEGER DEFAULT 0,
                rare_count INTEGER DEFAULT 0,
                epic_count INTEGER DEFAULT 0,
                legendary_count INTEGER DEFAULT 0
            )
        """)
        await db.commit()


async def get_or_create_player(
    user_id: int,
    username: Optional[str] = None,
    first_name: Optional[str] = None
) -> Dict:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            SELECT user_id, username, first_name, opens_count, common_count, rare_count, epic_count, legendary_count
            FROM players
            WHERE user_id = ?
        """, (user_id,))
        row = await cursor.fetchone()

        if row is None:
            await db.execute("""
                INSERT INTO players (
                    user_id, username, first_name, opens_count,
                    common_count, rare_count, epic_count, legendary_count
                )
                VALUES (?, ?, ?, 0, 0, 0, 0, 0)
            """, (user_id, username, first_name))
            await db.commit()

            cursor = await db.execute("""
                SELECT user_id, username, first_name, opens_count, common_count, rare_count, epic_count, legendary_count
                FROM players
                WHERE user_id = ?
            """, (user_id,))
            row = await cursor.fetchone()
        else:
            # Обновляем имя и username при каждом взаимодействии
            await db.execute("""
                UPDATE players
                SET username = ?, first_name = ?
                WHERE user_id = ?
            """, (username, first_name, user_id))
            await db.commit()

            cursor = await db.execute("""
                SELECT user_id, username, first_name, opens_count, common_count, rare_count, epic_count, legendary_count
                FROM players
                WHERE user_id = ?
            """, (user_id,))
            row = await cursor.fetchone()

    return {
        "user_id": row[0],
        "username": row[1],
        "first_name": row[2],
        "opens_count": row[3],
        "common_count": row[4],
        "rare_count": row[5],
        "epic_count": row[6],
        "legendary_count": row[7],
    }


async def update_player_drop(user_id: int, rarity: str) -> None:
    if rarity not in ("common", "rare", "epic", "legendary"):
        return

    column = f"{rarity}_count"

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"""
            UPDATE players
            SET opens_count = opens_count + 1,
                {column} = {column} + 1
            WHERE user_id = ?
        """, (user_id,))
        await db.commit()

# =========================
# ЛОГИКА ДРОПА
# =========================

def roll_rarity() -> str:
    roll = random.randint(1, 100)
    current = 0

    for rarity, chance in RARITY_CHANCES.items():
        current += chance
        if roll <= current:
            return rarity

    return "common"


def get_random_message_by_rarity(rarity: str) -> LootMessage:
    filtered = [m for m in MESSAGES if m.rarity == rarity]
    return random.choice(filtered)

# =========================
# КНОПКИ
# =========================

def private_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Кабинет")]
        ],
        resize_keyboard=True
    )

# =========================
# ТЕКСТЫ
# =========================

def build_profile_text(player: Dict) -> str:
    name = player["first_name"] or "Игрок"
    username = f"@{player['username']}" if player["username"] else "нет"

    return (
        f"👤 Профиль игрока\n\n"
        f"Имя: {name}\n"
        f"Username: {username}\n"
        f"ID: {player['user_id']}\n\n"
        f"🎲 Всего открытий: {player['opens_count']}\n\n"
        f"▫ Обычных: {player['common_count']}\n"
        f"🔹 Редких: {player['rare_count']}\n"
        f"🟣 Эпических: {player['epic_count']}\n"
        f"👑 Легендарных: {player['legendary_count']}"
    )

# =========================
# БОТ
# =========================

dp = Dispatcher()


@dp.message(CommandStart())
async def start_handler(message: Message) -> None:
    user = message.from_user
    await get_or_create_player(
        user_id=user.id,
        username=user.username,
        first_name=user.first_name
    )

    await message.answer(
        "Добро пожаловать.\n"
        "Напиши «сооб» для открытия сообщения.\n"
        "Или нажми кнопку ниже.",
        reply_markup=private_keyboard() if message.chat.type == ChatType.PRIVATE else None
    )


@dp.message(F.chat.type == ChatType.PRIVATE, F.text == "Кабинет")
async def cabinet_handler(message: Message) -> None:
    user = message.from_user
    player = await get_or_create_player(
        user_id=user.id,
        username=user.username,
        first_name=user.first_name
    )

    await message.answer(
        build_profile_text(player),
        reply_markup=private_keyboard()
    )


@dp.message(F.text.casefold() == "сооб")
async def drop_handler(message: Message) -> None:
    user = message.from_user

    await get_or_create_player(
        user_id=user.id,
        username=user.username,
        first_name=user.first_name
    )

    rarity = roll_rarity()
    loot = get_random_message_by_rarity(rarity)

    await update_player_drop(user.id, rarity)

    await message.answer(
        f"🎉 Тебе выпало сообщение!\n\n"
        f"Редкость: {RARITY_LABELS[rarity]}\n"
        f"Текст: {loot.text}"
    )


@dp.message(F.chat.type == ChatType.PRIVATE)
async def private_fallback(message: Message) -> None:
    await message.answer(
        "Доступные действия:\n"
        "— напиши «сооб»\n"
        "— нажми «Кабинет»",
        reply_markup=private_keyboard()
    )

# =========================
# ЗАПУСК
# =========================

async def main() -> None:
    await init_db()
    bot = Bot(token=BOT_TOKEN)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())