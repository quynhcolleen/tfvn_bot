import asyncio
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from bson import BSON
import discord
from discord.ext import commands
from discord.gateway import DiscordWebSocket
from pymongo.errors import AutoReconnect

from cogs.mod_logs._embed_labels import EVENT_TITLES
from cogs.mod_logs._event_flags import CHANNEL_EVENT_FLAGS, DATABASE_EVENT_FLAGS
from cogs.mod_logs._events import AUDIT_EVENT, LOG_EMBED_FOOTER, capture_event
from cogs.settings._guild_variables import MOD_LOG_CHANNEL


EXTENSION = "cogs.mod_logs.mod_logs"
BOT_ID = 123456789012345670
ADMIN_ID = 123456789012345671
USER_ID = 123456789012345672
PUBLIC_PERMISSIONS = discord.Permissions(view_channel=True, send_messages=True, embed_links=True)


class ModLogCollection:
    def __init__(self):
        self.rows = {}
        self.create_index = Mock()
        self.bulk_write = Mock(side_effect=self.upsert)
        self.lost_acknowledgement = False

    def upsert(self, operations, *, ordered):
        assert not ordered
        for operation in operations:
            assert operation._upsert and set(operation._doc) == {"$setOnInsert"}
            document = operation._filter | operation._doc["$setOnInsert"]
            BSON.encode(document)
            self.rows.setdefault(operation._filter["_id"], document)
        if self.lost_acknowledgement:
            self.lost_acknowledgement = False
            raise AutoReconnect("Lost acknowledgement")


class ModLogConfigCollection:
    def __init__(self):
        self.enabled = {}
        self.find = Mock(side_effect=self.find_paused)
        self.update_one = Mock(side_effect=self.save)

    def find_paused(self, query, projection):
        assert query == {"enabled": False} and projection == {"_id": 1}
        return [{"_id": guild_id} for guild_id, enabled in self.enabled.items() if not enabled]

    def save(self, query, update, *, upsert):
        assert upsert
        self.enabled[query["_id"]] = update["$set"]["enabled"]


def _user(user_id: int) -> dict:
    return {
        "id": str(user_id), "username": f"user-{user_id}", "discriminator": "0", "avatar": None,
        "bot": user_id == BOT_ID,
    }


def _channel(guild_id: int, channel_id: int, *, private=False, embed=True, channel_type=0) -> dict:
    overwrites = []
    if private:
        overwrites = [
            {"id": str(guild_id), "type": 0, "allow": "0",
             "deny": str(discord.Permissions(view_channel=True).value)},
            {"id": str(BOT_ID), "type": 1,
             "allow": str(discord.Permissions(view_channel=True, send_messages=True).value),
             "deny": str(discord.Permissions(embed_links=not embed).value)},
        ]
    return {
        "id": str(channel_id), "guild_id": str(guild_id), "type": channel_type,
        "name": f"channel-{channel_id}", "position": 0, "permission_overwrites": overwrites,
    } | ({"bitrate": 64000, "user_limit": 0} if channel_type == 2 else {})


def _guild(state, guild_id: int, channel_id: int) -> discord.Guild:
    channels = [
        _channel(guild_id, channel_id),
        _channel(guild_id, channel_id + 1, private=True),
        _channel(guild_id, channel_id + 2, private=True),
        _channel(guild_id, channel_id + 3, private=True, embed=False),
        _channel(guild_id, channel_id + 4, private=True, channel_type=2),
    ]
    return discord.Guild(state=state, data={
        "id": str(guild_id), "name": f"guild-{guild_id}", "owner_id": str(ADMIN_ID),
        "roles": [{"id": str(guild_id), "name": "@everyone",
                   "permissions": str(PUBLIC_PERMISSIONS.value)}],
        "channels": channels,
        "members": [{"user": _user(user_id), "roles": [], "flags": 0}
                    for user_id in (BOT_ID, ADMIN_ID, USER_ID)],
    })


def _message(message_id: int, guild_id: int, channel_id: int, **fields) -> dict:
    return {
        "id": str(message_id), "guild_id": str(guild_id), "channel_id": str(channel_id),
        "author": _user(USER_ID), "type": 0, "content": "Tin nhắn", "pinned": False,
    } | fields


class TestModLogFlags(unittest.TestCase):
    def test_destinations_have_independent_flags_for_the_same_events(self):
        self.assertEqual(DATABASE_EVENT_FLAGS.keys(), CHANNEL_EVENT_FLAGS.keys())
        self.assertEqual(EVENT_TITLES.keys(), DATABASE_EVENT_FLAGS.keys())
        for flags in (DATABASE_EVENT_FLAGS, CHANNEL_EVENT_FLAGS):
            self.assertTrue(all(isinstance(value, bool) for value in flags.values()))
        self.assertTrue({
            "MESSAGE_DELETE_BULK", "CHANNEL_PINS_UPDATE", "MESSAGE_REACTION_REMOVE_ALL",
            "MESSAGE_POLL_VOTE_ADD", "PRESENCE_UPDATE", "TYPING_START", "CHANNEL_UPDATE",
            "THREAD_MEMBERS_UPDATE", "GUILD_ROLE_UPDATE", "GUILD_MEMBER_REMOVE", "GUILD_BAN_ADD",
            AUDIT_EVENT, "VOICE_STATE_UPDATE", "STAGE_INSTANCE_UPDATE", "INVITE_DELETE",
            "GUILD_SCHEDULED_EVENT_UPDATE", "AUTO_MODERATION_ACTION_EXECUTION",
            "INTEGRATION_UPDATE", "WEBHOOKS_UPDATE", "GUILD_EMOJIS_UPDATE", "GUILD_STICKERS_UPDATE",
            "GUILD_SOUNDBOARD_SOUNDS_UPDATE", "APPLICATION_COMMAND_PERMISSIONS_UPDATE",
            "INTERACTION_CREATE", "ENTITLEMENT_CREATE",
        }.issubset(DATABASE_EVENT_FLAGS))

    def test_investigation_profile_routes_evidence_and_staff_events(self):
        for event in ("MESSAGE_CREATE", "MESSAGE_REACTION_ADD", "MESSAGE_POLL_VOTE_ADD",
                      "INTERACTION_CREATE", "VOICE_CHANNEL_EFFECT_SEND"):
            with self.subTest(event=event):
                self.assertTrue(DATABASE_EVENT_FLAGS[event])
                self.assertFalse(CHANNEL_EVENT_FLAGS[event])
        for event in ("MESSAGE_UPDATE", "MESSAGE_DELETE", "MESSAGE_DELETE_BULK", "CHANNEL_UPDATE",
                      "GUILD_ROLE_UPDATE", "GUILD_MEMBER_UPDATE", "GUILD_BAN_ADD", AUDIT_EVENT,
                      "VOICE_STATE_UPDATE", "INVITE_CREATE", "AUTO_MODERATION_ACTION_EXECUTION"):
            with self.subTest(event=event):
                self.assertTrue(DATABASE_EVENT_FLAGS[event])
                self.assertTrue(CHANNEL_EVENT_FLAGS[event])
        for event in ("TYPING_START", "PRESENCE_UPDATE", "THREAD_LIST_SYNC", "VOICE_SERVER_UPDATE",
                      "SOUNDBOARD_SOUNDS", "ENTITLEMENT_CREATE"):
            with self.subTest(event=event):
                self.assertFalse(DATABASE_EVENT_FLAGS[event])
                self.assertFalse(CHANNEL_EVENT_FLAGS[event])


class TestModerationLogs(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.collection = ModLogCollection()
        self.log_config = ModLogConfigCollection()
        self.settings_collection = Mock()
        self.settings_collection.find.return_value = []
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        self.bot = commands.Bot(command_prefix="!tf ", intents=intents)
        await self.bot.__aenter__()
        self.addAsyncCleanup(self.bot.__aexit__, None, None, None)
        self.bot.db = {
            "mod_logs": self.collection,
            "mod_log_config": self.log_config,
            "global_variables": self.settings_collection,
        }
        state = self.bot._connection
        state.user = discord.ClientUser(state=state, data=_user(BOT_ID))
        state._add_guild(_guild(state, 10, 100))
        state._add_guild(_guild(state, 20, 200))
        self.original_parsers = state.parsers.copy()
        self.websocket = DiscordWebSocket(Mock(), loop=asyncio.get_running_loop())
        self.websocket.shard_id = None
        self.websocket.session_id = "local-gateway-session"
        self.websocket._discord_parsers = state.parsers
        self.websocket._dispatch = self.bot.dispatch
        self.bot.ws = self.websocket
        self.bot.http.send_message = AsyncMock(side_effect=self.send_message)
        await self.bot.load_extension("cogs.settings.variable_setting")
        self.settings = self.bot.get_cog("VariableSetting")
        self.sequence = 0
        self.sends = []
        await self.load_logger()

    async def load_logger(self):
        await self.bot.load_extension(EXTENSION)
        self.cog = self.bot.get_cog("ModerationLogs")
        self.enterContext(patch.object(sys.modules[EXTENSION], "_BATCH_DELAY", 0))

    async def send_message(self, channel_id, *, params):
        payload = params.payload
        self.sends.append((channel_id, payload))
        channel = self.bot.get_channel(channel_id)
        result = _message(9000 + len(self.sends), channel.guild.id, channel_id,
                          content="", embeds=payload["embeds"], author=_user(BOT_ID))
        await self.dispatch("MESSAGE_CREATE", result)
        return result

    async def dispatch(self, name, payload, *, sequence=None):
        self.sequence += 1
        await self.websocket.received_message(json.dumps({
            "op": 0, "t": name, "s": self.sequence if sequence is None else sequence, "d": payload,
        }))

    async def flush(self):
        await asyncio.wait_for(
            asyncio.gather(*(queue.join() for queue in self.cog._queues.values())), timeout=3,
        )

    def rows(self, name):
        return [row for row in self.collection.rows.values() if row["event_name"] == name]

    async def invoke_log_switch(self, mode: str = "") -> str:
        message = self.bot._connection.create_message(
            channel=self.bot.get_channel(100),
            data=_message(790, 10, 100, content=f"!tf mod_logs {mode}", author=_user(ADMIN_ID)),
        )
        ctx = await self.bot.get_context(message)
        ctx.send = AsyncMock()
        await self.bot.invoke(ctx)
        return ctx.send.call_args.args[0]

    async def test_default_message_routing_begins_before_ready_or_channel_configuration(self):
        self.bot.global_vars[MOD_LOG_CHANNEL] = "101"
        await self.dispatch("MESSAGE_CREATE", _message(801, 10, 100, content="Trước khi đặt kênh"))
        await self.dispatch("MESSAGE_DELETE", {"id": "780", "guild_id": "10", "channel_id": "100"})
        dm = _message(802, 10, 700)
        del dm["guild_id"]
        await self.dispatch("MESSAGE_CREATE", dm)
        await self.flush()
        self.assertFalse(self.bot.is_ready())
        self.assertEqual(self.bot.guild_vars, {})
        self.assertEqual(self.sends, [])
        event, = self.rows("MESSAGE_CREATE")
        self.assertEqual(event["guild_id"], 10)
        self.assertEqual(event["ids"], {"channel_id": 100, "message_id": 801, "author_id": USER_ID})
        self.assertEqual(event["details"]["data"]["content"], "Trước khi đặt kênh")
        self.assertEqual(event["captured_at"].utcoffset().total_seconds(), 0)
        self.collection.create_index.assert_called_once_with(
            [("guild_id", 1), ("captured_at", -1)], name="guild_captured_at",
        )

        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        await self.dispatch("MESSAGE_CREATE", _message(803, 10, 100))
        await self.dispatch("MESSAGE_UPDATE", _message(803, 10, 100, content="Đã sửa"))
        await self.flush()
        self.assertEqual(len(self.rows("MESSAGE_CREATE")), 2)
        embed, = self.sends[0][1]["embeds"]
        self.assertEqual(embed["title"], "Đã sửa tin nhắn")
        self.assertEqual(embed["url"], "https://discord.com/channels/10/100/803")
        self.assertIn(f"**Tác giả** · <@{USER_ID}>", embed["description"])

    async def test_flags_can_enable_channel_only_and_echoed_embeds_do_not_loop(self):
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        with (
            patch.dict(DATABASE_EVENT_FLAGS, {"MESSAGE_CREATE": False, "MESSAGE_UPDATE": False}),
            patch.dict(CHANNEL_EVENT_FLAGS, {"MESSAGE_CREATE": True, "MESSAGE_UPDATE": False}),
        ):
            content = f"**in đậm** @everyone\n<#123456789012345674> <@{USER_ID}>"
            await self.dispatch("MESSAGE_CREATE", _message(801, 10, 100, content=content))
            await self.dispatch("MESSAGE_UPDATE", _message(801, 10, 100, content="Bị tắt"))
            await self.flush()
            channel_id, payload = self.sends[0]
            self.assertEqual(channel_id, 101)
            self.assertEqual(payload["allowed_mentions"], {"parse": []})
            self.assertEqual(len(payload["embeds"]), 1)
            embed = payload["embeds"][0]
            self.assertEqual(embed["footer"]["text"], LOG_EMBED_FOOTER)
            text = embed["fields"][0]["value"]
            self.assertEqual(text.splitlines()[0], r"\*\*in đậm\*\* @" + "\u200beveryone")
            self.assertEqual(text.splitlines()[1], f"<\u200b#123456789012345674> <\u200b@\u200b{USER_ID}>")
            self.assertIn(f"<@{USER_ID}>", embed["description"])
            self.assertEqual(len(self.sends), 1)
            self.assertEqual(self.collection.rows, {})

    async def test_mod_log_command_pauses_both_destinations_for_its_guild(self):
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        self.settings.save_variable(20, MOD_LOG_CHANNEL, "201")
        pending = capture_event(
            self.bot._connection, "MESSAGE_DELETE", _message(801, 10, 100), "older-session", 1,
        )
        self.assertIn("Đã tắt", await self.invoke_log_switch("off"))
        self.assertEqual(self.log_config.enabled, {10: False})
        self.cog.log_to_database(pending)
        self.cog.log_to_channel(pending)
        await self.dispatch("MESSAGE_CREATE", _message(802, 10, 100))
        await self.dispatch("MESSAGE_DELETE", _message(803, 10, 100))
        await self.dispatch("MESSAGE_DELETE", _message(804, 20, 200))
        await self.flush()

        self.assertEqual(self.rows("MESSAGE_CREATE"), [])
        self.assertEqual([row["ids"]["message_id"] for row in self.rows("MESSAGE_DELETE")], [804])
        self.assertEqual([channel for channel, _ in self.sends], [201])

        self.assertIn("Đã bật", await self.invoke_log_switch("on"))
        await self.dispatch("MESSAGE_CREATE", _message(805, 10, 100))
        await self.dispatch("MESSAGE_DELETE", _message(806, 10, 100))
        await self.flush()

        self.assertEqual([row["ids"]["message_id"] for row in self.rows("MESSAGE_CREATE")], [805])
        self.assertEqual([row["ids"]["message_id"] for row in self.rows("MESSAGE_DELETE")], [804, 806])
        self.assertEqual([channel for channel, _ in self.sends], [201, 101])

    async def test_mod_log_switch_loads_the_saved_state_without_the_settings_cog(self):
        self.assertIn("đang **bật**", await self.invoke_log_switch())
        self.assertEqual(self.log_config.enabled, {})
        self.assertIn("Đã tắt", await self.invoke_log_switch("OFF"))

        await self.bot.unload_extension(EXTENSION)
        await self.bot.unload_extension("cogs.settings.variable_setting")
        del self.bot.guild_vars
        await self.load_logger()
        self.assertIn("đang **tắt**", await self.invoke_log_switch())
        self.assertIn("Dùng", await self.invoke_log_switch("off channel"))

        self.log_config.update_one.side_effect = AutoReconnect("offline")
        self.assertIn("Không lưu được", await self.invoke_log_switch("on"))
        self.assertIn("đang **tắt**", await self.invoke_log_switch())
        await self.dispatch("MESSAGE_CREATE", _message(801, 10, 100))
        await self.flush()
        self.assertEqual(self.collection.rows, {})
        self.assertEqual(self.log_config.enabled, {10: False})

    async def test_mod_log_switch_requires_administrator_and_guild_context(self):
        for guild_id, administrator, error in (
            (10, False, commands.MissingPermissions),
            (None, True, commands.NoPrivateMessage),
        ):
            ctx = SimpleNamespace(
                guild=self.bot.get_guild(guild_id),
                permissions=discord.Permissions(administrator=administrator),
            )
            with self.assertRaises(error):
                for check in self.cog.mod_logs.checks:
                    await discord.utils.maybe_coroutine(check, ctx)

    async def test_logger_retries_loading_saved_preferences_before_recording(self):
        await self.bot.unload_extension(EXTENSION)
        self.log_config.find.side_effect = [AutoReconnect("offline"), [{"_id": 10}]]
        with self.assertLogs("cogs.mod_logs.mod_logs", level="WARNING"):
            await self.load_logger()
        self.assertIsNone(self.cog._paused_guilds)
        await self.dispatch("MESSAGE_CREATE", _message(801, 20, 200))

        ready = asyncio.Event()
        self.cog._ensure_index = AsyncMock(side_effect=ready.set)
        with patch.object(sys.modules[EXTENSION], "_CONFIG_RETRY_DELAY", 0):
            await asyncio.wait_for(ready.wait(), timeout=3)
        await self.dispatch("MESSAGE_CREATE", _message(802, 10, 100))
        await self.dispatch("MESSAGE_CREATE", _message(803, 20, 200))
        await self.flush()
        self.assertEqual([row["ids"]["message_id"] for row in self.rows("MESSAGE_CREATE")], [803])

    async def test_prompt_rejects_invalid_channels_and_switches_queued_delivery_live(self):
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        self.settings.save_variable(20, MOD_LOG_CHANNEL, "201")
        guild = self.bot.get_guild(10)
        ctx = SimpleNamespace(guild=guild, channel=guild.get_channel(100),
                              author=guild.get_member(ADMIN_ID), send=AsyncMock())
        replies = iter(("< #100>", "100", "201", "103", "104", "<#102>"))

        async def wait_for(event, *, check, timeout):
            reply = SimpleNamespace(content=next(replies), author=ctx.author,
                                    channel=ctx.channel, guild=guild)
            self.assertTrue(check(reply))
            return reply

        await self.dispatch("MESSAGE_DELETE", _message(801, 10, 100))
        await self.dispatch("MESSAGE_DELETE", _message(802, 20, 200))
        with patch.object(self.bot, "wait_for", side_effect=wait_for):
            await self.settings.set_variable.callback(self.settings, ctx, MOD_LOG_CHANNEL)
        await self.flush()
        self.assertEqual(self.bot.guild_vars, {10: {MOD_LOG_CHANNEL: "102"}, 20: {MOD_LOG_CHANNEL: "201"}})
        self.assertEqual([channel_id for channel_id, _ in self.sends], [102, 201])
        self.assertEqual(self.settings_collection.update_one.call_args.args[0],
                         {"name": MOD_LOG_CHANNEL, "guild_id": 10})
        responses = [call.args[0] for call in ctx.send.call_args_list]
        self.assertEqual(sum("không xem được" in response for response in responses), 4)

    async def test_cached_and_uncached_message_edits_deletes_and_bulk_delete(self):
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        await self.dispatch("MESSAGE_CREATE", _message(801, 10, 100, content="Trước"))
        await self.dispatch("MESSAGE_UPDATE", _message(801, 10, 100, content="Sau"))
        self.assertEqual(self.bot.cached_messages[-1].content, "Sau")
        raw_delete = {"id": "801", "guild_id": "10", "channel_id": "100"}
        await self.dispatch("MESSAGE_DELETE", raw_delete)
        self.assertEqual(list(self.bot.cached_messages), [])
        await self.dispatch("MESSAGE_UPDATE", _message(
            802, 10, 100, content="Sửa khi thiếu cache", embeds=[{"title": "Nội dung nhúng hiện có"}],
        ))
        await self.dispatch("MESSAGE_DELETE", raw_delete | {"id": "802"})
        await self.dispatch("MESSAGE_DELETE", raw_delete | {"id": "803", "content": "Text từ dispatch"})
        await self.dispatch("MESSAGE_DELETE_BULK", {"ids": ["804", "805"],
                                                    "guild_id": "10", "channel_id": "100"})
        await self.flush()

        edit, uncached_edit = self.rows("MESSAGE_UPDATE")
        self.assertEqual(edit["details"]["before"]["content"], "Trước")
        self.assertEqual(edit["details"]["data"]["content"], "Sau")
        self.assertNotIn("before", uncached_edit["details"])
        self.assertEqual(uncached_edit["details"]["data"]["content"], "Sửa khi thiếu cache")
        cached_delete, uncached_delete, delete_with_text = self.rows("MESSAGE_DELETE")
        self.assertEqual(cached_delete["details"]["before"]["content"], "Sau")
        self.assertEqual(uncached_delete["ids"], {"channel_id": 100, "message_id": 802})
        self.assertEqual(delete_with_text["details"]["data"]["content"], "Text từ dispatch")
        bulk, = self.rows("MESSAGE_DELETE_BULK")
        self.assertEqual(bulk["details"]["data"], {"count": 2, "message_ids": [804, 805]})
        embeds = self.sends[0][1]["embeds"]
        self.assertEqual(len(embeds), 6)
        self.assertEqual(embeds[-1]["title"], "Đã xóa 2 tin nhắn")
        self.assertIn("`804`  `805`", embeds[-1]["description"])
        self.assertEqual([(field["name"], field["value"]) for field in embeds[0]["fields"][:2]],
                         [("Trước khi sửa", "Trước"), ("Sau khi sửa", "Sau")])
        self.assertEqual(embeds[1]["fields"][0]["name"], "Nội dung đã xóa")
        self.assertNotIn("url", embeds[1])
        self.assertEqual(embeds[2]["title"], "Đã cập nhật tin nhắn")
        self.assertEqual(embeds[2]["fields"][0]["name"], "Nội dung hiện tại")

    async def test_link_previews_and_embed_visibility_have_distinct_titles_from_text_edits(self):
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        message = _message(801, 10, 100, content="https://example.test", embeds=[], flags=0)
        await self.dispatch("MESSAGE_CREATE", message)
        preview = {"type": "link", "title": "Trang ví dụ", "url": "https://example.test"}
        message["embeds"] = [preview]
        await self.dispatch("MESSAGE_UPDATE", message)
        message["flags"] = discord.MessageFlags(crossposted=True).value
        await self.dispatch("MESSAGE_UPDATE", message)
        message["content"] = "Xem https://example.test"
        await self.dispatch("MESSAGE_UPDATE", message)
        suppressed = message | {"flags": discord.MessageFlags(crossposted=True, suppress_embeds=True).value,
                                "embeds": []}
        await self.dispatch("MESSAGE_UPDATE", suppressed)
        await self.dispatch("MESSAGE_UPDATE", message)
        await self.flush()

        preview_log, metadata_log, edit_log, hidden_log, restored_log = self.sends[0][1]["embeds"]
        self.assertEqual(preview_log["title"], "Đã cập nhật nội dung nhúng")
        self.assertIn("Trang ví dụ", preview_log["fields"][0]["value"])
        self.assertNotIn("Sau khi sửa", {field["name"] for field in preview_log["fields"]})
        self.assertEqual(metadata_log["title"], "Đã cập nhật tin nhắn")
        self.assertTrue(all("Nội dung nhúng" not in field["value"] for field in metadata_log["fields"]))
        self.assertEqual(edit_log["title"], "Đã sửa tin nhắn")
        self.assertEqual(hidden_log["title"], "Đã ẩn nội dung nhúng")
        self.assertEqual(restored_log["title"], "Đã hiện lại nội dung nhúng")
        self.assertEqual(self.rows("MESSAGE_UPDATE")[0]["details"]["data"]["embeds"], [preview])

    async def test_channel_permission_changes_show_names_and_transitions(self):
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        await self.dispatch("CHANNEL_UPDATE", _channel(10, 100, private=True) | {"topic": "Nội quy"})
        await self.dispatch("CHANNEL_CREATE", _channel(10, 105, private=True))
        await self.flush()

        embed, created = self.sends[0][1]["embeds"]
        self.assertIn("<#100>", embed["description"])
        changes = next(field["value"] for field in embed["fields"] if field["name"] == "Thay đổi")
        self.assertIn("**Chủ đề** · Trống → Nội quy", changes)
        self.assertIn("Kế thừa → Từ chối · Xem kênh", changes)
        self.assertIn(f"<@{BOT_ID}>", changes)
        self.assertNotIn("permission_overwrites", changes)
        details = next(field["value"] for field in created["fields"] if field["name"] == "Chi tiết")
        self.assertIn("Từ chối · Xem kênh", details)

    async def test_live_permission_recheck_keeps_logs_out_of_public_channel(self):
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        await self.dispatch("MESSAGE_DELETE", _message(801, 10, 100))
        with self.assertLogs("cogs.mod_logs.mod_logs", level="WARNING") as messages:
            await self.dispatch("CHANNEL_UPDATE", _channel(10, 101))
            await self.flush()
        self.assertEqual(self.sends, [])
        self.assertIn("failed to deliver 2 events", " ".join(messages.output))
        self.assertEqual(len(self.rows("MESSAGE_DELETE")), 1)
        diff, = self.rows("CHANNEL_UPDATE")
        self.assertEqual(len(diff["details"]["before"]["permission_overwrites"]), 2)
        self.assertEqual(diff["details"]["data"]["permission_overwrites"], [])

    async def test_replayed_gateway_sequence_and_occurrence_ids_are_idempotent(self):
        edit = _message(800, 10, 100, content="Đã chỉnh sửa")
        await self.dispatch("MESSAGE_UPDATE", edit, sequence=100)
        self.collection.lost_acknowledgement = True
        await self.flush()
        self.assertEqual(self.collection.bulk_write.call_count, 2)
        first, = self.rows("MESSAGE_UPDATE")
        await self.dispatch("MESSAGE_UPDATE", edit, sequence=100)
        await self.dispatch("MESSAGE_UPDATE", edit, sequence=101)
        await self.dispatch("MESSAGE_CREATE", _message(801, 10, 100), sequence=102)
        self.websocket.session_id = "new-gateway-session"
        await self.dispatch("MESSAGE_UPDATE", edit, sequence=100)
        await self.dispatch("MESSAGE_CREATE", _message(801, 10, 100), sequence=101)
        await self.dispatch("MESSAGE_CREATE", _message(801, 20, 200), sequence=102)
        await self.flush()
        self.assertEqual(len(self.rows("MESSAGE_UPDATE")), 3)
        self.assertEqual(self.collection.rows[first["_id"]], first)
        self.assertEqual(len(self.rows("MESSAGE_CREATE")), 2)
        for identifier in self.collection.rows:
            self.assertRegex(identifier, r"^[a-f0-9]{64}$")

    async def test_audit_context_is_scoped_to_the_guild(self):
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        for guild_id in (10, 20):
            await self.dispatch("GUILD_BAN_ADD", {"guild_id": str(guild_id), "user": _user(USER_ID)})
        await self.dispatch(AUDIT_EVENT, {
            "guild_id": "10", "id": "991", "user_id": str(ADMIN_ID), "target_id": str(USER_ID),
            "action_type": 22, "reason": "**spam** @here",
        })
        await self.flush()
        ban, other_ban = self.rows("GUILD_BAN_ADD")
        self.assertEqual(ban["details"]["audit"], {
            "audit_entry_id": 991, "action_type": 22, "moderator_id": ADMIN_ID, "reason": "**spam** @here",
        })
        self.assertNotIn("audit", other_ban["details"])
        ban_embed, audit_embed = self.sends[0][1]["embeds"]
        self.assertEqual(audit_embed["title"], "Nhật ký quản trị · Cấm thành viên")
        for embed in (ban_embed, audit_embed):
            self.assertIn(f"**Người thực hiện** · <@{ADMIN_ID}>", embed["description"])
            self.assertEqual(embed["fields"][0]["name"], "Lý do")
            self.assertEqual(embed["fields"][0]["value"], r"\*\*spam\*\* @" + "\u200bhere")

    async def test_voice_presence_and_roles_capture_previous_cache_values(self):
        await self.bot.unload_extension(EXTENSION)
        self.enterContext(patch.dict(DATABASE_EVENT_FLAGS, {
            "PRESENCE_UPDATE": True, "VOICE_SERVER_UPDATE": True,
        }))
        await self.load_logger()
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        voice = {"guild_id": "10", "user_id": str(USER_ID), "channel_id": "104",
                 "session_id": "voice-session", "mute": False, "deaf": False}
        await self.dispatch("VOICE_STATE_UPDATE", voice)
        await self.dispatch("VOICE_STATE_UPDATE", voice | {"channel_id": None})
        await self.dispatch("VOICE_SERVER_UPDATE", {"guild_id": "10", "endpoint": "voice.example",
                                                    "token": "data-that-must-not-be-stored"})
        presence = {"guild_id": "10", "user": {"id": str(USER_ID)}, "status": "online",
                    "activities": [], "client_status": {"desktop": "online"}}
        await self.dispatch("PRESENCE_UPDATE", presence)
        await self.dispatch("PRESENCE_UPDATE", presence | {"status": "idle"})
        role = {"id": "303", "name": "Cũ", "permissions": "0", "position": 1,
                "colors": {"primary_color": 1, "secondary_color": None, "tertiary_color": None}}
        await self.dispatch("GUILD_ROLE_CREATE", {"guild_id": "10", "role": role})
        role = role | {"name": "Mới", "permissions": str(discord.Permissions(manage_messages=True).value)}
        await self.dispatch("GUILD_ROLE_UPDATE", {"guild_id": "10", "role": role})
        await self.flush()

        old_voice, new_voice = self.rows("VOICE_STATE_UPDATE")
        self.assertIsNone(old_voice["details"]["before"]["channel_id"])
        self.assertEqual(new_voice["details"]["before"]["channel_id"], "104")
        self.assertNotIn("session_id", new_voice["details"]["data"])
        self.assertNotIn("token", self.rows("VOICE_SERVER_UPDATE")[0]["details"]["data"])
        self.assertEqual(self.rows("PRESENCE_UPDATE")[-1]["details"]["before"]["status"], "online")
        self.assertEqual(self.rows("GUILD_ROLE_UPDATE")[0]["details"]["before"]["name"], "Cũ")
        voice_join, voice_leave, _, role_update = self.sends[0][1]["embeds"]
        self.assertEqual(voice_join["title"], "Đã vào kênh thoại")
        self.assertEqual(voice_leave["title"], "Đã rời kênh thoại")
        self.assertIn("**Kênh thoại trước** · <#104>", voice_leave["description"])
        changes = next(field["value"] for field in role_update["fields"] if field["name"] == "Thay đổi")
        self.assertIn("**Tên** · Cũ → Mới", changes)
        self.assertIn("**Cấp quyền** · Quản lý tin nhắn", changes)

    async def test_database_failure_keeps_channel_delivery_running(self):
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        self.collection.bulk_write.side_effect = AutoReconnect("offline")
        with self.assertLogs("cogs.mod_logs.mod_logs", level="WARNING") as messages:
            await self.dispatch("MESSAGE_DELETE", _message(801, 10, 100))
            await self.flush()
        self.assertEqual(self.collection.bulk_write.call_count, 2)
        self.assertEqual(len(self.sends), 1)
        self.assertIn("database failed to deliver 1 events", " ".join(messages.output))

    async def test_channel_failure_keeps_database_and_other_guilds_running(self):
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        self.settings.save_variable(20, MOD_LOG_CHANNEL, "201")

        async def send(channel_id, *, params):
            if channel_id == 101:
                raise discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "missing access")
            return await self.send_message(channel_id, params=params)

        self.bot.http.send_message.side_effect = send
        with self.assertLogs("cogs.mod_logs.mod_logs", level="WARNING") as messages:
            await self.dispatch("MESSAGE_DELETE", _message(801, 10, 100))
            await self.dispatch("MESSAGE_DELETE", _message(802, 20, 200))
            await self.flush()
        self.assertEqual(len(self.rows("MESSAGE_DELETE")), 2)
        self.assertEqual([channel_id for channel_id, _ in self.sends], [201])
        self.assertIn("channel failed to deliver 1 events (Forbidden)", " ".join(messages.output))

    async def test_database_queue_overflow_leaves_room_in_the_channel_queue(self):
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        queue = self.cog._queues["database"]
        with patch.dict(CHANNEL_EVENT_FLAGS, {"MESSAGE_DELETE": False}):
            payload = {"id": "801", "guild_id": "10", "channel_id": "100"}
            for _ in range(queue.maxsize):
                await self.dispatch("MESSAGE_DELETE", payload)
        self.assertTrue(queue.full())
        with self.assertLogs("cogs.mod_logs.mod_logs", level="WARNING") as messages:
            await self.dispatch("MESSAGE_DELETE", payload | {"id": "802"})
            await self.flush()
        self.assertEqual(len(self.rows("MESSAGE_DELETE")), 1)
        references = self.sends[0][1]["embeds"][0]["fields"][-1]["value"]
        self.assertIn("Tin nhắn `802`", references)
        self.assertIn("database queue overflow dropped 1 events", " ".join(messages.output))

    async def test_channel_batches_fit_discord_limits(self):
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        for message_id in range(801, 815):
            await self.dispatch("MESSAGE_DELETE", _message(message_id, 10, 100, content="*" * 2000))
        await self.flush()
        self.assertGreater(len(self.sends), 1)
        self.assertEqual(sum(len(payload["embeds"]) for _, payload in self.sends), 14)
        for _, payload in self.sends:
            embeds = [discord.Embed.from_dict(item) for item in payload["embeds"]]
            self.assertLessEqual(len(embeds), 10)
            self.assertLessEqual(sum(map(len, embeds)), 6000)

    async def test_bulk_delete_shows_all_100_message_ids(self):
        self.settings.save_variable(10, MOD_LOG_CHANNEL, "101")
        message_ids = [str(123456789012345680 + offset) for offset in range(100)]
        await self.dispatch("MESSAGE_DELETE_BULK", {"ids": message_ids, "guild_id": "10", "channel_id": "100"})
        await self.flush()

        embed, = self.sends[0][1]["embeds"]
        self.assertEqual(embed["title"], "Đã xóa 100 tin nhắn")
        self.assertLessEqual(len(embed["description"]), 4096)
        self.assertTrue(all(f"`{message_id}`" in embed["description"] for message_id in message_ids))

    async def test_presence_needs_an_enabled_destination_and_an_application_grant(self):
        state = self.bot._connection
        state.application_flags = discord.ApplicationFlags()
        with patch.dict(DATABASE_EVENT_FLAGS, {"PRESENCE_UPDATE": True}):
            self.cog.configure_presence_intent()
        self.assertFalse(self.bot.intents.presences)
        state.application_flags.gateway_presence_limited = True
        with (
            patch.dict(DATABASE_EVENT_FLAGS, {"PRESENCE_UPDATE": False}),
            patch.dict(CHANNEL_EVENT_FLAGS, {"PRESENCE_UPDATE": False}),
        ):
            self.cog.configure_presence_intent()
            self.assertFalse(self.bot.intents.presences)
        with patch.dict(CHANNEL_EVENT_FLAGS, {"PRESENCE_UPDATE": True}):
            self.cog.configure_presence_intent()
            self.assertTrue(self.bot.intents.presences)
        state._intents.presences = False
        state.application_flags.gateway_presence_limited = False
        state.application_flags.gateway_presence = True
        with patch.dict(DATABASE_EVENT_FLAGS, {"PRESENCE_UPDATE": True}):
            self.cog.configure_presence_intent()
        self.assertTrue(self.bot.intents.presences)

    async def test_extra_gateway_dispatches_and_parser_restoration(self):
        extra = "VOICE_CHANNEL_STATUS_UPDATE"
        self.assertNotIn(extra, self.original_parsers)
        await self.dispatch(extra, {"guild_id": "10", "id": "100", "status": "Đang trò chuyện"})
        await self.bot.unload_extension(EXTENSION)
        self.assertEqual(self.bot._connection.parsers, self.original_parsers)
        self.assertEqual(self.rows(extra)[0]["ids"], {"channel_id": 100})
        self.assertTrue(all(worker.done() for worker in self.cog._workers))
