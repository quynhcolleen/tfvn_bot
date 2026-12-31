from datetime import date
from io import BytesIO
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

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
    "character_count": 124_600,
    "word_count": 21_302,
    "link_count": 83,
    "longest_messages": [{"character_count": 2000, "sent_date": "2026-12-05"}],
    "photo_count": 46,
    "reply_count": 238,
    "top_emojis": [
        {"emoji": "❤️", "count": 42},
        {"emoji": "<:dance:123456789012345678>", "count": 25},
        {"emoji": "👩‍💻", "count": 13},
    ],
    "top_reply_partners": [{"member_id": 234567890123456789, "count": 37}],
}


class TestWrapped2026Cards(unittest.TestCase):
    def render(
        self, page, *, stats=STATS, cutoff=date(2026, 12, 7), channels=(), partners=(),
        emoji_images=None,
    ):
        return render_wrapped_card(
            page=page,
            title=PAGE_TITLES[page],
            stats=stats,
            data_through=cutoff,
            is_final=cutoff == date(2026, 12, 31),
            display_name="Nguyễn Minh Châu",
            channels=channels,
            partners=partners,
            emoji_images=emoji_images,
        )

    def test_every_page_produces_a_distinct_portrait_png(self):
        cards = set()
        for page, title in enumerate(PAGE_TITLES):
            with self.subTest(title=title):
                card = self.render(
                    page, channels=(("phòng-chung", 180),), partners=(("Minh Trần", 37),),
                )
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

    def test_overview_and_reply_counts_keep_the_last_digit_with_basic_layout(self):
        truetype = ImageFont.truetype

        def basic_font(*args, **kwargs):
            kwargs["layout_engine"] = ImageFont.Layout.BASIC
            return truetype(*args, **kwargs)

        with patch.object(ImageFont, "truetype", side_effect=basic_font):
            for page, count_field in ((0, "message_count"), (10, "reply_count")):
                with self.subTest(page=page):
                    # The two reply counts share the same percentage at one decimal place.
                    stats = STATS | {"message_count": 104_000}
                    self.assertNotEqual(
                        self.render(page, stats=stats | {count_field: 24_567}),
                        self.render(page, stats=stats | {count_field: 24_568}),
                    )

    def test_partial_month_and_missing_longest_messages_have_graphical_states(self):
        self.assertNotEqual(self.render(3, cutoff=date(2026, 1, 5)), self.render(3))
        legacy = {key: value for key, value in STATS.items() if key != "longest_messages"}
        self.assertNotEqual(self.render(8, stats=legacy), self.render(8))

    def test_channel_card_preserves_distinct_emoji_and_joined_sequences(self):
        for first, second in (("🌸", "🎮"), ("👩‍💻", "👩💻")):
            with self.subTest(emoji=first):
                self.assertNotEqual(
                    self.render(7, channels=((f"{first}-trò-chuyện", 180),)),
                    self.render(7, channels=((f"{second}-trò-chuyện", 180),)),
                )

    def test_channel_card_draws_decorative_separators_next_to_emoji(self):
        expected = self.render(7, channels=(("💬|chém-gió", 180),))
        for separator in ("︱", "｜"):
            with self.subTest(separator=separator):
                self.assertEqual(
                    self.render(7, channels=((f"💬{separator}chém-gió", 180),)), expected,
                )

    def test_channel_card_draws_the_rainbow_in_color_and_preserves_the_dashed_line(self):
        rendered = self.render(7, channels=(("🌈┆general", 180),))
        with Image.open(BytesIO(rendered)) as image:
            colors = image.crop((212, 327, 264, 381)).getcolors(4096)
            self.assertTrue(any(red > 220 and green < 140 for _, (red, green, _) in colors))
            self.assertTrue(any(blue > 175 and red < 120 for _, (red, _, blue) in colors))

            dash_rows = [
                any(image.getpixel((x, y))[0] > 180 for x in range(275, 287))
                for y in range(327, 382)
            ]
            dash_starts = sum(current and not previous for previous, current in zip(
                [False] + dash_rows[:-1], dash_rows, strict=True,
            ))
            self.assertEqual(dash_starts, 3)

    def test_channel_card_draws_symbols_without_an_emoji_in_the_name(self):
        self.assertNotEqual(
            self.render(7, channels=(("✦・tâm-sự", 180),)),
            self.render(7, channels=(("♡・tâm-sự", 180),)),
        )

    def test_photo_cards_distinguish_zero_and_unavailable_counts(self):
        legacy = {key: value for key, value in STATS.items() if key != "photo_count"}
        self.assertEqual(len({
            self.render(9), self.render(9, stats={**STATS, "photo_count": 0}),
            self.render(9, stats=legacy),
        }), 3)

    def test_reply_and_emoji_cards_distinguish_missing_and_empty_counts(self):
        for page, field, empty in ((10, "reply_count", 0), (11, "top_emojis", [])):
            with self.subTest(field=field):
                legacy = {key: value for key, value in STATS.items() if key != field}
                self.assertEqual(len({
                    self.render(page), self.render(page, stats={**STATS, field: empty}),
                    self.render(page, stats=legacy),
                }), 3)

    def test_emoji_ranking_composites_custom_artwork_and_falls_back_on_bad_images(self):
        token = "<:dance:123456789012345678>"
        color = (16, 231, 99)
        icon = Image.new("RGBA", (64, 64))
        ImageDraw.Draw(icon).rectangle((8, 8, 55, 55), fill=(*color, 255))
        with BytesIO() as artwork:
            icon.save(artwork, format="WEBP", lossless=True)
            rendered = self.render(11, emoji_images={token: artwork.getvalue()})
        with Image.open(BytesIO(rendered)) as image:
            self.assertEqual(image.getpixel((206, 534)), color)
            self.assertEqual(image.getpixel((179, 507)), (33, 25, 48))

        self.assertEqual(
            self.render(11, emoji_images={token: b"not an image"}), self.render(11),
        )

    def test_reply_partner_card_renders_visible_names_or_an_empty_state(self):
        self.assertNotEqual(self.render(12), self.render(12, partners=(("Minh Trần", 37),)))

    def test_writing_card_renders_each_total_and_distinguishes_missing_from_zero(self):
        original = self.render(13)
        for field in ("character_count", "word_count", "link_count"):
            with self.subTest(field=field):
                missing = {key: value for key, value in STATS.items() if key != field}
                zero = STATS | {field: 0}
                self.assertEqual(len({
                    original, self.render(13, stats=missing), self.render(13, stats=zero),
                }), 3)
