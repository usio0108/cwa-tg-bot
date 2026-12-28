from bisect import bisect_right
from services.rain_gauge import Gauge

# Rain level = how many limits are reached: 0 dry, 1 drizzle, 2 light, 3 clear rain, 4 heavy
DBZ_LIMITS = (1, 15, 30, 45)
GAUGE_10MIN_LIMITS = (0.1, 0.5, 2.5, 7.5)  # mm in 10 minutes

NOW = (
    "☀️ 目前沒有下雨",
    "🌦️ 有毛毛雨或零星小雨",
    "🌧️ 正在下小雨",
    "⛈️ 雨勢明顯，外出請注意安全",
    "⚠️ 強降雨，請遠離低窪地區",
)
FORECAST = (
    "☀️ 預計不會下雨",
    "🌦️ 可能有毛毛雨或零星小雨",
    "🌧️ 預計會下小雨",
    "⛈️ 預計雨勢明顯，外出請注意安全",
    "⚠️ 可能有強降雨，請遠離低窪地區",
)


# Every text above starts with the icon of its level
ICONS = [text.split()[0] for text in NOW]
RAIN_NAMES = ("", "毛毛雨", "小雨", "明顯的雨", "強降雨")
ADVICE = (
    "",
    "騎車可以先準備雨衣。",
    "騎車要穿雨衣，走路要撐傘。",
    "騎車視線會變差，建議改搭車或等雨小一點。",
    "請避免騎車和外出，遠離低窪地區與河邊。",
)


def default_advice(rain_desc: str, ahead: list[tuple[int, float]]) -> str:
    """Explain the rain without the LLM. ahead is (minutes, dBZ) in time order, empty without a forecast."""
    icon = rain_desc.split()[0]
    if icon not in ICONS:  # nobody can see this place
        return "無法確認有沒有下雨，出門前請先看一下窗外。"
    now = ICONS.index(icon)
    future = [(m, bisect_right(DBZ_LIMITS, dbz)) for m, dbz in ahead]
    if not future:
        return ADVICE[now]

    peak = max(level for _, level in future)
    if now == 0:
        if peak == 0:
            return "預計 1 小時內不會下雨。"
        start, level = next(f for f in future if f[1])
        text = f"預計約 {start} 分鐘後可能有{RAIN_NAMES[level]}"
        if peak > level:
            text += f"，之後可能變成{RAIN_NAMES[peak]}"
        return f"{text}。{ADVICE[peak]}"

    if peak > now:
        minutes = next(m for m, level in future if level > now)
        return f"預計約 {minutes} 分鐘後雨勢會變大，可能有{RAIN_NAMES[peak]}。{ADVICE[peak]}"
    if future[-1][1] == 0:
        last_wet = max((m for m, level in future if level), default=0)
        minutes = next(m for m, _ in future if m > last_wet)
        return f"預計約 {minutes} 分鐘後就不會下雨，不急的話可以晚點再出門。{ADVICE[now]}"
    trend = "雨勢會變小，但還不會停" if future[-1][1] < now else "雨勢差不多，不會很快停"
    return f"預計 1 小時內{trend}。{ADVICE[now]}"


def describe_forecast(dbz: float) -> str:
    return FORECAST[bisect_right(DBZ_LIMITS, dbz)]


def describe_now(dbz: float | None, nearest: tuple[Gauge, float] | None) -> str:
    """Describe current rain. dbz is None where no radar can see."""
    gauge = nearest[0] if nearest else None
    level = max(
        bisect_right(DBZ_LIMITS, dbz or 0),
        bisect_right(GAUGE_10MIN_LIMITS, gauge.past_10min) if gauge else 0,
    )
    text = NOW[level]
    if level == 0 and gauge and gauge.past_hour > 0:
        # Gauges count in 0.5 mm steps, so ongoing drizzle can read 0 for 10 minutes
        text = "🌦️ 剛下過雨，可能還有毛毛雨"
    elif level in (1, 2) and gauge and gauge.past_hour == 0:
        # Weak echoes often evaporate before they reach the ground
        text = "🌦️ 上空有雨雲，可能飄毛毛雨，但雨量站還沒測到雨"
    elif level == 0 and dbz is None:
        text = "❔ 這裡是雷達盲區，" + ("附近雨量站沒有測到雨" if gauge else "無法判斷目前雨勢")
    if not gauge:
        return text
    return (
        f"{text}\n📏 {gauge.name}雨量站（{nearest[1]:.1f} 公里外）："
        f"10 分鐘 {gauge.past_10min:g} mm、1 小時 {gauge.past_hour:g} mm"
    )
