import asyncio
import logging
import secrets
import json
import os
import aiosqlite
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, Router, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import (
    Message, CallbackQuery, ChatJoinRequest,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from aiogram.filters import Command, CommandStart, CommandObject
from aiogram.exceptions import TelegramForbiddenError

# ================= CONFIG =================
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x]
DB_PATH = os.getenv("DB_PATH", "bot.db")

logging.basicConfig(level=logging.INFO)
router = Router()

def is_admin(uid): return uid in ADMIN_IDS

# ================= DATABASE =================
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
        CREATE TABLE IF NOT EXISTS force_channels (chat_id INTEGER PRIMARY KEY, type TEXT, title TEXT, username TEXT, invite_link TEXT, mode TEXT DEFAULT 'join', button_name TEXT DEFAULT 'Join', auto_approve INTEGER DEFAULT 0, required INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS files (id INTEGER PRIMARY KEY AUTOINCREMENT, file_id TEXT, unique_id TEXT, type TEXT, name TEXT, caption TEXT, size INTEGER DEFAULT 0, mime TEXT);
        CREATE TABLE IF NOT EXISTS claim_links (token TEXT PRIMARY KEY, file_id TEXT, one_time INTEGER DEFAULT 0, claim_count INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS claims (token TEXT, user_id INTEGER, UNIQUE(token, user_id));
        CREATE TABLE IF NOT EXISTS user_states (user_id INTEGER PRIMARY KEY, state TEXT, temp_data TEXT);
        CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, username TEXT, joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
        """)
        await db.commit()

async def add_user(user_id, username):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT OR IGNORE INTO users (user_id, username) VALUES (?,?)", (user_id, username))
        await db.commit()

async def get_all_users():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id FROM users") as cur: return [r[0] for r in await cur.fetchall()]

async def add_force_channel(chat_id, type_, title, username, invite_link, mode="join", button_name="Join", auto_approve=0):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT OR REPLACE INTO force_channels (chat_id, type, title, username, invite_link, mode, button_name, auto_approve) VALUES (?,?,?,?,?,?,?,?)", (chat_id, type_, title, username, invite_link, mode, button_name, auto_approve))
        await db.commit()

async def get_force_channels():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM force_channels WHERE required=1") as cur: return await cur.fetchall()

async def get_force_channel(chat_id):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM force_channels WHERE chat_id=?", (chat_id,)) as cur: return await cur.fetchone()

async def add_file(file_id, unique_id, type_, name, caption, size, mime):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("INSERT INTO files (file_id, unique_id, type, name, caption, size, mime) VALUES (?,?,?,?,?,?,?)", (file_id, unique_id, type_, name, caption, size, mime))
        await db.commit()
        return cur.lastrowid

async def get_all_files():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM files ORDER BY id DESC") as cur: return await cur.fetchall()

async def get_file(file_id):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM files WHERE file_id=?", (file_id,)) as cur: return await cur.fetchone()

async def add_claim_link(token, file_id, one_time=0):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT OR REPLACE INTO claim_links (token, file_id, one_time) VALUES (?,?,?)", (token, file_id, one_time))
        await db.commit()

async def get_claim_link(token):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM claim_links WHERE token=?", (token,)) as cur: return await cur.fetchone()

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
        async with db.execute("SELECT 1 FROM claims WHERE token=? AND user_id=?", (token, user_id)) as cur: return await cur.fetchone() is not None

async def set_state(user_id, state, temp_data="{}"):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT OR REPLACE INTO user_states (user_id, state, temp_data) VALUES (?,?,?)", (user_id, state, temp_data))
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

# ================= KEYBOARDS =================
def admin_panel_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Add Force Sub", callback_data="admin:fs:add")],
        [InlineKeyboardButton(text="📋 List Force Sub", callback_data="admin:fs:list")],
        [InlineKeyboardButton(text="📦 Store File", callback_data="admin:store")],
        [InlineKeyboardButton(text="🔗 Generate Link", callback_data="admin:link:generate")],
        [InlineKeyboardButton(text="📨 Broadcast", callback_data="admin:broadcast")],
    ])

def mode_select_kb(chat_id):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🌐 Join Mode", callback_data=f"admin:fs:mode:join:{chat_id}")], [InlineKeyboardButton(text="🔒 Request Mode", callback_data=f"admin:fs:mode:request:{chat_id}")]])

def auto_approve_kb(chat_id, mode):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Auto Approve ON", callback_data=f"admin:fs:auto:on:{chat_id}:{mode}")], [InlineKeyboardButton(text="❌ Auto Approve OFF", callback_data=f"admin:fs:auto:off:{chat_id}:{mode}")]])

def cancel_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Cancel", callback_data="admin:cancel")]])

def force_sub_kb(channels):
    buttons = []
    for ch in channels:
        chat_id, type_, title, username, invite_link, mode, button_name, auto_approve, required, _ = ch
        label = f"{'🌐' if type_=='channel' else '💬' if type_=='group' else '🔒'} {button_name}"
        url = invite_link or (f"https://t.me/{username}" if username else None)
        if url: buttons.append([InlineKeyboardButton(text=label, url=url)])
    buttons.append([InlineKeyboardButton(text="✅ I Joined — Verify", callback_data="user:verify")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def files_select_kb(files):
    buttons = []
    for f in files[:20]: buttons.append([InlineKeyboardButton(text=f"📄 {f[4][:40]}", callback_data=f"admin:link:select:{f[1]}")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def copy_link_kb(link):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📋 Copy Link", url=f"https://t.me/share/url?url={link}")], [InlineKeyboardButton(text="🔙 Admin Panel", callback_data="admin:panel")]])

# ================= HELPERS =================
async def check_force_sub(bot: Bot, user_id: int) -> list:
    channels = await get_force_channels()
    missing = []
    for ch in channels:
        chat_id = ch[0]
        try:
            member = await bot.get_chat_member(chat_id, user_id)
            if member.status not in ("member", "administrator", "creator"): missing.append(ch)
        except Exception: missing.append(ch)
    return missing

async def deliver_file(bot: Bot, chat_id: int, file_row):
    _, file_id, unique_id, type_, name, caption, size, mime = file_row
    if type_ == "text": return await bot.send_message(chat_id, caption or name)
    if type_ == "photo": return await bot.send_photo(chat_id, file_id, caption=name)
    if type_ == "video": return await bot.send_video(chat_id, file_id, caption=name)
    if type_ == "audio": return await bot.send_audio(chat_id, file_id, caption=name)
    if type_ == "voice": return await bot.send_voice(chat_id, file_id)
    if type_ == "sticker": return await bot.send_sticker(chat_id, file_id)
    if type_ == "animation": return await bot.send_animation(chat_id, file_id, caption=name)
    return await bot.send_document(chat_id, file_id, caption=name)

# ================= JOIN REQUEST =================
@router.chat_join_request()
async def join_request_handler(request: ChatJoinRequest, bot: Bot):
    chat_id = request.chat.id
    user_id = request.from_user.id
    fc = await get_force_channel(chat_id)
    if fc and fc[5] == "request" and fc[7] == 1:
        try:
            await bot.approve_chat_join_request(chat_id, user_id)
            await bot.send_message(user_id, "✅ Request auto-approved!\nএখন <b>Verify</b> চাপো।", reply_markup=force_sub_kb(await get_force_channels()))
        except Exception as e: logging.error(f"Auto approve error: {e}")

# ================= ADMIN PANEL =================
@router.message(Command("admin"))
async def cmd_admin(msg: Message):
    if not is_admin(msg.from_user.id): return await msg.answer("❌ Access denied")
    await msg.answer("⚙️ <b>Admin Panel</b>", reply_markup=admin_panel_kb())

@router.callback_query(F.data == "admin:panel")
async def back_panel(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    await clear_state(cb.from_user.id)
    await cb.message.edit_text("⚙️ <b>Admin Panel</b>", reply_markup=admin_panel_kb())

@router.callback_query(F.data == "admin:cancel")
async def cancel(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    await clear_state(cb.from_user.id)
    await cb.message.edit_text("❌ Cancelled", reply_markup=admin_panel_kb())

# ================= BROADCAST =================
@router.callback_query(F.data == "admin:broadcast")
async def broadcast_start(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    await set_state(cb.from_user.id, "BROADCAST")
    await cb.message.edit_text("📨 <b>Broadcast</b>\n\nযে মেসেজটি সব ইউজারকে পাঠাতে চাও, সেটি এখানে পাঠাও:", reply_markup=cancel_kb())

@router.message(F.content_type.in_({"text", "photo", "video", "document"}))
async def broadcast_send(msg: Message, bot: Bot):
    if not is_admin(msg.from_user.id): return
    state, _ = await get_state(msg.from_user.id)
    if state != "BROADCAST": return

    users = await get_all_users()
    total = len(users)
    if total == 0:
        await clear_state(msg.from_user.id)
        return await msg.answer("❌ কোনো ইউজার পাওয়া যায়নি।", reply_markup=admin_panel_kb())

    status_msg = await msg.answer(f"⏳ Broadcasting started to {total} users...")
    success, failed = 0, 0
    for user_id in users:
        try:
            await msg.copy_to(chat_id=user_id)
            success += 1
        except TelegramForbiddenError: failed += 1
        except Exception: failed += 1
        await asyncio.sleep(0.05)

    await clear_state(msg.from_user.id)
    await status_msg.edit_text(f"✅ <b>Broadcast Finished!</b>\n\n👥 Total: {total}\n✅ Sent: {success}\n❌ Failed: {failed}", reply_markup=admin_panel_kb())

# ================= FORCE SUB ADD (FIXED) =================
@router.callback_query(F.data == "admin:fs:add")
async def fs_add(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    await set_state(cb.from_user.id, "ADD_FS_WAITING_MSG")
    await cb.message.edit_text("📢 <b>Add Force Sub</b>\n\nChannel/GC থেকে <b>১টা message forward</b> করো bot-কে:\n(অথবা @username দাও)", reply_markup=cancel_kb())

# Filter removed, will catch anything admin sends
@router.message()
async def fs_receive_chat(msg: Message, bot: Bot):
    if not is_admin(msg.from_user.id): return
    state, _ = await get_state(msg.from_user.id)
    if state != "ADD_FS_WAITING_MSG": return

    chat_id, chat_type, title, username, invite_link = None, None, None, None, None
    
    if msg.forward_from_chat:
        fc = msg.forward_from_chat
        chat_id = fc.id
        chat_type = "channel" if fc.type == "channel" else "group"
        title = fc.title
        username = fc.username
    elif msg.text:
        text = msg.text.strip()
        if text.startswith("@"):
            uname = text[1:]
        elif "t.me/" in text:
            uname = text.split("/")[-1]
        else:
            return await msg.answer("❌ ফরওয়ার্ড করো অথবা @username দাও।")
            
        try:
            chat = await bot.get_chat(f"@{uname}")
            chat_id, chat_type, title, username = chat.id, "channel" if chat.type == "channel" else "group", chat.title, chat.username
        except Exception: 
            return await msg.answer("❌ Chat পাওয়া যায়নি।")
    else:
        return await msg.answer("❌ শুধু মেসেজ ফরওয়ার্ড করো অথবা @username দাও।")

    try:
        me = await bot.get_chat_member(chat_id, (await bot.me()).id)
        if me.status not in ("administrator", "creator"): return await msg.answer("❌ Bot কে admin বানাও।")
    except Exception: return await msg.answer("❌ Chat verify করা যায়নি।")

    if not username:
        try: invite_link = (await bot.create_chat_invite_link(chat_id)).invite_link
        except Exception: return await msg.answer("❌ Invite link তৈরি করা যায়নি।")

    await set_state(msg.from_user.id, "ADD_FS_MODE_SELECT", json.dumps({"chat_id": chat_id, "type": chat_type, "title": title, "username": username, "invite_link": invite_link}))
    await msg.answer(f"✅ Detected: <b>{title}</b>\nType: {chat_type}\n\nMode select করো:", reply_markup=mode_select_kb(chat_id))

@router.callback_query(F.data.startswith("admin:fs:mode:"))
async def fs_mode(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    mode = cb.data.split(":")[3]
    _, temp = await get_state(cb.from_user.id)
    data = json.loads(temp); data["mode"] = mode
    await set_state(cb.from_user.id, "ADD_FS_BUTTON_NAME", json.dumps(data))
    await cb.message.edit_text(f"Mode: <b>{mode}</b>\n\nButton name দাও:")

@router.message()
async def fs_button_name(msg: Message):
    if not is_admin(msg.from_user.id): return
    state, temp = await get_state(msg.from_user.id)
    if state != "ADD_FS_BUTTON_NAME": return
    data = json.loads(temp); data["button_name"] = msg.text.strip()[:40]
    await set_state(msg.from_user.id, "ADD_FS_AUTO_APPROVE", json.dumps(data))
    await msg.answer("Auto Approve Request?", reply_markup=auto_approve_kb(data["chat_id"], data["mode"]))

@router.callback_query(F.data.startswith("admin:fs:auto:"))
async def fs_auto(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    action, chat_id, mode = cb.data.split(":")[3:]
    _, temp = await get_state(cb.from_user.id)
    data = json.loads(temp)
    await add_force_channel(int(chat_id), data["type"], data["title"], data["username"], data["invite_link"], mode, data["button_name"], 1 if action == "on" else 0)
    await clear_state(cb.from_user.id)
    await cb.message.edit_text(f"✅ Force Sub Added!\nMode: {mode}", reply_markup=admin_panel_kb())

@router.callback_query(F.data == "admin:fs:list")
async def fs_list(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    channels = await get_force_channels()
    if not channels: return await cb.message.edit_text("📋 Empty.", reply_markup=admin_panel_kb())
    text = "📋 <b>Force Sub List</b>\n\n"
    for ch in channels: text += f"• {ch[2]}\n  Mode: {ch[5]} | Button: {ch[6]} | Auto: {'✅' if ch[7] else '❌'}\n\n"
    await cb.message.edit_text(text, reply_markup=admin_panel_kb())

# ================= STORE FILE =================
@router.callback_query(F.data == "admin:store")
async def store_start(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    await set_state(cb.from_user.id, "STORE_FILE")
    await cb.message.edit_text("📦 <b>Store File</b>\n\nযেকোনো কিছু পাঠাও:", reply_markup=cancel_kb())

@router.message()
async def store_receive(msg: Message):
    if not is_admin(msg.from_user.id): return
    state, _ = await get_state(msg.from_user.id)
    if state != "STORE_FILE": return

    file_id = unique_id = type_ = name = caption = mime = None
    size = 0
    if msg.document: file_id, unique_id, type_, name, mime, size = msg.document.file_id, msg.document.file_unique_id, "document", msg.document.file_name, msg.document.mime_type, msg.document.file_size
    elif msg.video: file_id, unique_id, type_, name, mime, size = msg.video.file_id, msg.video.file_unique_id, "video", msg.video.file_name or "video.mp4", msg.video.mime_type, msg.video.file_size
    elif msg.photo: p = msg.photo[-1]; file_id, unique_id, type_, name, size = p.file_id, p.file_unique_id, "photo", f"photo_{p.file_unique_id}.jpg", p.file_size
    elif msg.audio: file_id, unique_id, type_, name, mime, size = msg.audio.file_id, msg.audio.file_unique_id, "audio", msg.audio.file_name or "audio.mp3", msg.audio.mime_type, msg.audio.file_size
    elif msg.voice: file_id, unique_id, type_, name, size = msg.voice.file_id, msg.voice.file_unique_id, "voice", "voice.ogg", msg.voice.file_size
    elif msg.sticker: file_id, unique_id, type_, name = msg.sticker.file_id, msg.sticker.file_unique_id, "sticker", "sticker.webp"
    elif msg.animation: file_id, unique_id, type_, name, size = msg.animation.file_id, msg.animation.file_unique_id, "animation", msg.animation.file_name or "gif.mp4", msg.animation.file_size
    elif msg.text: type_, caption, name = "text", msg.text, msg.text[:40]
    
    if not type_: return await msg.answer("❌ Unsupported.")

    await add_file(file_id or "", unique_id or "", type_, name or "file", caption or "", size, mime or "")
    await clear_state(msg.from_user.id)
    await msg.answer(f"✅ Stored!\n📝 {name}\nType: {type_}", reply_markup=admin_panel_kb())

# ================= GENERATE LINK =================
@router.callback_query(F.data == "admin:link:generate")
async def link_gen(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    files = await get_all_files()
    if not files: return await cb.message.edit_text("📦 Empty.", reply_markup=admin_panel_kb())
    await cb.message.edit_text("🔗 কোন file-এর link?", reply_markup=files_select_kb(files))

@router.callback_query(F.data.startswith("admin:link:select:"))
async def link_select(cb: CallbackQuery, bot: Bot):
    if not is_admin(cb.from_user.id): return
    file_id = cb.data.split(":", 3)[3]
    token = secrets.token_urlsafe(6)
    await add_claim_link(token, file_id)
    bot_info = await bot.me()
    link = f"https://t.me/{bot_info.username}?start=claim_{token}"
    await cb.message.edit_text(f"🔗 <b>Link generated!</b>\n\n<code>{link}</code>", reply_markup=copy_link_kb(link))

# ================= USER PANEL =================
async def handle_plain_start(msg: Message, bot: Bot):
    await add_user(msg.from_user.id, msg.from_user.username or "")
    missing = await check_force_sub(bot, msg.from_user.id)
    if missing: return await msg.answer("🔒 <b>Bot ব্যবহার করতে join করো:</b>", reply_markup=force_sub_kb(missing))
    await msg.answer("✅ <b>You are joined!</b>\n\nএখন bot ব্যবহার করতে পারবে।")

@router.message(CommandStart(deep_link=True))
async def start_deeplink(msg: Message, command: CommandObject, bot: Bot):
    await add_user(msg.from_user.id, msg.from_user.username or "")
    args = command.args or ""
    if args.startswith("claim_"):
        token = args[6:]
        link = await get_claim_link(token)
        if not link: return await msg.answer("❌ Invalid link.")
        file_row = await get_file(link[1])
        if not file_row: return await msg.answer("❌ File পাওয়া যায়নি।")
        missing = await check_force_sub(bot, msg.from_user.id)
        if missing: return await msg.answer("🔒 <b>File পেতে join করো:</b>", reply_markup=force_sub_kb(missing))
        if await has_claimed(token, msg.from_user.id): return await msg.answer("ℹ️ তুমি ইতিমধ্যে claim করেছ। File আবার দিচ্ছি...")
        await deliver_file(bot, msg.chat.id, file_row)
        await log_claim(token, msg.from_user.id)
        await increment_claim(token)
        return
    await handle_plain_start(msg, bot)

@router.message(CommandStart())
async def start_plain(msg: Message, bot: Bot):
    await handle_plain_start(msg, bot)

@router.callback_query(F.data == "user:verify")
async def user_verify(cb: CallbackQuery, bot: Bot):
    missing = await check_force_sub(bot, cb.from_user.id)
    if missing: return await cb.answer("❌ এখনো join করনি!", show_alert=True)
    await cb.message.edit_text("✅ <b>You are joined!</b>\n\nএখন bot ব্যবহার করতে পারবে।")

# ================= MAIN =================
async def main():
    await init_db()
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    print("🤖 Bot started...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
