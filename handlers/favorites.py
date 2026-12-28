from telegram.ext import CommandHandler, CallbackQueryHandler
from handlers._utils import build_fav_keyboard, place_line, send_place_radar
from models import favorite as fav_model


def _fav_list_text(favorites: list) -> str:
    return (
        f"⭐ *我的喜愛點*（{len(favorites)}/{fav_model.MAX_FAVORITES}）\n\n"
        "點選地點查詢即時雨勢，或按 🗑️ 刪除。"
    )


async def _send_fav_list(message, user_id: int):
    favorites = await fav_model.get_favorites(user_id)
    if not favorites:
        await message.reply_text(
            "⭐ 你還沒有儲存任何喜愛點。\n\n使用 `/place` 查詢地點後，可以按「⭐ 加入喜愛點」儲存。",
            parse_mode="Markdown",
        )
        return
    await message.reply_text(
        _fav_list_text(favorites),
        parse_mode="Markdown",
        reply_markup=build_fav_keyboard(favorites),
    )


async def fav_command(update, context):
    await _send_fav_list(update.message, update.effective_user.id)


async def handle_text(update, context) -> bool:
    if context.user_data.get("awaiting") != "fav_name":
        return False
    fav_name = update.message.text.strip()
    pending = context.user_data.get("pending_fav")
    context.user_data["awaiting"] = None
    if not fav_name or not pending:
        await update.message.reply_text("❌ 命名失敗，請重新查詢地點後再加入。")
        return True
    user_id = update.effective_user.id
    result = await fav_model.add_favorite(user_id, fav_name, pending["lat"], pending["lon"])
    if "error" in result:
        if result["error"] == "limit_exceeded":
            await update.message.reply_text(
                f"❌ 最多只能儲存 {fav_model.MAX_FAVORITES} 個喜愛點，請先刪除舊的（/fav）。"
            )
        else:
            await update.message.reply_text(f"「{fav_name}」已在喜愛點中。")
    else:
        await update.message.reply_text(f"⭐ 已將「{fav_name}」加入喜愛點！")
    return True


async def _handle_action_fav(update, context):
    query = update.callback_query
    await query.answer()
    await _send_fav_list(query.message, query.from_user.id)


async def _handle_fav_add(update, context):
    query = update.callback_query
    await query.answer()
    if query.data == "fav_add":  # button sent before coordinates were stored in it
        await update.effective_chat.send_message("❌ 這個按鈕已失效，請重新查詢地點後再加入。")
        return
    lat, lon = query.data.split("_")[2:]
    context.user_data["pending_fav"] = {"lat": float(lat), "lon": float(lon)}
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception:
        pass
    context.user_data["awaiting"] = "fav_name"
    await update.effective_chat.send_message(f"{place_line(query.message)}\n\n請為這個地點取個名稱（例如：公司、家、學校）：")


async def _handle_fav_query(update, context):
    query = update.callback_query
    await query.answer()
    fav_id = int(query.data.split("_")[2])
    favorites = await fav_model.get_favorites(query.from_user.id)
    fav = next((f for f in favorites if f["id"] == fav_id), None)
    if fav:
        await send_place_radar(query.message, fav["lat"], fav["lon"], fav["name"], show_add_fav=False)
    else:
        await query.message.reply_text("❌ 找不到此喜愛點，可能已被刪除。")


async def _handle_fav_delete(update, context):
    query = update.callback_query
    fav_id = int(query.data.split("_")[2])
    user_id = query.from_user.id
    await fav_model.delete_favorite(fav_id, user_id)
    favorites = await fav_model.get_favorites(user_id)
    try:
        if not favorites:
            await query.edit_message_text("⭐ 喜愛點已全部清空。")
        else:
            await query.edit_message_text(
                _fav_list_text(favorites),
                parse_mode="Markdown",
                reply_markup=build_fav_keyboard(favorites),
            )
    except Exception:
        await query.message.reply_text("🗑️ 已刪除。")
    await query.answer("已刪除 ✓")


def register(app):
    app.add_handler(CommandHandler("fav", fav_command))
    app.add_handler(CallbackQueryHandler(_handle_action_fav, pattern="^action_fav$"))
    app.add_handler(CallbackQueryHandler(_handle_fav_add, pattern=r"^fav_add(_[\d.-]+_[\d.-]+)?$"))
    app.add_handler(CallbackQueryHandler(_handle_fav_query, pattern=r"^fav_q_\d+$"))
    app.add_handler(CallbackQueryHandler(_handle_fav_delete, pattern=r"^fav_d_\d+$"))
