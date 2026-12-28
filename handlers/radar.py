from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CommandHandler, CallbackQueryHandler
from handlers._utils import radar_service

REGIONS = {"north": "北部", "central": "中部", "south": "南部"}


async def _send_menu(message):
    await message.reply_text(
        "請選擇要查詢的區域：",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(name, callback_data=f"region_{key}") for key, name in REGIONS.items()]
        ]),
    )


async def radar_menu(update, context):
    await _send_menu(update.message)


async def _handle_action_radar(update, context):
    await update.callback_query.answer()
    await _send_menu(update.callback_query.message)


async def _handle_region(update, context):
    query = update.callback_query
    await query.answer()
    region_key = query.data.split("_")[1]
    name = REGIONS[region_key]
    chat = update.effective_chat
    processing_msg = await chat.send_message(f"⏳ 正在抓取{name}，請稍候...")
    try:
        img_bytes, img_time_str = await radar_service.get_region_radar(region_key)
        if img_bytes:
            await chat.send_photo(photo=img_bytes, caption=f"📡 {name}\n🕒 時間：{img_time_str}")
            await processing_msg.delete()
        else:
            await processing_msg.edit_text("❌ 無法取得該區域雷達圖，請稍後再試。")
    except Exception as e:
        print(f"處理區域雷達發生錯誤: {e}")
        await processing_msg.edit_text("❌ 發生系統錯誤，請稍後再試。")


def register(app):
    app.add_handler(CommandHandler("radar", radar_menu))
    app.add_handler(CallbackQueryHandler(_handle_action_radar, pattern="^action_radar$"))
    app.add_handler(CallbackQueryHandler(_handle_region, pattern="^region_(north|central|south)$"))
