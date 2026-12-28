import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from telegram import ReplyKeyboardRemove
from telegram.error import BadRequest
from handlers import _utils, forecast


class FakeChat:
    """Keeps what the user sees. Like Telegram, it refuses to edit messages sent with a keyboard command."""

    def __init__(self):
        self.visible = []

    async def send_message(self, text, reply_markup=None):
        message = FakeMessage(self, text, editable=not isinstance(reply_markup, ReplyKeyboardRemove))
        self.visible.append(message)
        return message

    @property
    def texts(self):
        return [m.text for m in self.visible]


class FakeMessage:
    def __init__(self, chat, text="", editable=False):
        self.chat, self.text, self.editable = chat, text, editable

    async def reply_text(self, text, reply_markup=None):
        return await self.chat.send_message(text, reply_markup)

    async def edit_text(self, text):
        if not self.editable:
            raise BadRequest("Message can't be edited")
        self.text = text

    async def delete(self):
        self.chat.visible.remove(self)


class FailureMessageTest(unittest.TestCase):
    def setUp(self):
        self.chat = FakeChat()

    def test_forecast_without_data_tells_the_user(self):
        with patch.object(forecast.nowcast, "predict", return_value=None):
            asyncio.run(forecast._send_forecast(self.chat, 25.0, 121.5, "📍 地點：家", 40))
        self.assertEqual(len(self.chat.texts), 1)
        self.assertIn("目前無法預測", self.chat.texts[0])

    def test_current_rain_failure_tells_the_user(self):
        for result in ({"return_value": (None, None, None)}, {"side_effect": RuntimeError("boom")}):
            with self.subTest(result):
                self.chat.visible.clear()
                with patch.object(_utils.radar_service, "get_marked_radar", AsyncMock(**result)):
                    asyncio.run(_utils.send_place_radar(FakeMessage(self.chat), 25.0, 121.5, "家"))
                self.assertEqual(len(self.chat.texts), 1)
                self.assertTrue(self.chat.texts[0].startswith("❌"))


if __name__ == "__main__":
    unittest.main()
