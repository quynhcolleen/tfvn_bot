import io
import json
from datetime import date
import unittest
from unittest.mock import patch

from cogs.wrapped_up._wrapped_2026_data import validate_member
from scripts.build_wrapped_2026 import build_batch, main


GUILD_ID = 101
MEMBER_ID = 201
FIRST_DAY = date(2026, 1, 1)
DATA_THROUGH = date(2026, 12, 7)


def message(message_id, timestamp, channel_id=40, **fields):
    return {
        "id": str(message_id),
        "guild_id": str(GUILD_ID),
        "channel_id": str(channel_id),
        "author": {"id": str(MEMBER_ID)},
        "timestamp": timestamp,
        "type": 0,
        **fields,
    }


class TestWrapped2026Builder(unittest.TestCase):
    def build(self, rows, **options):
        return build_batch(
            map(json.dumps, rows),
            **{
                "guild_id": GUILD_ID,
                "data_through": DATA_THROUGH,
                "coverage_start": FIRST_DAY,
                "coverage_through": DATA_THROUGH,
                **options,
            },
        )

    def test_activity_uses_vietnam_days_deduplication_and_deterministic_ties(self):
        first = message(1, "2025-12-31T17:00:00Z", content="sample")
        rows = [
            message(8, "2026-12-07T17:00:00Z"),
            message(7, "2025-12-31T16:59:59Z"),
            message(6, "2026-12-07T16:59:59Z", channel_id=44),
            message(5, "2026-01-04T03:00:00+07:00", channel_id=43),
            message(4, "2026-01-03T19:00:00Z"),
            message(3, "2026-01-01T19:00:00Z", channel_id=42, type=19),
            message(2, "2026-01-01T17:00:00Z", channel_id=41, content=""),
            first,
            {**first, "edited_timestamp": "2026-01-02T00:00:00Z", "content": "edited"},
        ]

        batch = self.build(rows, eligible_channel_ids=(40, 41, 42, 43))
        self.assertEqual(
            batch, self.build(reversed(rows), eligible_channel_ids=(43, 42, 41, 40)),
        )
        self.assertEqual(batch["data_through"], "2026-12-07")
        self.assertEqual(batch["guild_id"], GUILD_ID)
        self.assertEqual(batch["members"], [{
            "member_id": MEMBER_ID,
            "message_count": 6,
            "active_days": 4,
            "first_active_date": "2026-01-01",
            "last_active_date": "2026-12-07",
            "longest_streak_days": 2,
            "monthly_counts": [5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1],
            "weekday_counts": [1, 0, 0, 1, 2, 0, 2],
            "busiest_hour": 0,
            "peak_date": "2026-01-02",
            "peak_count": 2,
            "top_channels": [
                {"channel_id": 40, "count": 2},
                {"channel_id": 41, "count": 1},
                {"channel_id": 42, "count": 1},
            ],
            "longest_messages": [
                {"message_id": 1, "channel_id": 40, "character_count": 6, "sent_date": "2026-01-01"},
            ],
        }])
        validate_member(batch["members"][0], DATA_THROUGH)

    def test_longest_messages_use_available_lengths_and_keep_only_three_unique_ids(self):
        timestamp = "2026-01-01T17:00:00Z"
        rows = [
            message(12, timestamp, content_length=70),
            message(11, timestamp, channel_id=41, content_length=70, content="private message"),
            message(11, timestamp, channel_id=41, content_length=4000),
            message(10, timestamp, type=19, content="café🙂"),
            message(13, timestamp, content_length=0, content="overridden length"),
            message(14, timestamp),
            message(15, timestamp, content_length=2),
            message(16, timestamp, author={"id": 299}, content_length=2000),
        ]
        batch = self.build(rows)
        member, other_member = batch["members"]
        self.assertEqual(member["message_count"], 6)
        self.assertEqual(member["longest_messages"], [
            {"message_id": 11, "channel_id": 41, "character_count": 70, "sent_date": "2026-01-02"},
            {"message_id": 12, "channel_id": 40, "character_count": 70, "sent_date": "2026-01-02"},
            {"message_id": 10, "channel_id": 40, "character_count": 5, "sent_date": "2026-01-02"},
        ])
        self.assertEqual(other_member["longest_messages"][0]["message_id"], 16)
        self.assertNotIn("private message", json.dumps(batch))

    def test_explicit_length_must_be_a_nonnegative_bson_integer(self):
        for value in (-1, True, "500", None, 2**63):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "Line 1: content_length"):
                    self.build([message(1, "2026-01-01T00:00:00Z", content_length=value)])

    def test_scopes_ordinary_human_messages_and_separates_members(self):
        timestamp = "2026-01-01T00:00:00Z"
        unscoped = message(7, timestamp)
        unscoped.pop("guild_id")
        rows = [
            message(1, timestamp, author={"id": MEMBER_ID, "bot": True}),
            message(2, timestamp, webhook_id=500),
            message(3, timestamp, type=7),
            message(4, timestamp, flags=2),
            message(5, timestamp, guild_id=102),
            message(6, timestamp, guild_id=None),
            unscoped,
            message(8, timestamp, author={"id": 399}),
            message(9, timestamp),
        ]

        batch = self.build(rows)
        self.assertEqual(
            [(row["member_id"], row["message_count"]) for row in batch["members"]],
            [(MEMBER_ID, 1), (399, 1)],
        )
        self.assertEqual(batch["members"][0]["longest_messages"], [])

        scoped = self.build(rows, assume_guild_for_missing=True)
        self.assertEqual(scoped["members"][0]["message_count"], 2)

    def test_final_coverage_uses_the_last_completed_vietnam_day(self):
        last_day = date(2026, 12, 31)
        rows = [
            message(1, "2026-12-31T16:59:59.999Z"),
            message(2, "2026-12-31T17:00:00Z"),
        ]
        final = self.build(rows, data_through=last_day, coverage_through=last_day)
        self.assertEqual(final["members"][0]["message_count"], 1)
        self.assertEqual(final["members"][0]["last_active_date"], "2026-12-31")

        for options in (
            {"data_through": last_day},
            {"coverage_start": date(2026, 1, 2)},
        ):
            with self.subTest(options=options):
                with self.assertRaisesRegex(ValueError, "archive must cover"):
                    self.build(rows, **options)

    def test_empty_complete_archive_produces_an_empty_batch(self):
        self.assertEqual(self.build([])["members"], [])

    def test_cli_errors_before_writing_any_batch_and_omits_raw_message_content(self):
        argv = [
            "build_wrapped_2026",
            "--guild-id", str(GUILD_ID),
            "--data-through", DATA_THROUGH.isoformat(),
            "--coverage-start", FIRST_DAY.isoformat(),
            "--coverage-through", DATA_THROUGH.isoformat(),
        ]
        lines = [
            json.dumps(message(1, "2026-01-01T00:00:00Z")),
            json.dumps(message(2, "2026-01-01T00:00:00", content="private message")),
        ]
        with (
            patch("sys.argv", argv),
            patch("sys.stdin", io.StringIO("\n".join(lines))),
            patch("sys.stdout", new_callable=io.StringIO) as output,
            patch("sys.stderr", new_callable=io.StringIO) as errors,
        ):
            with self.assertRaises(SystemExit) as error:
                main()

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("Line 2: timestamp", errors.getvalue())
        self.assertNotIn("private message", errors.getvalue())
