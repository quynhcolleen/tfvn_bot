import asyncio
from datetime import date
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import discord
from discord.ext import commands
from pymongo.errors import AutoReconnect

from cogs.wrapped_up._wrapped_2026_data import (
    FIRST_DAY,
    LEGACY_PUBLICATION_COLLECTION,
    MEMBER_COLLECTION,
)
from cogs.wrapped_up._wrapped_2026_ui import Wrapped2026View
from cogs.wrapped_up.wrapped_2026 import UNAVAILABLE, Wrapped2026, read_recap, setup
from scripts.build_wrapped_2026 import build_batch


GUILD_ID = 100
MEMBER_ID = 200
CUTOFF = date(2026, 12, 7)


def publication(data_through=CUTOFF, *, run_id="active-run"):
    return {
        "run_id": run_id,
        "data_through": data_through.isoformat(),
        "is_final": data_through == date(2026, 12, 31),
    }


def member_row():
    message = {
        "id": "101", "type": 0, "guild_id": "100", "channel_id": "300",
        "timestamp": "2026-12-06T18:00:00+00:00", "author": {"id": "200"},
    }
    return build_batch(
        [json.dumps(message)], guild_id=GUILD_ID, data_through=CUTOFF,
        coverage_start=FIRST_DAY, coverage_through=CUTOFF,
    )["members"][0]


def database(pointer, row, *, standalone=None, legacy=None):
    def find_member(criteria, _projection):
        if "_id" in criteria:
            return pointer
        if isinstance(criteria["run_id"], str):
            return row
        return standalone

    return {
        MEMBER_COLLECTION: Mock(find_one=Mock(side_effect=find_member)),
        LEGACY_PUBLICATION_COLLECTION: Mock(find_one=Mock(return_value=legacy)),
    }


def interaction(user_id=MEMBER_ID, guild_id=GUILD_ID):
    user = Mock(spec=discord.Member, id=user_id, display_name="Thành viên")
    return SimpleNamespace(
        guild=SimpleNamespace(id=guild_id), guild_id=guild_id, user=user,
        app_permissions=discord.Permissions(attach_files=True, embed_links=True),
        response=SimpleNamespace(
            defer=AsyncMock(), send_message=AsyncMock(), is_done=Mock(return_value=False),
        ),
        edit_original_response=AsyncMock(),
    )


class TestWrappedReads(unittest.TestCase):
    def test_reads_exact_guild_generation_and_member(self):
        db = database(publication(), member_row())
        recap = read_recap(db, GUILD_ID, MEMBER_ID)
        self.assertEqual(recap.member["first_active_date"], "2026-12-07")
        self.assertEqual(recap.data_through, CUTOFF)
        self.assertFalse(recap.is_final)
        self.assertEqual(
            db[MEMBER_COLLECTION].find_one.call_args.args[0],
            {"guild_id": GUILD_ID, "run_id": "active-run", "member_id": MEMBER_ID},
        )
        self.assertNotIn("content", db[MEMBER_COLLECTION].find_one.call_args.args[1])
        self.assertEqual(db[MEMBER_COLLECTION].find_one.call_args.args[1]["longest_messages"], 1)
        self.assertEqual(db[MEMBER_COLLECTION].find_one.call_args.args[1]["photo_count"], 1)
        for field in (
            "reply_count", "top_emojis", "top_reply_partners",
            "character_count", "word_count", "link_count",
        ):
            self.assertEqual(db[MEMBER_COLLECTION].find_one.call_args.args[1][field], 1)
        self.assertEqual(db[MEMBER_COLLECTION].find_one.call_args_list[0].args[0], {"_id": GUILD_ID})
        db[LEGACY_PUBLICATION_COLLECTION].find_one.assert_not_called()

    def test_reads_standalone_report_without_a_publication(self):
        standalone = {**member_row(), "data_through": CUTOFF.isoformat()}
        db = database(None, None, standalone=standalone)
        recap = read_recap(db, GUILD_ID, MEMBER_ID)
        self.assertEqual(recap.data_through, CUTOFF)
        self.assertEqual(recap.member, standalone)

    def test_unpublished_staged_row_is_invisible(self):
        db = database(None, member_row())
        self.assertIsNone(read_recap(db, GUILD_ID, MEMBER_ID))
        self.assertEqual(db[MEMBER_COLLECTION].find_one.call_args.args[0], {
            "guild_id": GUILD_ID, "member_id": MEMBER_ID,
            "run_id": {"$exists": False}, "data_through": {"$exists": True},
        })

    def test_reads_legacy_publication_before_considering_standalone_row(self):
        row = member_row()
        db = database(None, row, standalone={}, legacy=publication())
        self.assertEqual(read_recap(db, GUILD_ID, MEMBER_ID).member, row)
        db[LEGACY_PUBLICATION_COLLECTION].find_one.assert_called_once()

    def test_unpublished_is_distinct_from_published_zero(self):
        db = database(None, None)
        self.assertIsNone(read_recap(db, GUILD_ID, MEMBER_ID))
        final = date(2026, 12, 31)
        recap = read_recap(database(publication(final), None), GUILD_ID, MEMBER_ID)
        self.assertTrue(recap.is_final)
        self.assertIsNone(recap.member)


class TestWrappedCommand(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bot = commands.Bot(command_prefix="!tfd ", intents=discord.Intents.none())
        self.bot._connection.user = SimpleNamespace(id=1234)
        self.bot.db = database(publication(), member_row())
        await setup(self.bot)
        self.cog = self.bot.get_cog("Wrapped2026")
        self.enterContext(patch(
            "cogs.wrapped_up._wrapped_2026_ui.render_wrapped_card",
            return_value=b"\x89PNG\r\n\x1a\n",
        ))

        async def run_in_test_thread(operation, *args, **kwargs):
            return operation(*args, **kwargs)

        self.enterContext(patch(
            "cogs.wrapped_up._wrapped_2026_ui.to_thread", side_effect=run_in_test_thread,
        ))

    async def asyncTearDown(self):
        await self.bot.close()

    async def command_context(self):
        channel = SimpleNamespace(
            type=discord.ChannelType.text,
            permissions_for=Mock(return_value=discord.Permissions(attach_files=True, embed_links=True)),
        )
        message = SimpleNamespace(
            _state=self.bot._connection, content="!tfd wrapped_2026",
            guild=SimpleNamespace(id=GUILD_ID, me=self.bot.user),
            author=Mock(spec=discord.Member, id=MEMBER_ID, display_name="Thành viên"),
            channel=channel,
            created_at=discord.utils.utcnow(), edited_at=None, attachments=[],
        )
        context = await self.bot.get_context(message)
        self.assertEqual(context.command.name, "wrapped_2026")
        context.send = AsyncMock(return_value=SimpleNamespace(edit=AsyncMock()))
        context.command.reset_cooldown(context)
        return context

    async def test_command_posts_public_card_with_requester_only_navigation(self):
        context = await self.command_context()
        await context.command.invoke(context)

        context.send.assert_awaited_once()
        result = context.send.await_args.kwargs
        self.assertNotIn("ephemeral", result)
        self.assertEqual(result["embed"].image.url, "attachment://wrapped-2026-1.png")
        self.assertIn("Thành viên · Tổng quan", result["file"].description)
        self.assertIn("1 tin nhắn", result["file"].description)
        view = result["view"]
        self.assertIsInstance(view, Wrapped2026View)
        self.assertIs(view.message, context.send.return_value)
        self.assertEqual(
            self.bot.db[MEMBER_COLLECTION].find_one.call_args.args[0],
            {"guild_id": GUILD_ID, "run_id": "active-run", "member_id": MEMBER_ID},
        )

        outsider = interaction(user_id=MEMBER_ID + 1)
        self.assertFalse(await view.interaction_check(outsider))
        self.assertTrue(outsider.response.send_message.await_args.kwargs["ephemeral"])
        self.assertFalse(await view.interaction_check(interaction(guild_id=GUILD_ID + 1)))
        outsider.edit_original_response.assert_not_awaited()

        owner = interaction()
        self.assertTrue(await view.interaction_check(owner))
        await view.next_button.callback(owner)
        owner.response.defer.assert_awaited_once_with()
        edit = owner.edit_original_response.await_args.kwargs
        self.assertEqual(edit["embed"].image.url, "attachment://wrapped-2026-2.png")
        self.assertIs(view.message, owner.edit_original_response.return_value)
        context.send.assert_awaited_once()
        self.cog.cog_unload()
        self.assertTrue(view.is_finished())

    async def test_zero_report_and_database_error_are_posted_in_channel(self):
        context = await self.command_context()
        self.bot.db[MEMBER_COLLECTION].find_one.side_effect = AutoReconnect("connection details")
        with self.assertLogs("cogs.wrapped_up.wrapped_2026", level="WARNING") as logs:
            await context.command.invoke(context)
        self.assertNotIn("connection details", "".join(logs.output))
        self.assertEqual(context.send.await_args.args, (UNAVAILABLE,))

        self.bot.db = database(publication(), None)
        context = await self.command_context()
        await context.command.invoke(context)
        result = context.send.await_args.kwargs
        self.assertIn("Chưa ghi nhận", result["file"].description)
        self.assertIsNone(result.get("view"))

    async def test_unload_while_reading_prevents_new_paginator(self):
        context = await self.command_context()
        started = asyncio.Event()
        released = asyncio.Event()

        async def paused_read(*_args):
            started.set()
            await released.wait()
            return read_recap(self.bot.db, GUILD_ID, MEMBER_ID)

        with patch.object(Wrapped2026, "get_recap", side_effect=paused_read):
            opening = asyncio.create_task(context.command.invoke(context))
            await started.wait()
            self.cog.cog_unload()
            released.set()
            await opening
        context.send.assert_awaited_once()
        self.assertEqual(context.send.await_args.args, (UNAVAILABLE,))

    async def test_unload_while_rendering_prevents_new_paginator(self):
        context = await self.command_context()
        started = asyncio.Event()
        released = asyncio.Event()

        async def paused_render(renderer, **kwargs):
            started.set()
            await released.wait()
            return renderer(**kwargs)

        with patch("cogs.wrapped_up._wrapped_2026_ui.to_thread", side_effect=paused_render):
            opening = asyncio.create_task(context.command.invoke(context))
            await started.wait()
            self.cog.cog_unload()
            released.set()
            await opening
        context.send.assert_awaited_once()
        self.assertEqual(context.send.await_args.args, (UNAVAILABLE,))
        self.assertNotIn("file", context.send.await_args.kwargs)
