import asyncio
import sys
import os
from dotenv import load_dotenv
from services.radar_service import RadarService
from services import llm_service
from services.geocode import geocode

load_dotenv()


async def main():
    service = RadarService()
    if len(sys.argv) > 1:
        place_name = " ".join(sys.argv[1:]).strip()
    else:
        place_name = input("請輸入地點（例如：台北101）: ").strip() or "台北101"
    found = await geocode(place_name)
    if found is None:
        print(f"找不到地點：{place_name}")
        return
    lat, lon, display_name = found

    print(f"地點解析成功：{display_name}")
    print(f"Testing get_marked_radar with {lat}, {lon}...")
    img_bytes, img_time, rain_desc = await service.get_marked_radar(lat, lon)
    if img_bytes:
        print(f"Success! Time: {img_time}, Rain: {rain_desc}, Bytes: {len(img_bytes)}")
        with open("output/test_place_radar.png", "wb") as f:
            f.write(img_bytes)
        print("Saved to output/test_place_radar.png")

        print("\n--- LLM 分析 ---")
        llm_desc = await llm_service.analyze_rainfall(display_name, img_time, rain_desc)
        if llm_desc:
            print(f"LLM: {llm_desc}")
        else:
            print("LLM 分析失敗或未設定 GEMINI_API_KEY")
    else:
        print("Failed to get image bytes.")

if __name__ == "__main__":
    import os
    os.makedirs("output", exist_ok=True)
    asyncio.run(main())
