# main.py
import asyncio
import logging
import json
import random

# 👇 ВИПРАВЛЕНО: Правильний імпорт для твоєї версії
from aiogram.client.bot import DefaultBotProperties

from aiogram import Bot, Dispatcher, types, F, BaseMiddleware
from aiogram.filters import Command
from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    WebAppInfo, InlineKeyboardMarkup, InlineKeyboardButton, Message
)

import config
import scrapers
import database

# Налаштування логування
logging.basicConfig(level=logging.INFO)

# 👇 Ініціалізація бота з глобальним HTML (для жирного шрифту)
bot = Bot(
    token=config.BOT_TOKEN,
    default=DefaultBotProperties(parse_mode="HTML")
)

dp = Dispatcher()


# --- 👮‍♂️ ОХОРОНЕЦЬ (MIDDLEWARE) ---
class AdminProtectionMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user_id = event.from_user.id

        # Перевірка на адміна
        if user_id in config.ADMIN_IDS:
            return await handler(event, data)
        else:
            if isinstance(event, Message):
                await event.answer(
                    "⛔ <b>Доступ заборонено!</b>\nЦе приватний бот.\nЗверніться до власника для доступу.")
            return


# --- МЕНЮ ---
main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📱 Налаштувати пошук", web_app=WebAppInfo(url=config.WEBAPP_URL))],
        [KeyboardButton(text="🛑 Зупинити все")]
    ],
    resize_keyboard=True
)


# --- КОМАНДИ ---
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    await database.init_db()
    await message.answer(
        "👋 <b>Привіт! Це твій eBay Tracker.</b>\n\n"
        "Я моніторю нові товари за твоїми фільтрами у всьому світі.\n"
        "Натисни кнопку <b>'📱 Налаштувати пошук'</b>, щоб почати.\n",
        reply_markup=main_menu
    )


# --- ОБРОБКА ДАНИХ З WEBAPP ---
@dp.message(F.web_app_data)
async def process_webapp_data(message: types.Message):
    user_id = message.from_user.id
    try:
        data_list = json.loads(message.web_app_data.data)
        await database.delete_user_searches(user_id)

        text_report = "✅ <b>Список фільтрів оновлено!</b>\n\n"
        for item in data_list:
            query = item['query']
            min_p = item['min_price']
            max_p = item['max_price']

            await database.add_search(user_id, query, min_p, max_p)

            if (min_p is not None and min_p != "") and (max_p is not None and max_p != ""):
                price_str = f"{min_p}-{max_p}$"
            elif min_p is not None and min_p != "" and min_p != 0:
                price_str = f"від {min_p}$"
            elif max_p is not None and max_p != "":
                price_str = f"до {max_p}$"
            else:
                price_str = "будь-яка"

            text_report += f"🔎 <b>{query}</b> (Ціна: {price_str})\n"

        text_report += "\n🚀 Моніторинг запущено! Очікуй на перші результати з фото."
        await message.answer(text_report, reply_markup=main_menu)
    except Exception as e:
        logging.error(f"WebApp Error: {e}")
        await message.answer("❌ Помилка обробки даних.")


@dp.message(F.text == "🛑 Зупинити все")
@dp.message(Command("stop"))
async def stop_search(message: types.Message):
    await database.delete_user_searches(message.from_user.id)
    await message.answer("🛑 Всі активні пошуки видалено.", reply_markup=main_menu)


# --- ФОНОВИЙ ЦИКЛ МОНІТОРИНГУ ---
async def monitoring_loop():
    await database.init_db()
    print("\n🚀 БОТ ПРАЦЮЄ В РЕЖИМІ СНАЙПЕРА (Ліміт 15)\n")

    while True:
        searches = await database.get_all_searches()
        if not searches:
            print("💤 Пошуків у базі немає. Чекаю...")
            await asyncio.sleep(20)
            continue

        print(f"\n🔄 [ЦИКЛ] Починаю перевірку {len(searches)} запитів...")

        for search in searches:
            search_id = search['id']
            user_id = search['user_id']
            query = search['query']

            # Перевірка адміна
            if user_id not in config.ADMIN_IDS:
                continue

            print(f"   🔎 [Запит ID: {search_id}] Перевірка: '{query}'")

            try:
                found_items = await asyncio.wait_for(
                    scrapers.check_ebay(query, search['min_price'], search['max_price']),
                    timeout=160
                )

                if not found_items:
                    print(f"      ℹ️ Товарів за запитом '{query}' не знайдено.")
                    continue

                new_count = 0
                is_first_run = not await database.has_any_seen_items(search_id)

                if is_first_run:
                    print(f"      📥 [ПЕРШИЙ СТАРТ] Надсилаю 15 свіжих позицій для '{query}'...")

                for item in found_items:
                    item_id = str(item['id'])

                    if not await database.is_item_seen(search_id, item_id):
                        new_count += 1
                        status_tag = "[START]" if is_first_run else "[NEW]"
                        print(f"      🆕 {status_tag} {item['title'][:40]}...")

                        caption = (
                            f"📦 <b>{item['title']}</b>\n\n"
                            f"💰 Ціна: <code>{item['price']}</code>\n"
                            f"📍 Країна: <i>{item.get('location', 'eBay')}</i>\n"
                            f"🏢 Платформа: <b>{item['platform']}</b>"
                        )

                        kb = InlineKeyboardMarkup(
                            inline_keyboard=[[InlineKeyboardButton(text="🔗 Відкрити на eBay", url=item['link'])]]
                        )

                        try:
                            if item.get('image') and item['image'].startswith('http'):
                                await bot.send_photo(
                                    user_id,
                                    photo=item['image'],
                                    caption=caption,
                                    reply_markup=kb
                                )
                            else:
                                await bot.send_message(
                                    user_id,
                                    text=caption,
                                    reply_markup=kb
                                )

                            await database.mark_item_seen(search_id, item_id)
                            await asyncio.sleep(0.5)

                        except Exception as send_error:
                            print(f"      ⚠️ Помилка відправки повідомлення: {send_error}")

                if new_count == 0:
                    print(f"      ✔️ Нових оголошень для '{query}' немає.")
                else:
                    print(f"      ✅ Успішно опрацьовано: {new_count}")

            except asyncio.TimeoutError:
                print(f"      ❌ ТАЙМАУТ: eBay не відповів вчасно на запит '{query}'")
            except Exception as e:
                print(f"      🔥 ПОМИЛКА циклу моніторингу: {e}")

            await asyncio.sleep(5)

        print(f"\n⏳ Коло завершено. Очікування {config.CHECK_INTERVAL} сек...")
        await asyncio.sleep(config.CHECK_INTERVAL)


async def main():
    dp.message.middleware(AdminProtectionMiddleware())
    asyncio.create_task(monitoring_loop())
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.info("Бот зупинений.")