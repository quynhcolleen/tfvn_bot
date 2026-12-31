import io
import json
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pymongo.errors import AutoReconnect, DuplicateKeyError

from cogs.wrapped_up._wrapped_2026_data import LEGACY_PUBLICATION_COLLECTION, MEMBER_COLLECTION
from scripts.publish_wrapped_2026 import main, publish_batch, validate_batch


def sample_batch() -> dict:
    return {
        "guild_id": 100,
        "data_through": "2026-12-07",
        "members": [
            {
                "member_id": 200,
                "message_count": 3,
                "active_days": 2,
                "first_active_date": "2026-12-01",
                "last_active_date": "2026-12-02",
                "longest_streak_days": 2,
                "monthly_counts": [0] * 11 + [3],
                "weekday_counts": [0, 2, 1, 0, 0, 0, 0],
                "busiest_hour": 18,
                "peak_date": "2026-12-01",
                "peak_count": 2,
                "top_channels": [{"channel_id": 300, "count": 3}],
            }
        ],
    }


class TestWrappedBatchValidation(unittest.TestCase):
    def test_rejects_duplicate_members_and_nonaggregate_fields(self) -> None:
        duplicate = sample_batch()
        duplicate["members"].append(duplicate["members"][0])
        message_content = sample_batch()
        message_content["members"][0]["content"] = "Sample message"
        extra_channel_metadata = sample_batch()
        extra_channel_metadata["members"][0]["top_channels"][0]["name"] = "chat"

        for candidate in (duplicate, message_content, extra_channel_metadata):
            with self.subTest(fields=candidate["members"][0].keys()):
                with self.assertRaises(ValueError):
                    validate_batch(candidate)

    def test_rejects_outside_year_and_bad_totals(self) -> None:
        wrong_year = sample_batch()
        wrong_year["data_through"] = "2027-01-01"
        bad_total = sample_batch()
        bad_total["members"][0]["message_count"] = 4

        for candidate in (wrong_year, bad_total):
            with self.assertRaises(ValueError):
                validate_batch(candidate)

    def test_accepts_longest_message_metadata_and_legacy_rows(self) -> None:
        payload = sample_batch()
        self.assertNotIn("longest_messages", validate_batch(payload).members[0])
        entries = [
            {"message_id": 101, "channel_id": 300, "character_count": 500, "sent_date": "2026-12-01"},
            {"message_id": 102, "channel_id": 300, "character_count": 500, "sent_date": "2026-12-02"},
        ]
        payload["members"][0]["longest_messages"] = entries
        self.assertEqual(validate_batch(payload).members[0]["longest_messages"], entries)

    def test_rejects_invalid_longest_message_metadata(self) -> None:
        first = {"message_id": 101, "channel_id": 300, "character_count": 500, "sent_date": "2026-12-01"}
        second = {**first, "message_id": 102}
        for entries in (
            [{**first, "content": "This belongs in the lake"}],
            [{**first, "character_count": 0}],
            [{**first, "channel_id": "300"}],
            [{**first, "sent_date": "2026-12-03"}],
            [first, first],
            [second, first],
        ):
            with self.subTest(entries=entries):
                payload = sample_batch()
                payload["members"][0]["longest_messages"] = entries
                with self.assertRaisesRegex(ValueError, "Member row 1"):
                    validate_batch(payload)

    def test_cli_validates_stdin_as_default(self) -> None:
        output = io.StringIO()
        with (
            patch("sys.stdin", io.StringIO(json.dumps(sample_batch()))),
            patch("scripts.publish_wrapped_2026.publish_batch") as publish,
            redirect_stdout(output),
        ):
            main(["-"])

        publish.assert_not_called()
        self.assertIn("Validated through 2026-12-07 (1 member rows)", output.getvalue())

    def test_optional_totals_may_be_missing_zero_or_greater_than_message_count(self) -> None:
        for field in ("photo_count", "character_count", "word_count", "link_count"):
            payload = sample_batch()
            self.assertNotIn(field, validate_batch(payload).members[0])
            for count in (0, 8):
                with self.subTest(field=field, count=count):
                    payload["members"][0][field] = count
                    self.assertEqual(validate_batch(payload).members[0][field], count)

    def test_rejects_invalid_optional_totals(self) -> None:
        for field in ("photo_count", "character_count", "word_count", "link_count"):
            for count in (-1, True, 1.5, "3", None, 2**63):
                with self.subTest(field=field, count=count):
                    payload = sample_batch()
                    payload["members"][0][field] = count
                    with self.assertRaisesRegex(ValueError, "Invalid count"):
                        validate_batch(payload)

    def test_conversation_aggregates_accept_zero_valid_emoji_and_partner_ids(self) -> None:
        payload = sample_batch()
        member = payload["members"][0]
        member.update(reply_count=0, top_emojis=[], top_reply_partners=[])
        self.assertEqual(validate_batch(payload).members[0], member)

        member.update(
            reply_count=2,
            top_emojis=[{"emoji": "❤️", "count": 5}, {"emoji": "<a:wave_hi:100>", "count": 2}],
            top_reply_partners=[{"member_id": 210, "count": 1}, {"member_id": 220, "count": 1}],
        )
        self.assertEqual(validate_batch(payload).members[0], member)

    def test_conversation_aggregates_reject_invalid_replies_emoji_and_partners(self) -> None:
        for change in (
            {"reply_count": 4},
            {"reply_count": True},
            {"top_emojis": [{"emoji": "a message ❤️", "count": 1}]},
            {"top_emojis": [{"emoji": "❤", "count": 1, "text": "message"}]},
            {"top_emojis": [{"emoji": f"<:wave_hi:{2**63}>", "count": 1}]},
            {"top_emojis": [{"emoji": "❤️", "count": 1}] * 2},
            {"top_reply_partners": [{"member_id": 200, "count": 1}]},
            {"reply_count": 1, "top_reply_partners": [{"member_id": 210, "count": 2}]},
        ):
            with self.subTest(change=change):
                payload = sample_batch()
                payload["members"][0].update(change)
                with self.assertRaises(ValueError):
                    validate_batch(payload)


class TestWrappedPublication(unittest.TestCase):
    def setUp(self) -> None:
        self.calls = Mock()
        self.wrapped = self.calls.wrapped
        self.legacy_publications = self.calls.legacy_publications
        self.wrapped.find_one.return_value = None
        self.legacy_publications.find_one.return_value = None
        self.database = {
            MEMBER_COLLECTION: self.wrapped,
            LEGACY_PUBLICATION_COLLECTION: self.legacy_publications,
        }

    def test_stages_member_rows_and_advances_marker_in_same_collection(self) -> None:
        batch = validate_batch(sample_batch())
        self.assertTrue(publish_batch(self.database, batch))

        self.assertEqual(
            [call[0] for call in self.calls.mock_calls],
            [
                "wrapped.find_one",
                "legacy_publications.find_one",
                "wrapped.create_index",
                "wrapped.insert_many",
                "wrapped.replace_one",
            ],
        )
        self.assertTrue(self.wrapped.create_index.call_args.kwargs["unique"])
        guard, pointer = self.wrapped.replace_one.call_args.args
        self.assertEqual(pointer["_id"], batch.guild_id)
        self.assertEqual(pointer["guild_id"], batch.guild_id)
        self.assertEqual(pointer["data_through"], "2026-12-07")
        self.assertFalse(pointer["is_final"])
        self.assertEqual(guard["data_through"], {"$lt": "2026-12-07"})
        self.assertEqual(self.wrapped.find_one.call_args.args[0], {"_id": batch.guild_id})
        staged = list(self.wrapped.insert_many.call_args.args[0])
        self.assertEqual(staged, [{**batch.members[0], "guild_id": 100, "run_id": pointer["run_id"]}])

    def test_staging_failure_leaves_active_publication_untouched(self) -> None:
        self.wrapped.insert_many.side_effect = AutoReconnect()

        with self.assertRaises(AutoReconnect):
            publish_batch(self.database, validate_batch(sample_batch()))

        self.wrapped.replace_one.assert_not_called()

    def test_retry_of_already_published_cutoff_skips_staging(self) -> None:
        self.wrapped.find_one.return_value = {"_id": 100, "data_through": "2026-12-07"}

        self.assertFalse(publish_batch(self.database, validate_batch(sample_batch())))

        self.legacy_publications.find_one.assert_not_called()
        self.wrapped.insert_many.assert_not_called()
        self.wrapped.replace_one.assert_not_called()

    def test_older_legacy_marker_can_be_superseded(self) -> None:
        self.legacy_publications.find_one.return_value = {
            "_id": 100, "data_through": "2026-12-06", "is_final": False,
        }

        self.assertTrue(publish_batch(self.database, validate_batch(sample_batch())))

        self.wrapped.replace_one.assert_called_once()
        self.legacy_publications.replace_one.assert_not_called()

    def test_same_or_later_legacy_marker_skips_staging(self) -> None:
        for cutoff, final in (("2026-12-07", False), ("2026-12-08", False), ("2026-12-31", True)):
            with self.subTest(cutoff=cutoff):
                self.legacy_publications.find_one.return_value = {
                    "_id": 100, "data_through": cutoff, "is_final": final,
                }

                self.assertFalse(publish_batch(self.database, validate_batch(sample_batch())))
                self.wrapped.insert_many.assert_not_called()
                self.wrapped.replace_one.assert_not_called()

    def test_concurrent_first_publish_retries_only_if_cutoff_is_newer(self) -> None:
        for matched in (1, 0):
            with self.subTest(matched=matched):
                self.wrapped.replace_one.reset_mock()
                self.wrapped.replace_one.side_effect = [
                    DuplicateKeyError("already published"), SimpleNamespace(matched_count=matched)
                ]

                self.assertEqual(
                    publish_batch(self.database, validate_batch(sample_batch())), bool(matched)
                )

                first, retry = self.wrapped.replace_one.call_args_list
                self.assertEqual(first.args, retry.args)
                self.assertEqual(first.kwargs, {"upsert": True})
                self.assertEqual(retry.kwargs, {})

    def test_empty_full_year_batch_can_publish_final(self) -> None:
        batch = validate_batch({"guild_id": 100, "data_through": "2026-12-31", "members": []})

        self.assertTrue(publish_batch(self.database, batch))

        self.wrapped.insert_many.assert_not_called()
        self.assertTrue(self.wrapped.replace_one.call_args.args[1]["is_final"])
