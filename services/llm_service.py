import os
import re
import asyncio
from google import genai

_client = None
_DENIES_RAIN = re.compile(r"(沒有?|無|不會|未)(在|有|明顯|什麼|任何)*(下雨|降雨|雨勢|雨)")


def _get_client():
    global _client
    if _client is None:
        api_key = os.environ.get("GEMINI_API_KEY")
        if api_key:
            _client = genai.Client(api_key=api_key, http_options={"timeout": 15_000})  # milliseconds
    return _client


async def analyze_rainfall(location: str, time_str: str, basic_desc: str, outlook: str = "") -> str | None:
    client = _get_client()
    if not client:
        return None

    prompt = (
        f"你是住在台灣、懂天氣的朋友。使用者剛查了一個地點的雨勢，請用繁體中文寫 2 到 3 句話，"
        f"幫他判斷接下來該怎麼做。\n\n"
        f"內容：\n"
        f"- 第一句說現在的狀況，用感受形容雨勢，例如雨絲飄在臉上、路面會濕、撐傘也會濕鞋\n"
        f"- 有「未來 1 小時」資料時，說明雨會變大、變小、快到了還是快停了\n"
        f"- 最後依雨勢和時段給一個具體建議，從騎車、走路、開車、等一下再出門、曬衣服、戶外活動中"
        f"挑最適合的，不要每次都只說帶傘\n\n"
        f"規則：\n"
        f"- 現在的雨勢以「判定」為準，不可說得更輕或更重；判定是毛毛雨或小雨時，要明白說有雨\n"
        f"- 判定寫「可能」時，也要說可能\n"
        f"- 判定沒下雨時，第一句只說現在沒下雨；不可說天氣好、天氣不錯、放晴、路面是乾的，因為沒有這些資料\n"
        f"- 未來只能根據「未來 1 小時」資料，用「看起來」「預計」等語氣；沒有資料就不要提未來\n"
        f"- 不提天氣好壞、氣溫、紫外線、濕度、風等沒有提供的資訊\n"
        f"- 口語自然，不要標題、條列、符號或 mm、dBZ 等單位\n\n"
        f"位置：{location}\n"
        f"時間：{time_str}\n"
        f"判定：{basic_desc}\n"
        f"未來 1 小時：{outlook or '沒有資料'}"
    )

    try:
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: _get_client().models.generate_content(
                model="gemini-3.1-flash-lite",
                contents=prompt,
            ),
        )
        text = (response.text or "").strip()
        # Only the first sentence is about now, later ones may rightly say the rain will stop
        now_part = re.split(r"[。！!\n]", text)[0]
        if not basic_desc.startswith(("☀️", "❔")) and _DENIES_RAIN.search(now_part):
            print(f"[LLM 說法與雨勢矛盾，不採用] {text}")
            return None
        return text if text else None
    except Exception as e:
        print(f"[LLM 分析失敗] {e}")
        return None
