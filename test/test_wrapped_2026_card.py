from datetime import date
from io import BytesIO
import unittest

from PIL import Image

from cogs.wrapped_up._wrapped_2026_card import CARD_SIZE, render_wrapped_card
from cogs.wrapped_up._wrapped_2026_ui import PAGE_TITLES


STATS = {
    "message_count": 780,
    "active_days": 123,
    "first_active_date": "2026-01-05",
    "last_active_date": "2026-12-07",
    "longest_streak_days": 12,
    "monthly_counts": list(range(10, 121, 10)),
    "weekday_counts": [90, 100, 110, 120, 130, 140, 90],
    "busiest_hour": 23,
    "peak_count": 38,
    "peak_date": "2026-12-05",
    "longest_messages": [{"character_count": 2000, "sent_date": "2026-12-05"}],
}


class TestWrapped2026Cards(unittest.TestCase):
    def render(self, page, *, stats=STATS, cutoff=date(2026, 12, 7), channels=()):
        return render_wrapped_card(
            page=page,
            title=PAGE_TITLES[page],
            stats=stats,
            data_through=cutoff,
            is_final=cutoff == date(2026, 12, 31),
            display_name="Nguyễn Minh Châu",
            channels=channels,
        )

    def test_every_page_produces_a_distinct_portrait_png(self):
        cards = set()
        for page, title in enumerate(PAGE_TITLES):
            with self.subTest(title=title):
                card = self.render(page, channels=(("phòng-chung", 180),))
                with Image.open(BytesIO(card)) as image:
                    self.assertEqual(image.size, CARD_SIZE)
                    self.assertEqual(image.format, "PNG")
                    image.load()
                cards.add(card)
        self.assertEqual(len(cards), len(PAGE_TITLES))

    def test_zero_activity_and_new_profile_values_change_the_card(self):
        original = self.render(0)
        self.assertNotEqual(self.render(0, stats=None), original)
        self.assertNotEqual(self.render(0, stats={**STATS, "message_count": 781}), original)
        self.assertEqual(self.render(0), original)

    def test_partial_month_and_missing_longest_messages_have_graphical_states(self):
        self.assertNotEqual(self.render(3, cutoff=date(2026, 1, 5)), self.render(3))
        legacy = {key: value for key, value in STATS.items() if key != "longest_messages"}
        self.assertNotEqual(self.render(8, stats=legacy), self.render(8))
