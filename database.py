# database.py
import aiosqlite
import datetime

DB_NAME = "tracker.db"


async def init_db():
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS searches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                query TEXT,
                min_price REAL,
                max_price REAL,
                platform TEXT DEFAULT 'all',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS seen_items (
                item_id TEXT,
                search_id INTEGER,
                UNIQUE(item_id, search_id)
            )
        """)
        await db.commit()


# --- ПОШУКИ ---

async def add_search(user_id, query, min_price, max_price):
    async with aiosqlite.connect(DB_NAME) as db:
        # ⚠️ ВАЖЛИВА ЗМІНА: Ми прибрали видалення попередніх записів тут.
        # Тепер функція просто додає новий запис.

        await db.execute(
            "INSERT INTO searches (user_id, query, min_price, max_price) VALUES (?, ?, ?, ?)",
            (user_id, query, min_price, max_price)
        )
        await db.commit()


async def get_all_searches():
    async with aiosqlite.connect(DB_NAME) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM searches") as cursor:
            return await cursor.fetchall()


async def delete_user_searches(user_id):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("DELETE FROM searches WHERE user_id = ?", (user_id,))
        await db.commit()


async def is_item_seen(search_id, item_id):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute("SELECT 1 FROM seen_items WHERE search_id = ? AND item_id = ?",
                              (search_id, item_id)) as cursor:
            return await cursor.fetchone() is not None


async def mark_item_seen(search_id, item_id):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("INSERT OR IGNORE INTO seen_items (search_id, item_id) VALUES (?, ?)", (search_id, item_id))
        await db.commit()


async def has_any_seen_items(search_id):
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute("SELECT 1 FROM seen_items WHERE search_id = ? LIMIT 1", (search_id,)) as cursor:
            return await cursor.fetchone() is not None