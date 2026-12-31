import io
import json
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cogs.wrapped_up._wrapped_2026_data import validate_member
from scripts.build_wrapped_2026 import build_batch, default_data_through, main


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


def archived_message(message_id, timestamp, **fields):
    return {
        "_id": {"$oid": "6b177a9fd7fa0600d5f30702"},
        "message_id": {"$numberLong": str(message_id)},
        "guild_id": str(GUILD_ID),
        "channel_id": {"$numberLong": "40"},
        "channel_name": "archive channel name",
        "author": "archive author name",
        "author_id": str(MEMBER_ID),
        "timestamp": {"$date": timestamp},
        "reply_to": None,
        "content": "",
        "attachments": [],
        "jump_url": "https://discord.com/channels/101/40/1",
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
            "reply_count": 1,
            "top_reply_partners": [],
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

    def test_archive_records_accept_extended_json_and_only_publish_aggregates(self):
        sent = datetime(2026, 1, 1, 18, tzinfo=timezone.utc)
        canonical_time = {"$numberLong": str(int(sent.timestamp() * 1000))}
        timestamp = "2026-01-02T00:00:00Z"
        rows = [
            archived_message(2, timestamp, guild_id={"$numberLong": str(GUILD_ID)},
                             reply_to={"$numberLong": "1"},
                             content="private phrase ❤️❤️ 👩‍👩‍👧‍👧 <a:party:300>"),
            archived_message(2, timestamp, reply_to="1", content="❤️"),
            archived_message(1, canonical_time, author_id={"$numberLong": "300"}),
            archived_message(3, "2024-08-18T15:43:09.230Z", content="a historical message ❤️"),
            archived_message(4, timestamp, author_bot=True),
            archived_message(5, timestamp, webhook_id="301"),
            archived_message(6, timestamp, type=7),
        ]
        batch = self.build(rows)
        member, partner = batch["members"]
        self.assertEqual(member["message_count"], 1)
        self.assertEqual(member["reply_count"], 1)
        self.assertEqual(member["top_reply_partners"], [{"member_id": 300, "count": 1}])
        self.assertEqual(member["top_emojis"], [
            {"emoji": "❤️", "count": 2},
            {"emoji": "<a:party:300>", "count": 1},
            {"emoji": "👩‍👩‍👧‍👧", "count": 1},
        ])
        self.assertEqual(partner["first_active_date"], "2026-01-02")
        self.assertEqual(partner["reply_count"], 0)
        self.assertEqual(partner["top_emojis"], [])
        for row in batch["members"]:
            validate_member(row, DATA_THROUGH)
        for private_value in ("private phrase", "archive channel name", "archive author name", "jump_url"):
            self.assertNotIn(private_value, json.dumps(batch))

    def test_native_reply_partners_are_resolved_only_in_the_same_snapshot(self):
        timestamp = "2026-01-02T00:00:00Z"
        rows = [
            message(10, timestamp, type=19, message_reference={"message_id": "1"}),
            message(11, timestamp, type=19, message_reference={"message_id": "2"}),
            message(12, timestamp, type=19, message_reference={"message_id": "2"}),
            message(13, timestamp, type=19, message_reference={"message_id": "3"}),
            message(14, timestamp, type=19, message_reference={"message_id": "4"}),
            message(15, timestamp, type=19, message_reference={"message_id": "5"}),
            message(16, timestamp, type=19, message_reference={"message_id": "6"}),
            message(17, timestamp, type=19, message_reference={"message_id": "7"}),
            message(18, timestamp, type=19, message_reference={"message_id": "1", "guild_id": 102}),
            message(19, timestamp, type=19),
            message(20, timestamp, type=0, message_reference={"message_id": "2"}),
            message(1, timestamp, author={"id": 300}),
            message(2, timestamp, author={"id": 400}),
            message(3, timestamp, author={"id": 301}),
            message(4, timestamp, author={"id": 302}),
            message(5, timestamp),
            message(6, "2025-12-31T16:59:59Z", author={"id": 900}),
            message(7, timestamp, guild_id=102, author={"id": 901}),
        ]
        batch = self.build(rows)
        member = batch["members"][0]
        self.assertEqual(member["reply_count"], 10)
        self.assertEqual(member["top_reply_partners"], [
            {"member_id": 400, "count": 2},
            {"member_id": 300, "count": 1},
            {"member_id": 301, "count": 1},
        ])
        validate_member(member, DATA_THROUGH)

    def test_emoji_rankings_require_content_coverage_and_keep_at_most_three_tokens(self):
        timestamp = "2026-01-02T00:00:00Z"
        positive = message(1, timestamp, content="👍🏻 👍🏻 😊 🔥 <:cat:301> <:outside:9223372036854775808>")
        member = self.build([positive])["members"][0]
        self.assertEqual(member["top_emojis"], [
            {"emoji": "👍🏻", "count": 2},
            {"emoji": "<:cat:301>", "count": 1},
            {"emoji": "🔥", "count": 1},
        ])
        missing = self.build([positive, message(2, timestamp, content_length=50)])["members"][0]
        self.assertNotIn("top_emojis", missing)
        self.assertEqual(missing["message_count"], 2)

    def test_text_totals_count_unique_messages_and_exclude_markup_from_words(self):
        timestamp = "2026-01-02T00:00:00Z"
        texts = [
            "Xin cha\u0300o, Việt Nam! 👋 <@123> <@!456> <@&789> <#999> <:wave:301>",
            "Đọc [ở đây](https://example.test/path_(one)) <HTTPS://example.test/path>",
            "www.example.test\nwww.example.test <t:1234567890:R>",
            "A @everyone @here </help:123>",
        ]
        rows = [archived_message(i, timestamp, content=text) for i, text in enumerate(texts, 1)]
        rows.extend([
            archived_message(1, timestamp, content="ignored duplicate"),
            archived_message(5, timestamp, content="ignored bot", author_bot=True),
            archived_message(6, timestamp, content="ignored guild", guild_id=999),
            archived_message(7, timestamp, content="", author_id=202),
        ])
        batch = self.build(rows)
        member, other = batch["members"]
        self.assertEqual(member["message_count"], 4)
        self.assertEqual(member["character_count"], sum(map(len, texts)))
        self.assertEqual(member["word_count"], 8)
        self.assertEqual(member["link_count"], 4)
        self.assertEqual(len(member["longest_messages"]), 3)
        for key in ("character_count", "word_count", "link_count"):
            self.assertEqual(other[key], 0)
        for row in (member, other):
            validate_member(row, DATA_THROUGH)
        self.assertNotIn("example.test", json.dumps(batch))
        self.assertNotIn("Xin", json.dumps(batch))

    def test_missing_measurements_only_suppress_the_affected_totals(self):
        timestamp = "2026-01-02T00:00:00Z"
        member = self.build([
            message(1, timestamp, content="abc", content_length=12, word_count=7, link_count=2),
            message(2, timestamp, content_length=5, link_count=0),
            message(3, timestamp, content="abc"),
        ])["members"][0]
        self.assertEqual(member["character_count"], 20)
        self.assertNotIn("word_count", member)
        self.assertEqual(member["link_count"], 2)
        self.assertEqual(member["longest_messages"][0]["character_count"], 12)

        member = self.build([
            message(1, timestamp, content="abc"), message(2, timestamp, word_count=0),
        ])["members"][0]
        self.assertNotIn("character_count", member)
        self.assertEqual(member["word_count"], 1)
        self.assertNotIn("link_count", member)
        self.assertEqual(member["longest_messages"][0]["character_count"], 3)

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

    def test_text_counts_must_fit_nonnegative_bson_integers(self):
        timestamp = "2026-01-01T00:00:00Z"
        for key in ("content_length", "word_count", "link_count"):
            for value in (-1, 1.5, True, None, "2", 2**63):
                with self.subTest(key=key, value=value):
                    with self.assertRaisesRegex(ValueError, f"Line 1: {key}"):
                        self.build([message(1, timestamp, **{key: value})])
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, "exceeds BSON integer range"):
                    self.build([
                        message(1, timestamp, **{key: 2**63 - 1}),
                        message(2, timestamp, **{key: 1}),
                    ])

    def test_photos_count_individual_uploads_with_normalized_count_precedence(self):
        timestamp = "2026-01-01T00:00:00Z"
        rows = [
            message(1, timestamp, attachments=[
                {"filename": "private-photo.dat", "content_type": "Image/PNG"},
                {"filename": "animation.GIF"},
                {"filename": "camera.HEIC", "content_type": "application/octet-stream"},
                {"filename": "document.png", "content_type": "application/pdf"},
                {"filename": "video.mp4", "content_type": "video/mp4"},
            ]),
            message(1, timestamp),  # A duplicate without metadata does not make the count unknown.
            message(2, timestamp, type=19, photo_count=2, attachments=[]),
            message(3, timestamp, photo_count=0, attachments=[{"filename": "ignored.png"}]),
            message(4, timestamp, attachments=[], embeds=[{"image": {"url": "https://e.test/a.png"}}],
                    sticker_items=[{"name": "sticker"}]),
            message(5, timestamp, author={"id": MEMBER_ID, "bot": True}, photo_count=20),
        ]
        batch = self.build(rows)
        member = batch["members"][0]
        self.assertEqual(member["message_count"], 4)
        self.assertEqual(member["photo_count"], 5)
        for private_field in ("private-photo.dat", "e.test", "attachments", "sticker"):
            self.assertNotIn(private_field, json.dumps(batch))

    def test_missing_photo_metadata_is_unknown_and_does_not_suppress_other_stats(self):
        timestamp = "2026-01-01T00:00:00Z"
        for fields in ({}, {"attachments": None}, {"attachments": [{"id": 1}]}):
            with self.subTest(fields=fields):
                member, other = self.build([
                    message(1, timestamp, photo_count=7),
                    message(2, timestamp, **fields),
                    message(3, timestamp, author={"id": 299}, attachments=[]),
                ])["members"]
                self.assertEqual(member["message_count"], 2)
                self.assertNotIn("photo_count", member)
                self.assertEqual(other["photo_count"], 0)

    def test_explicit_photo_count_must_be_a_nonnegative_bson_integer(self):
        timestamp = "2026-01-01T00:00:00Z"
        for value in (-1, True, "500", None, 2**63):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "Line 1: photo_count"):
                    self.build([message(1, timestamp, photo_count=value)])
        with self.assertRaisesRegex(ValueError, "Member photo_count exceeds BSON integer range"):
            self.build([message(1, timestamp, photo_count=2**63 - 1),
                        message(2, timestamp, photo_count=1)])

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


class TestWrapped2026BuilderCLI(unittest.TestCase):
    def run_cli(self, *args, stdin="", data_through=DATA_THROUGH, coverage_through=DATA_THROUGH):
        argv = [
            "build_wrapped_2026",
            "--guild-id", str(GUILD_ID),
            "--coverage-start", FIRST_DAY.isoformat(),
        ]
        if data_through is not None:
            argv.extend(("--data-through", data_through.isoformat()))
        if coverage_through is not None:
            argv.extend(("--coverage-through", coverage_through.isoformat()))

        output = io.StringIO()
        errors = io.StringIO()
        status = 0
        with (
            patch("sys.argv", [*argv, *args]),
            patch("sys.stdin", io.StringIO(stdin)),
            patch("sys.stdout", output),
            patch("sys.stderr", errors),
        ):
            try:
                main()
            except SystemExit as error:
                status = error.code
        return status, output.getvalue(), errors.getvalue()

    def test_file_output_matches_standard_output(self):
        row = archived_message(1, "2026-01-02T00:00:00Z", content="a private phrase ❤️")
        source = json.dumps(row)
        default_status, default_output, _ = self.run_cli(stdin=source)
        stdout_status, stdout_output, _ = self.run_cli("--output", "-", stdin=source)
        self.assertEqual((default_status, stdout_status), (0, 0))
        self.assertEqual(stdout_output, default_output)

        with TemporaryDirectory() as directory:
            output_file = Path(directory) / "wrapped-batch.json"
            output_file.write_text("old batch", encoding="utf-8")
            file_status, file_stdout, _ = self.run_cli("--output", str(output_file), stdin=source)
            self.assertEqual((file_status, file_stdout), (0, ""))
            file_output = output_file.read_text(encoding="utf-8")

        batch = json.loads(file_output)
        self.assertEqual(batch, json.loads(default_output))
        self.assertEqual(batch["members"][0]["top_emojis"], [{"emoji": "❤️", "count": 1}])
        self.assertNotIn("a private phrase", file_output)

    def test_invalid_input_preserves_previous_output(self):
        valid_row = json.dumps(archived_message(1, "2026-01-02T00:00:00Z"))
        with TemporaryDirectory() as directory:
            output_file = Path(directory) / "wrapped-batch.json"
            original = b'{"previous": true}\n'
            output_file.write_bytes(original)
            status, stdout, errors = self.run_cli(
                "--output", str(output_file), stdin=f"{valid_row}\ninvalid json\n",
            )
            self.assertEqual(output_file.read_bytes(), original)

        self.assertEqual((status, stdout), (2, ""))
        self.assertIn("Line 2: Invalid JSON", errors)

    def test_cannot_overwrite_the_source_archive(self):
        row = json.dumps(archived_message(1, "2026-01-02T00:00:00Z"))
        with TemporaryDirectory() as directory:
            source = Path(directory) / "messages.ndjson"
            source.write_text(row, encoding="utf-8")
            status, stdout, errors = self.run_cli(str(source), "--output", str(source))
            self.assertEqual(source.read_text(encoding="utf-8"), row)

        self.assertEqual((status, stdout), (2, ""))
        self.assertTrue(errors)

    def test_default_cutoff_uses_vietnam_calendar_and_caps_at_end_of_2026(self):
        for now, expected in (
            (datetime(2026, 12, 7, 16, 59, tzinfo=timezone.utc), date(2026, 12, 6)),
            (datetime(2026, 12, 7, 17, tzinfo=timezone.utc), DATA_THROUGH),
            (datetime(2027, 1, 10, tzinfo=timezone.utc), date(2026, 12, 31)),
        ):
            with self.subTest(now=now):
                self.assertEqual(default_data_through(now), expected)

    def test_omitted_cutoff_still_requires_complete_archive_coverage(self):
        with patch("scripts.build_wrapped_2026.default_data_through", return_value=DATA_THROUGH):
            status, stdout, _ = self.run_cli(data_through=None)
            self.assertEqual(status, 0)
            self.assertEqual(json.loads(stdout)["data_through"], DATA_THROUGH.isoformat())

            for watermark in (None, date(2026, 12, 6)):
                with self.subTest(watermark=watermark):
                    status, stdout, errors = self.run_cli(data_through=None, coverage_through=watermark)
                    self.assertEqual((status, stdout), (2, ""))
                    self.assertTrue(errors)
