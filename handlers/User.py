from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery
from aiogram.filters import CommandStart, CommandObject
import database as db
from keyboards import force_sub_kb
from handlers.force_sub import check_force_sub

router = Router()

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

@router.message(CommandStart(deep_link=True))
async def start_deeplink(msg: Message, command: CommandObject, bot: Bot):
    args = command.args or ""
    if args.startswith("claim_"):
        token = args[6:]
        link = await db.get_claim_link(token)
        if not link:
            return await msg.answer("❌ Invalid link.")
        file_row = await db.get_file(link[1])
        if not file_row:
            return await msg.answer("❌ File পাওয়া যায়নি।")

        # Force sub check
        missing = await check_force_sub(bot, msg.from_user.id)
        if missing:
            return await msg.answer(
                "🔒 <b>File পেতে join করো:</b>",
                reply_markup=force_sub_kb(missing)
            )
        # Deliver
        if await db.has_claimed(token, msg.from_user.id):
            return await msg.answer("ℹ️ তুমি ইতিমধ্যে claim করেছ। File আবার দিচ্ছি...")
        await deliver_file(bot, msg.chat.id, file_row)
        await db.log_claim(token, msg.from_user.id)
        await db.increment_claim(token)
        return

    # plain start
    await handle_plain_start(msg, bot)

@router.message(CommandStart())
async def start_plain(msg: Message, bot: Bot):
    await handle_plain_start(msg, bot)

async def handle_plain_start(msg: Message, bot: Bot):
    missing = await check_force_sub(bot, msg.from_user.id)
    if missing:
        return await msg.answer(
            "🔒 <b>Bot ব্যবহার করতে join করো:</b>",
            reply_markup=force_sub_kb(missing)
        )
    await msg.answer("✅ <b>You are joined!</b>\n\nএখন bot ব্যবহার করতে পারবে।")

@router.callback_query(F.data == "user:verify")
async def user_verify(cb: CallbackQuery, bot: Bot):
    missing = await check_force_sub(bot, cb.from_user.id)
    if missing:
        return await cb.answer("❌ এখনো join করনি!", show_alert=True)
    await cb.message.edit_text("✅ <b>You are joined!</b>\n\nএখন bot ব্যবহার করতে পারবে।")
