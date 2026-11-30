import asyncio
import logging
import secrets
import json
from aiogram import Bot, Dispatcher, Router, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import Message, CallbackQuery, ChatJoinRequest, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command, CommandStart, CommandObject
from aiogram.exceptions import TelegramForbiddenError

from config import BOT_TOKEN, ADMIN_IDS
import database as db
from keyboards import (admin_panel_kb, mode_select_kb, auto_approve_kb,
                       cancel_kb, files_select_kb, copy_link_kb, force_sub_kb)

logging.basicConfig(level=logging.INFO)
router = Router()

# ================= UTILS =================
def is_admin(uid): 
    return uid in ADMIN_IDS

async def check_force_sub(bot: Bot, user_id: int) -> list:
    channels = await db.get_force_channels()
    missing = []
    for ch in channels:
        chat_id = ch[0]
        try:
            member = await bot.get_chat_member(chat_id, user_id)
            if member.status not in ("member", "administrator", "creator"):
                missing.append(ch)
        except Exception:
            missing.append(ch)
    return missing

async def deliver_file(bot: Bot, chat_id: int, file_row):
    _, file_id, unique_id, type_, name, caption, size, mime, _ = file_row
    if type_ == "text":
        return await bot.send_message(chat_id, caption or name)
    if type_ == "photo":
        return await bot.send_photo(chat_id, file_id, caption=name)
    if type_ == "video":
        return await bot.send_video(chat_id, file_id, caption=name)
    if type_ == "audio":
        return await bot.send_audio(chat_id, file_id, caption=name)
    if type_ == "voice":
        return await bot.send_voice(chat_id, file_id)
    if type_ == "sticker":
        return await bot.send_sticker(chat_id, file_id)
    if type_ == "animation":
        return await bot.send_animation(chat_id, file_id, caption=name)
    return await bot.send_document(chat_id, file_id, caption=name)

# ================= JOIN REQUEST =================
@router.chat_join_request()
async def join_request_handler(request: ChatJoinRequest, bot: Bot):
    chat_id = request.chat.id
    user_id = request.from_user.id
    fc = await db.get_force_channel(chat_id)
    if fc and fc[5] == "request" and fc[7] == 1:
        try:
            await bot.approve_chat_join_request(chat_id, user_id)
            await bot.send_message(
                user_id,
                "✅ Request auto-approved!\nএখন <b>Verify</b> চাপো।",
                reply_markup=force_sub_kb(await db.get_force_channels())
            )
        except Exception as e:
            logging.error(f"Auto approve error: {e}")

# ================= ADMIN PANEL =================
@router.message(Command("admin"))
async def cmd_admin(msg: Message):
    if not is_admin(msg.from_user.id):
        return await msg.answer("❌ Access denied")
    await msg.answer("⚙️ <b>Admin Panel</b>", reply_markup=admin_panel_kb())

@router.callback_query(F.data == "admin:panel")
async def back_panel(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    await db.clear_state(cb.from_user.id) # Clear state on back
    await cb.message.edit_text("⚙️ <b>Admin Panel</b>", reply_markup=admin_panel_kb())

@router.callback_query(F.data == "admin:cancel")
async def cancel(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    await db.clear_state(cb.from_user.id)
    await cb.message.edit_text("❌ Cancelled", reply_markup=admin_panel_kb())

# --- Broadcast ---
@router.callback_query(F.data == "admin:broadcast")
async def broadcast_start(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    await db.set_state(cb.from_user.id, "BROADCAST")
    await cb.message.edit_text(
        "📨 <b>Broadcast</b>\n\nযে মেসেজটি সব ইউজারকে পাঠাতে চাও, সেটি এখানে পাঠাও (Text, Photo, Video যেকোনো কিছু):",
        reply_markup=cancel_kb()
    )

@router.message(F.content_type.in_({"text", "photo", "video", "document"}))
async def broadcast_send(msg: Message, bot: Bot):
    if not is_admin(msg.from_user.id): return
    state, _ = await db.get_state(msg.from_user.id)
    if state != "BROADCAST": return

    users = await db.get_all_users()
    total = len(users)
    if total == 0:
        await db.clear_state(msg.from_user.id)
        return await msg.answer("❌ কোনো ইউজার পাওয়া যায়নি।", reply_markup=admin_panel_kb())

    status_msg = await msg.answer(f"⏳ Broadcasting started to {total} users...")
    success, failed = 0, 0

    for user_id in users:
        try:
            await msg.copy_to(chat_id=user_id)
            success += 1
        except TelegramForbiddenError:
            failed += 1 # Bot blocked by user
        except Exception:
            failed += 1
        await asyncio.sleep(0.05) # Flood wait avoid

    await db.clear_state(msg.from_user.id)
    await status_msg.edit_text(
        f"✅ <b>Broadcast Finished!</b>\n\n"
        f"👥 Total Users: {total}\n"
        f"✅ Sent: {success}\n"
        f"❌ Failed (Blocked): {failed}",
        reply_markup=admin_panel_kb()
    )

# --- Add Force Sub ---
@router.callback_query(F.data == "admin:fs:add")
async def fs_add(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    await db.set_state(cb.from_user.id, "ADD_FS_WAITING_MSG")
    await cb.message.edit_text(
        "📢 <b>Add Force Sub</b>\n\nChannel/GC থেকে <b>১টা message forward</b> করো bot-কে।\n(অথবা channel-এর username দাও)",
        reply_markup=cancel_kb()
    )

@router.message(F.forward_from_chat | F.text.regexp(r"^@\w+|^https://t\.me/"))
async def fs_receive_chat(msg: Message, bot: Bot):
    if not is_admin(msg.from_user.id): return
    state, _ = await db.get_state(msg.from_user.id)
    if state != "ADD_FS_WAITING_MSG": return

    chat_id, chat_type, title, username, invite_link = None, None, None, None, None
    if msg.forward_from_chat:
        fc = msg.forward_from_chat
        chat_id = fc.id
        chat_type = "channel" if fc.type == "channel" else "group"
        title = fc.title
        username = fc.username
    else:
        text = msg.text.strip()
        uname = text.split("/")[-1].lstrip("@")
        try:
            chat = await bot.get_chat(f"@{uname}")
            chat_id = chat.id
            chat_type = "channel" if chat.type == "channel" else "group"
            title = chat.title
            username = chat.username
        except Exception:
            return await msg.answer("❌ Chat পাওয়া যায়নি। আবার চেষ্টা করো।")

    try:
        me = await bot.get_chat_member(chat_id, (await bot.me()).id)
        if me.status not in ("administrator", "creator"):
            return await msg.answer("❌ Bot কে admin বানাও, তারপর আবার দাও।")
    except Exception:
        return await msg.answer("❌ Chat verify করা যায়নি।")

    if not username:
        try:
            invite_link = (await bot.create_chat_invite_link(chat_id)).invite_link
        except Exception:
            return await msg.answer("❌ Invite link তৈরি করা যায়নি।")

    await db.set_state(msg.from_user.id, "ADD_FS_MODE_SELECT", json.dumps({
        "chat_id": chat_id, "type": chat_type,
        "title": title, "username": username, "invite_link": invite_link
    }))
    await msg.answer(
        f"✅ Detected: <b>{title}</b>\nType: {chat_type}\n\nMode select করো:",
        reply_markup=mode_select_kb(chat_id)
    )

@router.callback_query(F.data.startswith("admin:fs:mode:"))
async def fs_mode(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    parts = cb.data.split(":")
    mode = parts[3]
    state, temp = await db.get_state(cb.from_user.id)
    data = json.loads(temp)
    data["mode"] = mode
    await db.set_state(cb.from_user.id, "ADD_FS_BUTTON_NAME", json.dumps(data))
    await cb.message.edit_text(f"Mode: <b>{mode}</b>\n\nButton name দাও (e.g. <code>Join Our Channel</code>):")

@router.message(F.text)
async def fs_button_name(msg: Message):
    if not is_admin(msg.from_user.id): return
    state, temp = await db.get_state(msg.from_user.id)
    if state != "ADD_FS_BUTTON_NAME": return
    data = json.loads(temp)
    data["button_name"] = msg.text.strip()[:40]
    await db.set_state(msg.from_user.id, "ADD_FS_AUTO_APPROVE", json.dumps(data))
    await msg.answer(
        "Auto Approve Request? (Request mode-এ কাজ করে)",
        reply_markup=auto_approve_kb(data["chat_id"], data["mode"])
    )

@router.callback_query(F.data.startswith("admin:fs:auto:"))
async def fs_auto(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    _, _, _, action, chat_id, mode = cb.data.split(":")
    _, temp = await db.get_state(cb.from_user.id)
    data = json.loads(temp)
    await db.add_force_channel(
        chat_id=int(chat_id), type_=data["type"], title=data["title"],
        username=data["username"], invite_link=data["invite_link"],
        mode=mode, button_name=data["button_name"],
        auto_approve=1 if action == "on" else 0
    )
    await db.clear_state(cb.from_user.id)
    await cb.message.edit_text(
        f"✅ Force Sub Added!\n\n📢 {data['title']}\nMode: {mode}\nButton: {data['button_name']}\nAuto Approve: {'✅ ON' if action=='on' else '❌ OFF'}",
        reply_markup=admin_panel_kb()
    )

# --- List Force Sub ---
@router.callback_query(F.data == "admin:fs:list")
async def fs_list(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    channels = await db.get_force_channels()
    if not channels:
        return await cb.message.edit_text("📋 Empty.", reply_markup=admin_panel_kb())
    text = "📋 <b>Force Sub List</b>\n\n"
    for ch in channels:
        chat_id, type_, title, username, invite_link, mode, button_name, auto_approve, *_ = ch
        text += f"• {title}\n  Mode: {mode} | Button: {button_name} | Auto: {'✅' if auto_approve else '❌'}\n\n"
    await cb.message.edit_text(text, reply_markup=admin_panel_kb())

# --- Store File ---
@router.callback_query(F.data == "admin:store")
async def store_start(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    await db.set_state(cb.from_user.id, "STORE_FILE")
    await cb.message.edit_text(
        "📦 <b>Store File</b>\n\nযেকোনো কিছু পাঠাও (text/pdf/video/photo/audio/sticker/file):",
        reply_markup=cancel_kb()
    )

@router.message(F.content_type.in_({"text","document","video","photo","audio","voice","sticker","animation"}))
async def store_receive(msg: Message):
    if not is_admin(msg.from_user.id): return
    state, _ = await db.get_state(msg.from_user.id)
    if state != "STORE_FILE": return

    file_id = unique_id = None
    type_ = name = caption = mime = None
    size = 0

    if msg.document:
        file_id = msg.document.file_id; unique_id = msg.document.file_unique_id
        type_ = "document"; name = msg.document.file_name; mime = msg.document.mime_type
        size = msg.document.file_size
    elif msg.video:
        file_id = msg.video.file_id; unique_id = msg.video.file_unique_id
        type_ = "video"; name = msg.video.file_name or "video.mp4"; mime = msg.video.mime_type
        size = msg.video.file_size
    elif msg.photo:
        p = msg.photo[-1]; file_id = p.file_id; unique_id = p.file_unique_id
        type_ = "photo"; name = f"photo_{p.file_unique_id}.jpg"; size = p.file_size
    elif msg.audio:
        file_id = msg.audio.file_id; unique_id = msg.audio.file_unique_id
        type_ = "audio"; name = msg.audio.file_name or "audio.mp3"; mime = msg.audio.mime_type
        size = msg.audio.file_size
    elif msg.voice:
        file_id = msg.voice.file_id; unique_id = msg.voice.file_unique_id
        type_ = "voice"; name = "voice.ogg"; size = msg.voice.file_size
    elif msg.sticker:
        file_id = msg.sticker.file_id; unique_id = msg.sticker.file_unique_id
        type_ = "sticker"; name = "sticker.webp"
    elif msg.animation:
        file_id = msg.animation.file_id; unique_id = msg.animation.file_unique_id
        type_ = "animation"; name = msg.animation.file_name or "gif.mp4"
        size = msg.animation.file_size
    elif msg.text:
        type_ = "text"; caption = msg.text; name = msg.text[:40]

    if not type_: return await msg.answer("❌ Unsupported.")

    await db.add_file(file_id or "", unique_id or "", type_, name or "file",
                      caption or "", size, mime or "")
    await db.clear_state(msg.from_user.id)
    await msg.answer(f"✅ Stored!\n📝 {name}\nType: {type_}", reply_markup=admin_panel_kb())

# --- Generate Link ---
@router.callback_query(F.data == "admin:link:generate")
async def link_gen(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    files = await db.get_all_files()
    if not files:
        return await cb.message.edit_text("📦 কোনো file নেই।", reply_markup=admin_panel_kb())
    await cb.message.edit_text("🔗 কোন file-এর link?", reply_markup=files_select_kb(files))

@router.callback_query(F.data.startswith("admin:link:select:"))
async def link_select(cb: CallbackQuery, bot: Bot):
    if not is_admin(cb.from_user.id): return
    file_id = cb.data.split(":", 3)[3]
    token = secrets.token_urlsafe(6)
    await db.add_claim_link(token, file_id)
    bot_info = await bot.me()
    link = f"https://t.me/{bot_info.username}?start=claim_{token}"
    await cb.message.edit_text(
        f"🔗 <b>Link generated!</b>\n\n<code>{link}</code>\n\n👉 এই link channel/GC-এ post করো।",
        reply_markup=copy_link_kb(link)
    )

# ================= USER PANEL =================
async def handle_plain_start(msg: Message, bot: Bot):
    await db.add_user(msg.from_user.id, msg.from_user.username or "") # Save user
    missing = await check_force_sub(bot, msg.from_user.id)
    if missing:
        return await msg.answer(
            "🔒 <b>Bot ব্যবহার করতে join করো:</b>",
            reply_markup=force_sub_kb(missing)
        )
    await msg.answer("✅ <b>You are joined!</b>\n\nএখন bot ব্যবহার করতে পারবে।")

@router.message(CommandStart(deep_link=True))
async def start_deeplink(msg: Message, command: CommandObject, bot: Bot):
    await db.add_user(msg.from_user.id, msg.from_user.username or "")
    args = command.args or ""
    if args.startswith("claim_"):
        token = args[6:]
        link = await db.get_claim_link(token)
        if not link: return await msg.answer("❌ Invalid link.")
        file_row = await db.get_file(link[1])
        if not file_row: return await msg.answer("❌ File পাওয়া যায়নি।")

        missing = await check_force_sub(bot, msg.from_user.id)
        if missing:
            return await msg.answer("🔒 <b>File পেতে join করো:</b>", reply_markup=force_sub_kb(missing))
        
        if await db.has_claimed(token, msg.from_user.id):
            return await msg.answer("ℹ️ তুমি ইতিমধ্যে claim করেছ। File আবার দিচ্ছি...")
        
        await deliver_file(bot, msg.chat.id, file_row)
        await db.log_claim(token, msg.from_user.id)
        await db.increment_claim(token)
        return
    await handle_plain_start(msg, bot)

@router.message(CommandStart())
async def start_plain(msg: Message, bot: Bot):
    await handle_plain_start(msg, bot)

@router.callback_query(F.data == "user:verify")
async def user_verify(cb: CallbackQuery, bot: Bot):
    missing = await check_force_sub(bot, cb.from_user.id)
    if missing:
        return await cb.answer("❌ এখনো join করনি!", show_alert=True)
    await cb.message.edit_text("✅ <b>You are joined!</b>\n\nএখন bot ব্যবহার করতে পারবে।")

# ================= MAIN =================
async def main():
    await db.init_db()
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)

    print("🤖 Bot started...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
