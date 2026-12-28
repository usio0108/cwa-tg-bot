from telegram import KeyboardButton, ReplyKeyboardMarkup
from telegram.ext import CommandHandler, CallbackQueryHandler, MessageHandler, filters
from handlers._utils import answer_place
from models import user as user_model


async def ask_location(message, context, forecast: bool = False):
    context.user_data["forecast"] = forecast
    context.user_data["awaiting"] = None
    location_button = KeyboardButton(text="📍 發送目前位置", request_location=True)
    await message.reply_text(
        "請點擊下方按鈕，查詢當地的降雨資訊 🌤️",
        reply_markup=ReplyKeyboardMarkup([[location_button]], resize_keyboard=True, one_time_keyboard=True),
    )


async def request_location(update, context):
    await ask_location(update.message, context)


async def handle_location(update, context):
    user = update.effective_user
    await user_model.save_user(user.id, user.username or "")
    location = update.message.location
    await answer_place(update.message, context, location.latitude, location.longitude, "目前位置")


async def _handle_action_nearby(update, context):
    await update.callback_query.answer()
    await ask_location(update.callback_query.message, context)


def register(app):
    app.add_handler(CommandHandler("nearby", request_location))
    app.add_handler(CallbackQueryHandler(_handle_action_nearby, pattern="^action_nearby$"))
    app.add_handler(MessageHandler(filters.LOCATION, handle_location))
