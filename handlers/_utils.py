from datetime import datetime
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardRemove
from config.settings import TAIPEI
from services.radar_service import RadarService
from services import llm_service, nowcast, rain_text

radar_service = RadarService()


def place_line(message) -> str:
    """Return the "📍 ..." line of an earlier bot message. Old messages can be inaccessible and have no text."""
    text = getattr(message, "caption", None) or getattr(message, "text", None) or ""
    return next((line for line in text.split("\n") if line.startswith("📍")), "📍 已選擇地點")


async def ask_minutes(chat, context, lat: float, lon: float, place: str):
    context.user_data["awaiting"] = "minutes"
    context.user_data["forecast_place"] = {"lat": lat, "lon": lon, "place": place.split("\n")[0]}
    await chat.send_message(
        f"{place}\n\n🔮 要預測多久後的雨勢？請輸入 1～60 分鐘，例如：40、半小時，或時間 14:30",
        reply_markup=ReplyKeyboardRemove(),
    )


async def answer_place(message, context, lat: float, lon: float, label: str, matched_name: str | None = None):
    """Continue with the menu the user came from: current rain or forecast."""
    if context.user_data.pop("forecast", False):
        await ask_minutes(message.chat, context, lat, lon, f"📍 地點：{label}{_matched_line(matched_name)}")
    else:
        await send_place_radar(message, lat, lon, label, matched_name=matched_name)


def _matched_line(matched_name: str | None) -> str:
    return f"\n🗺️ 定位：{matched_name}（© OpenStreetMap contributors）" if matched_name else ""


def build_fav_keyboard(favorites: list) -> InlineKeyboardMarkup:
    keyboard = []
    for fav in favorites:
        keyboard.append([
            InlineKeyboardButton(f"📍 {fav['name']}", callback_data=f"fav_q_{fav['id']}"),
            InlineKeyboardButton("🗑️", callback_data=f"fav_d_{fav['id']}"),
        ])
    return InlineKeyboardMarkup(keyboard)


def build_inbox_text_and_keyboard(feedbacks: list):
    lines = [f"📬 *回饋列表*（共 {len(feedbacks)} 筆）\n"]
    for i, fb in enumerate(feedbacks, 1):
        username = f"@{fb['username']}" if fb["username"] else f"ID:{fb['user_id']}"
        dt = fb["created_at"].strftime("%m-%d %H:%M") if fb["created_at"] else ""
        lines.append(f"*{i}.* {username} | {dt}\n{fb['text']}\n")
    text = "\n".join(lines)
    if len(text) > 4000:
        text = text[:4000] + "\n...(已截斷)"
    keyboard = [[InlineKeyboardButton("🗑️ 刪除", callback_data="inbox_delete")]]
    return text, InlineKeyboardMarkup(keyboard)


async def _replace(message, text: str):
    # Telegram refuses to edit messages that were sent with ReplyKeyboardRemove
    await message.delete()
    await message.chat.send_message(text)


async def send_place_radar(
    message, lat: float, lon: float, place_label: str,
    show_add_fav: bool = True,
    matched_name: str | None = None,
):
    processing_msg = await message.reply_text(
        f"⏳ 正在查詢「{place_label}」的降雨資訊，請稍候...",
        reply_markup=ReplyKeyboardRemove(),
    )
    try:
        img_bytes, img_time_str, rain_desc = await radar_service.get_marked_radar(lat, lon)
        if img_bytes:
            ahead = nowcast.next_hour(lat, lon, datetime.now(TAIPEI))
            llm_desc = await llm_service.analyze_rainfall(
                place_label, img_time_str, rain_desc, nowcast.outlook(ahead),
            )
            advice = llm_desc or rain_text.default_advice(rain_desc, [(m, p.dbz) for m, p in ahead])
            position = f"{lat:.5f}_{lon:.5f}"
            buttons = [[InlineKeyboardButton("🔮 預測這裡", callback_data=f"ask_{position}")]]
            if show_add_fav:
                buttons.append([InlineKeyboardButton("⭐ 加入喜愛點", callback_data=f"fav_add_{position}")])
            await message.reply_photo(
                photo=img_bytes,
                caption=f"📍 地點：{place_label}{_matched_line(matched_name)}\n🕒 時間：{img_time_str}\n{rain_desc}\n\n{advice}",
                reply_markup=InlineKeyboardMarkup(buttons),
            )
            await processing_msg.delete()
        else:
            await _replace(processing_msg, "❌ 抱歉，目前無法取得該地點的雷達圖資，請稍後再試。")
    except Exception as e:
        print(f"處理地點雷達發生錯誤: {e}")
        await _replace(processing_msg, "❌ 發生系統錯誤，請稍後再試。")
