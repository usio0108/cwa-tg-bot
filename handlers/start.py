from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CommandHandler, CallbackQueryHandler
from models import user as user_model


_BACK = [InlineKeyboardButton("⬅️ 返回", callback_data="menu_main")]
MENUS = {
    "main": (
        "🌦 *氣象雷達機器人*\n\n"
        "🌧 *現在*：目前的雨勢\n"
        "🔮 *預測*：1 小時內的雨勢\n\n"
        "資料來源：中央氣象署 (CWA)",
        [[
            InlineKeyboardButton("🌧 現在", callback_data="menu_now"),
            InlineKeyboardButton("🔮 預測", callback_data="menu_forecast"),
        ]],
    ),
    "now": (
        "🌧 *現在的雨勢*\n\n要查哪裡？",
        [
            [
                InlineKeyboardButton("📍 現在位置", callback_data="action_nearby"),
                InlineKeyboardButton("🔎 輸入地點", callback_data="action_place"),
            ],
            [
                InlineKeyboardButton("📡 區域", callback_data="action_radar"),
                InlineKeyboardButton("⭐ 喜愛點", callback_data="action_fav"),
            ],
            _BACK,
        ],
    ),
    "forecast": (
        "🔮 *預測 1 小時內的雨勢*\n\n要預測哪裡？",
        [
            [
                InlineKeyboardButton("📍 現在位置", callback_data="forecast_nearby"),
                InlineKeyboardButton("🔎 輸入地點", callback_data="forecast_place"),
            ],
            _BACK,
        ],
    ),
}


async def _send_menu(message, name: str):
    text, keyboard = MENUS[name]
    await message.reply_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))


async def now_command(update, context):
    await _send_menu(update.message, "now")


async def forecast_command(update, context):
    await _send_menu(update.message, "forecast")


async def _handle_menu(update, context):
    query = update.callback_query
    await query.answer()
    text, keyboard = MENUS[query.data.split("_")[1]]
    await query.edit_message_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))


async def start_command(update, context):
    user = update.effective_user
    await user_model.save_user(user.id, user.username or "")
    await _send_menu(update.message, "main")


async def manual_command(update, context):
    msg = (
        "📖 **氣象雷達機器人 使用說明書**\n\n"
        "本機器人串接中央氣象署 (CWA) 即時圖資，提供精準的降雨趨勢查詢，"
        "並由 AI 自動分析每次查詢結果。\n\n"
        "📍 **功能介紹：**\n"
        "1. `/now` - **現在的雨勢**\n"
        "   可查現在位置、輸入地點、區域雷達圖或喜愛點。\n\n"
        "2. `/forecast` - **預測 1 小時內的雨勢**\n"
        "   選地點，再輸入時間（1～60 分鐘內，例如 40、半小時、14:30）。查完現在的雨勢，也可以直接按「🔮 預測這裡」。\n\n"
        "3. `/fav` - **我的喜愛點**\n"
        "   儲存最多 5 個常用地點，可自訂名稱（例如：公司、家、學校）。\n\n"
        "4. `/subscribe` - **訂閱新功能通知**\n"
        "   訂閱後，伺服器有新功能更新時會主動通知你。\n\n"
        "🔮 **預測怎麼算：**\n"
        "• 比較最近幾張雷達資料，算出雨雲的方向和速度，再往前推。\n"
        "• 時間越久越不準，也無法預測突然形成的雷雨。\n"
        "• 圖上的白色圓圈是雨雲現在的位置，會沿著線移到紅點。\n\n"
        "🤖 **AI 降雨分析：**\n"
        "• 雨勢由雷達和最近的雨量站判定，AI 只補充說明。\n"
        "• 分析僅根據雷達圖資，不含氣溫、紫外線等其他資料。\n\n"
        "🖼️ **結果解讀：**\n"
        "• **紅色圓點**：代表你查詢的確切目標位置。\n"
        "• **彩色區塊**：代表降雨強度（藍色 < 綠色 < 黃色 < 紅色 < 紫色）。\n\n"
        "⚠️ **小提醒：**\n"
        "• 氣象署圖資約每 2-10 分鐘更新一次。\n"
        "• 若地點搜尋不到，請嘗試輸入更完整的行政區名稱。\n"
        "• 輸入門牌地址時，可能只會定位到該路段。\n"
        "• 地點搜尋資料：© OpenStreetMap contributors"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")


def register(app):
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("now", now_command))
    app.add_handler(CommandHandler("forecast", forecast_command))
    app.add_handler(CommandHandler("manual", manual_command))
    app.add_handler(CallbackQueryHandler(_handle_menu, pattern="^menu_(main|now|forecast)$"))
