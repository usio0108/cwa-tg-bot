import math
import re
from datetime import datetime, timedelta
from telegram import ReplyKeyboardRemove
from telegram.ext import CallbackQueryHandler
from config.settings import TAIPEI
from handlers._utils import ask_minutes, place_line, radar_service
from handlers.location import ask_location
from handlers.place import ask_place
from services import forecast_check, nowcast, rain_text


MAX_MINUTES = 60


def parse_minutes(text: str, now: datetime) -> int | None:
    """Read "40", "40 分鐘", "半小時", "1 小時" or a clock time as minutes from now. None if it is neither."""
    text = re.sub(r"\s|個", "", text).replace("：", ":").removesuffix("後").removesuffix("之")
    if clock := re.fullmatch(r"(\d{1,2}):(\d{2})", text):
        hour, minute = map(int, clock.groups())
        if hour > 23 or minute > 59:
            return None
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        # "2:30" in the afternoon means 14:30, and "0:10" before midnight means tomorrow
        waits = (math.ceil((target + timedelta(hours=h) - now).total_seconds() / 60) for h in (0, 12, 24, 36))
        return next(w for w in waits if w > 0)
    if text in ("半小時", "半鐘頭"):
        return 30
    if text in ("一小時", "一鐘頭"):
        return 60
    if match := re.fullmatch(r"(?:(\d{1,3})小時)?(?:(\d{1,4})(?:分鐘?)?)?", text):
        if any(match.groups()):
            hours, minutes = (int(g or 0) for g in match.groups())
            return hours * 60 + minutes
    return None


async def _handle_nearby(update, context):
    await update.callback_query.answer()
    await ask_location(update.callback_query.message, context, forecast=True)


async def _handle_place(update, context):
    await update.callback_query.answer()
    await ask_place(update.callback_query.message, context, forecast=True)


async def _handle_ask(update, context):
    query = update.callback_query
    await query.answer()
    lat, lon = map(float, query.data.split("_")[1:])
    await ask_minutes(update.effective_chat, context, lat, lon, place_line(query.message))


async def handle_text(update, context) -> bool:
    if context.user_data.get("awaiting") != "minutes":
        return False
    # Keep waiting after an answer, so the user can type another time for the same place
    minutes = parse_minutes(update.message.text, datetime.now(TAIPEI))
    if minutes is None:
        await update.message.reply_text("❌ 看不懂這個時間。請輸入 1～60 分鐘，例如：40、半小時，或時間 14:30")
    elif not 1 <= minutes <= MAX_MINUTES:
        await update.message.reply_text(f"❌ 只能預測 1～{MAX_MINUTES} 分鐘內的雨勢，請重新輸入。")
    else:
        await _send_forecast(update.effective_chat, minutes=minutes, **context.user_data["forecast_place"])
    return True


async def _send_forecast(chat, lat: float, lon: float, place: str, minutes: int):
    processing_msg = await chat.send_message("⏳ 正在推算雨勢，請稍候...", reply_markup=ReplyKeyboardRemove())
    try:
        now = datetime.now(TAIPEI)
        prediction = nowcast.predict(lat, lon, now, minutes)
        if prediction is None:
            await processing_msg.edit_text(
                "❌ 目前無法預測。可能是 Bot 剛啟動、還在收集雷達資料（約需 20 分鐘），或地點不在台灣附近。"
            )
            return
        target = now + timedelta(minutes=minutes)
        lines = [
            f"🔮 預測：{target:%H:%M}（{minutes} 分鐘後）",
            place,
            rain_text.describe_forecast(prediction.dbz),
            f"💨 {nowcast.describe_motion(prediction)}",
        ]
        hourly = forecast_check.next_hour_rain(lat, lon, now)
        if hourly:
            start, mm = hourly
            lines.append(f"🏛️ 氣象署預估 {start:%H:%M}–{start + forecast_check.LEAD:%H:%M} 雨量：{mm:.1f} mm")
        lines.append(f"\n依 {prediction.data_time:%H:%M} 的雷達資料推算，時間越久越不準，也無法預測突然形成的雷雨。\n要看其他時間，直接再輸入即可。")

        img_bytes = await radar_service.get_forecast_radar(lat, lon, prediction, target)
        if img_bytes:
            await chat.send_photo(photo=img_bytes, caption="\n".join(lines))
        else:
            await chat.send_message("\n".join(lines))
        await processing_msg.delete()
    except Exception as e:
        print(f"處理預測發生錯誤: {e}")
        await processing_msg.edit_text("❌ 發生系統錯誤，請稍後再試。")


def register(app):
    app.add_handler(CallbackQueryHandler(_handle_nearby, pattern="^forecast_nearby$"))
    app.add_handler(CallbackQueryHandler(_handle_place, pattern="^forecast_place$"))
    app.add_handler(CallbackQueryHandler(_handle_ask, pattern=r"^ask_[\d.-]+_[\d.-]+$"))
