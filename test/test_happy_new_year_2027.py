import datetime
import unittest
from unittest.mock import AsyncMock, Mock, patch

from cogs.happy_new_year import happy_new_year_2027 as event


class TestHappyNewYear2027(unittest.IsolatedAsyncioTestCase):
    async def test_vietnam_midnight_boundaries_and_repeat(self):
        receipts = Mock()
        receipts.find_one.side_effect = [None, {"user_id": 42}]
        cog = event.HappyNewYear2027CommandCog(Mock(db={"happy_new_year_2027": receipts}))
        message = Mock(content="Happy NEW YEAR", reply=AsyncMock())
        message.author.id = 42
        start = datetime.datetime(2026, 12, 31, 17, tzinfo=datetime.timezone.utc)
        with patch.object(event.datetime, "datetime") as clock:
            for seconds in (-1, 0, 86399, 86400):
                clock.now.return_value = start + datetime.timedelta(seconds=seconds)
                await cog.on_message(message)
                self.assertEqual(message.reply.await_count, int(seconds >= 0))
        self.assertEqual(receipts.find_one.call_count, 2)
        receipts.insert_one.assert_called_once_with({"user_id": 42, "timestamp": start})

    async def test_greeting_variants(self):
        receipts = Mock()
        receipts.find_one.return_value = None
        cog = event.HappyNewYear2027CommandCog(Mock(db={"happy_new_year_2027": receipts}))
        with patch.object(event.datetime, "datetime") as clock:
            clock.now.return_value = cog.start_time
            for content in ("Chuc mung nam moi!", "CMNM", "HappyNewYear", "HNY!",
                            "Giao thừa", "giao thua", "hello", "happy birthday"):
                with self.subTest(content=content):
                    message = Mock(content=content, reply=AsyncMock())
                    await cog.on_message(message)
                    self.assertEqual(message.reply.await_count, int(content not in ("hello", "happy birthday")))
