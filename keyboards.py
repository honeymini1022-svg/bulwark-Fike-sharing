from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

def admin_panel_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Add Force Sub", callback_data="admin:fs:add")],
        [InlineKeyboardButton(text="📋 List Force Sub", callback_data="admin:fs:list")],
        [InlineKeyboardButton(text="📦 Store File", callback_data="admin:store")],
        [InlineKeyboardButton(text="🔗 Generate Link", callback_data="admin:link:generate")],
        [InlineKeyboardButton(text="📨 Broadcast", callback_data="admin:broadcast")],
    ])

def mode_select_kb(chat_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌐 Join Mode", callback_data=f"admin:fs:mode:join:{chat_id}")],
        [InlineKeyboardButton(text="🔒 Request Mode", callback_data=f"admin:fs:mode:request:{chat_id}")],
    ])

def auto_approve_kb(chat_id, mode):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Auto Approve ON", callback_data=f"admin:fs:auto:on:{chat_id}:{mode}")],
        [InlineKeyboardButton(text="❌ Auto Approve OFF", callback_data=f"admin:fs:auto:off:{chat_id}:{mode}")],
    ])

def cancel_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Cancel", callback_data="admin:cancel")]
    ])

def force_sub_kb(channels):
    buttons = []
    for ch in channels:
        chat_id, type_, title, username, invite_link, mode, button_name, auto_approve, required, _ = ch
        label = f"{'🌐' if type_=='channel' else '💬' if type_=='group' else '🔒'} {button_name}"
        url = invite_link or (f"https://t.me/{username}" if username else None)
        if url:
            buttons.append([InlineKeyboardButton(text=label, url=url)])
    buttons.append([InlineKeyboardButton(text="✅ I Joined — Verify", callback_data="user:verify")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def files_select_kb(files):
    buttons = []
    for f in files[:20]:
        fid, file_id, unique_id, type_, name, caption, size, mime, _ = f
        buttons.append([InlineKeyboardButton(
            text=f"📄 {name[:40]}",
            callback_data=f"admin:link:select:{file_id}"
        )])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def copy_link_kb(link):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📋 Copy Link", url=f"https://t.me/share/url?url={link}")],
        [InlineKeyboardButton(text="🔙 Admin Panel", callback_data="admin:panel")],
    ])
