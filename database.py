import aiosqlite
from config import DB_PATH

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
        CREATE TABLE IF NOT EXISTS force_channels (
            chat_id INTEGER PRIMARY KEY,
            type TEXT,
            title TEXT,
            username TEXT,
            invite_link TEXT,
            mode TEXT DEFAULT 'join',
            button_name TEXT DEFAULT 'Join',
            auto_approve INTEGER DEFAULT 0,
            required INTEGER DEFAULT 1,
            added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_id TEXT,
            unique_id TEXT,
            type TEXT,
            name TEXT,
            caption TEXT,
            size INTEGER DEFAULT 0,
            mime TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS claim_links (
            token TEXT PRIMARY KEY,
            file_id TEXT,
            one_time INTEGER DEFAULT 0,
            claim_count INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS claims (
            token TEXT,
            user_id INTEGER,
            claimed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(token, user_id)
        );

        CREATE TABLE IF NOT EXISTS user_states (
            user_id INTEGER PRIMARY KEY,
            state TEXT,
            temp_data TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """)
        await db.commit()

# ---------- Users (For Broadcast) ----------
async def add_user(user_id, username):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR IGNORE INTO users (user_id, username)
            VALUES (?, ?)
        """, (user_id, username))
        await db.commit()

async def get_all_users():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id FROM users") as cur:
            rows = await cur.fetchall()
            return [row[0] for row in rows]

# ---------- Force Channels ----------
async def add_force_channel(chat_id, type_, title, username, invite_link,
                            mode="join", button_name="Join", auto_approve=0):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR REPLACE INTO force_channels
            (chat_id, type, title, username, invite_link, mode, button_name, auto_approve)
            VALUES (?,?,?,?,?,?,?,?)
        """, (chat_id, type_, title, username, invite_link, mode, button_name, auto_approve))
        await db.commit()

async def get_force_channels():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM force_channels WHERE required=1") as cur:
            return await cur.fetchall()

async def get_force_channel(chat_id):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM force_channels WHERE chat_id=?", (chat_id,)) as cur:
            return await cur.fetchone()

async def remove_force_channel(chat_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM force_channels WHERE chat_id=?", (chat_id,))
        await db.commit()

# ---------- Files ----------
async def add_file(file_id, unique_id, type_, name, caption, size, mime):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
            INSERT INTO files (file_id, unique_id, type, name, caption, size, mime)
            VALUES (?,?,?,?,?,?,?)
        """, (file_id, unique_id, type_, name, caption, size, mime))
        await db.commit()
        return cur.lastrowid

async def get_all_files():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM files ORDER BY id DESC") as cur:
            return await cur.fetchall()

async def get_file(file_id):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM files WHERE file_id=?", (file_id,)) as cur:
            return await cur.fetchone()

# ---------- Claim Links ----------
async def add_claim_link(token, file_id, one_time=0):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR REPLACE INTO claim_links (token, file_id, one_time)
            VALUES (?,?,?)
        """, (token, file_id, one_time))
        await db.commit()

async def get_claim_link(token):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM claim_links WHERE token=?", (token,)) as cur:
            return await cur.fetchone()

async def increment_claim(token):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE claim_links SET claim_count=claim_count+1 WHERE token=?", (token,))
        await db.commit()

async def log_claim(token, user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT OR IGNORE INTO claims (token, user_id) VALUES (?,?)", (token, user_id))
        await db.commit()

async def has_claimed(token, user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT 1 FROM claims WHERE token=? AND user_id=?", (token, user_id)) as cur:
            return await cur.fetchone() is not None

# ---------- User State ----------
async def set_state(user_id, state, temp_data="{}"):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR REPLACE INTO user_states (user_id, state, temp_data)
            VALUES (?,?,?)
        """, (user_id, state, temp_data))
        await db.commit()

async def get_state(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT state, temp_data FROM user_states WHERE user_id=?", (user_id,)) as cur:
            row = await cur.fetchone()
            return row if row else (None, "{}")

async def clear_state(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM user_states WHERE user_id=?", (user_id,))
        await db.commit()
