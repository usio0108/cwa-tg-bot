import requests
from telegram import ReplyKeyboardRemove
from telegram.ext import CommandHandler, CallbackQueryHandler
from handlers._utils import answer_place
from services.geocode import geocode


async def ask_place(message, context, forecast: bool = False):
    context.user_data["forecast"] = forecast
    context.user_data["awaiting"] = "place"
    await message.reply_text(
        "請輸入要查詢的地點或地址（例如：台北101）。",
        reply_markup=ReplyKeyboardRemove(),
    )


async def request_place(update, context):
    await ask_place(update.message, context)


async def handle_text(update, context) -> bool:
    if context.user_data.get("awaiting") != "place":
        return False
    text = update.message.text
    try:
        found = await geocode(text)
    except requests.RequestException as e:
        print(f"[Nominatim 查詢失敗] {e}")
        await update.message.reply_text("❌ 地點查詢服務暫時無法使用，請稍後再輸入一次。")
        return True
    if found is None:
        await update.message.reply_text(
            f"❌ 找不到「{text}」這個地點，請重新輸入更完整的地名（例如：台北101）。"
        )
        return True
    context.user_data["awaiting"] = None
    lat, lon, matched_name = found
    await answer_place(update.message, context, lat, lon, text, matched_name)
    return True


async def _handle_action_place(update, context):
    await update.callback_query.answer()
    await ask_place(update.callback_query.message, context)


def register(app):
    app.add_handler(CommandHandler("place", request_place))
    app.add_handler(CallbackQueryHandler(_handle_action_place, pattern="^action_place$"))
