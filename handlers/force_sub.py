import json
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, ChatJoinRequest
from aiogram.filters import Command
import database as db
from keyboards import force_sub_kb

router = Router()

async def check_force_sub(bot: Bot, user_id: int) -> list:
    """Return list of channels user hasn't joined."""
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
            print("auto approve error:", e)
