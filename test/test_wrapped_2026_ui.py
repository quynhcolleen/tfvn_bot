import asyncio
from collections.abc import Sequence
from datetime import date
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, call, patch

import discord

from cogs.wrapped_up._wrapped_2026_ui import PAGE_TITLES, Wrapped2026View


GUILD_ID = 100
MEMBER_ID = 200
CHANNEL_ID = 42
PARTNER_ID = 501
ANIMATED_EMOJI = "<a:wave:123456789012345678>"
STATIC_EMOJI = "<:wave_hi:123456789012345679>"
STATS = {
    "member_id": MEMBER_ID,
    "message_count": 1235,
    "active_days": 29,
    "first_active_date": "2026-01-02",
    "last_active_date": "2026-12-06",
    "longest_streak_days": 7,
    "monthly_counts": [450, 450, 50, 0, 0, 0, 0, 0, 0, 0, 0, 285],
    "weekday_counts": [250, 250, 200, 150, 150, 100, 135],
    "busiest_hour": 23,
    "peak_date": "2026-02-20",
    "peak_count": 125,
    "character_count": 124_600,
    "word_count": 21_302,
    "link_count": 83,
    "photo_count": 1406,
    "reply_count": 238,
    "top_emojis": [
        {"emoji": "❤️", "count": 42},
        {"emoji": ANIMATED_EMOJI, "count": 24},
        {"emoji": "🔥", "count": 13},
    ],
    "top_reply_partners": [{"member_id": PARTNER_ID, "count": 27}],
    "top_channels": [{"channel_id": CHANNEL_ID, "count": 900}],
    "longest_messages": [
        {
            "channel_id": CHANNEL_ID, "message_id": 300,
            "character_count": 1999, "sent_date": "2026-12-04",
        },
        {
            "channel_id": CHANNEL_ID, "message_id": 301,
            "character_count": 1550, "sent_date": "2026-12-05",
        },
        {
            "channel_id": CHANNEL_ID, "message_id": 302,
            "character_count": 1220, "sent_date": "2026-12-06",
        },
    ],
}


def make_interaction(guild: MagicMock, member: MagicMock) -> SimpleNamespace:
    defer = AsyncMock()
    return SimpleNamespace(
        guild=guild,
        guild_id=guild.id,
        user=member,
        app_permissions=discord.Permissions(attach_files=True, embed_links=True),
        response=SimpleNamespace(
            defer=defer,
            send_message=AsyncMock(),
            is_done=lambda: defer.await_count > 0,
        ),
        followup=SimpleNamespace(send=AsyncMock()),
        edit_original_response=AsyncMock(),
    )


def emoji_response(*, status: int = 200, chunks: Sequence[bytes] = ()) -> MagicMock:
    request = MagicMock()
    stream = MagicMock()
    stream.__aiter__.return_value = chunks
    request.__aenter__.return_value = SimpleNamespace(
        status=status,
        content_length=None,
        content=SimpleNamespace(iter_chunked=MagicMock(return_value=stream)),
    )
    return request


class TestWrapped2026View(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.guild = MagicMock(spec=discord.Guild, id=GUILD_ID)
        self.member = MagicMock(spec=discord.Member, id=MEMBER_ID, display_name="Thành viên")
        self.view = self.make_view()
        self.render = self.enterContext(patch(
            "cogs.wrapped_up._wrapped_2026_ui.render_wrapped_card",
            return_value=b"\x89PNG\r\n\x1a\n",
        ))

        self.emoji_session = self.enterContext(patch(
            "cogs.wrapped_up._wrapped_2026_ui.aiohttp.ClientSession",
        ))
        self.emoji_get = MagicMock(return_value=emoji_response(status=404))
        self.emoji_session.return_value.__aenter__.return_value.get = self.emoji_get

        async def call_renderer(renderer, **kwargs):
            return renderer(**kwargs)

        self.enterContext(patch(
            "cogs.wrapped_up._wrapped_2026_ui.to_thread", side_effect=call_renderer,
        ))

    def make_view(self, **overrides: object) -> Wrapped2026View:
        settings = {
            "guild_id": GUILD_ID,
            "member_id": MEMBER_ID,
            "data_through": date(2026, 12, 6),
            "is_final": False,
            "member": STATS,
        }
        view = Wrapped2026View(**(settings | overrides))
        self.addCleanup(view.stop)
        return view

    def make_context(self, *, attach_files: bool = True, embed_links: bool = True):
        return SimpleNamespace(
            guild=self.guild,
            author=self.member,
            bot_permissions=discord.Permissions(attach_files=attach_files, embed_links=embed_links),
            send=AsyncMock(),
        )

    def make_channel(
        self, *, public: bool = True, visible: bool = True, read_history: bool = True,
    ) -> MagicMock:
        channel = MagicMock(spec=discord.TextChannel, name="wrapped-channel")
        channel.id = CHANNEL_ID
        channel.guild = self.guild
        channel.name = "tro-chuyen"
        channel.type = discord.ChannelType.text
        channel.category = None
        channel.is_nsfw.return_value = False
        channel.permissions_for.side_effect = lambda subject: discord.Permissions(
            view_channel=public if subject is self.guild.default_role else visible,
            read_message_history=read_history,
        )
        channel.get_partial_message.side_effect = lambda message_id: SimpleNamespace(
            jump_url=f"https://discord.com/channels/{channel.guild.id}/{channel.id}/{message_id}"
        )
        return channel

    def assert_private_notice(self, interaction: SimpleNamespace) -> None:
        self.assertTrue(interaction.response.send_message.await_args.kwargs["ephemeral"])
        interaction.edit_original_response.assert_not_awaited()

    def make_partner(self, **overrides: object) -> MagicMock:
        settings = {
            "id": PARTNER_ID, "display_name": "Bạn An", "bot": False, "guild": self.guild,
        }
        return MagicMock(spec=discord.Member, **(settings | overrides))

    async def test_all_screens_present_the_assigned_stats(self) -> None:
        self.guild.get_channel.return_value = self.make_channel()
        self.guild.get_member.return_value = self.make_partner()
        expected_details = (
            ("**1.235** tin nhắn", "**29** ngày"),
            ("02/01/2026", "06/12/2026"),
            ("7 ngày liên tiếp",),
            ("**Tháng 01 ·", "\nTháng 02 ·", "Tháng 12 (chưa hết tháng)"),
            ("**Thứ hai ·", "\nThứ ba ·", "Chủ nhật ·"),
            ("23:00–00:00", "giờ Việt Nam"),
            ("20/02/2026", "125 tin nhắn"),
            ("#tro-chuyen", "900 tin nhắn"),
            ("1.999 ký tự", "04/12/2026", "1.550 ký tự", "1.220 ký tự"),
            ("**1.406** ảnh đã gửi",),
            ("**238** tin nhắn trả lời", "**19,3%** tổng số tin nhắn"),
            ("❤️ · **42** lần", ":wave: · **24** lần", "🔥 · **13** lần"),
            ("**Bạn An** · 27 lượt trả lời",),
            ("**124.600** ký tự", "**21.302** từ", "**83** liên kết",
             "Khoảng 62,3 trang sách", "2.000 ký tự/trang"),
        )
        for index, (title, details) in enumerate(zip(PAGE_TITLES, expected_details, strict=True)):
            embed = self.view.current_embed(self.guild, self.member)
            self.assertEqual(embed.title, title)
            self.assertIn(
                f"Bản xem trước · Đến hết 06/12/2026 · {index + 1}/{len(PAGE_TITLES)}",
                embed.footer.text,
            )
            for detail in details:
                self.assertIn(detail, embed.description)
            if index < len(PAGE_TITLES) - 1:
                await self.view.next_button.callback(make_interaction(self.guild, self.member))

    async def test_first_card_posts_directly_in_the_channel(self) -> None:
        ctx = self.make_context()
        self.assertIs(await self.view.send_current_page(ctx), ctx.send.return_value)
        ctx.send.assert_awaited_once()
        posted = ctx.send.await_args.kwargs
        self.assertNotIn("ephemeral", posted)
        self.assertIs(posted["view"], self.view)
        self.assertEqual(posted["embed"].image.url, "attachment://wrapped-2026-1.png")
        self.assertIn("1.235 tin nhắn", posted["file"].description)
        self.assertEqual(posted["allowed_mentions"].to_dict(), {"parse": []})

    async def test_public_embed_fallback_identifies_the_member(self) -> None:
        ctx = self.make_context(attach_files=False)
        await self.view.send_current_page(ctx)
        self.render.assert_not_called()
        posted = ctx.send.await_args.kwargs
        self.assertEqual(posted["embed"].author.name, self.member.display_name)
        self.assertIn("**1.235** tin nhắn", posted["embed"].description)
        self.assertIs(posted["view"], self.view)
        self.assertNotIn("file", posted)

    async def test_public_plain_text_fallback_keeps_navigation(self) -> None:
        ctx = self.make_context(embed_links=False)
        await self.view.send_current_page(ctx)
        self.render.assert_not_called()
        posted = ctx.send.await_args.kwargs
        self.assertIn("Thành viên · Tổng quan", posted["content"])
        self.assertIs(posted["view"], self.view)
        self.assertNotIn("embed", posted)
        self.assertNotIn("file", posted)

        interaction = make_interaction(self.guild, self.member)
        interaction.app_permissions = discord.Permissions.none()
        await self.view.next_button.callback(interaction)
        edited = interaction.edit_original_response.await_args.kwargs
        self.assertIn(PAGE_TITLES[1], edited["content"])
        self.assertIsNone(edited["embed"])
        self.assertEqual(edited["attachments"], [])
        self.assertIs(edited["view"], self.view)

    async def test_stopped_view_does_not_publish_a_card(self) -> None:
        def render_then_stop(*args, **kwargs):
            self.view.stop()
            return b"\x89PNG\r\n\x1a\n"

        self.render.side_effect = render_then_stop
        ctx = self.make_context()
        self.assertIsNone(await self.view.send_current_page(ctx))
        ctx.send.assert_not_awaited()

        self.render.reset_mock()
        self.assertIsNone(await self.view.send_current_page(ctx))
        self.render.assert_not_called()

    async def test_navigation_stays_in_bounds_and_edits_same_message(self) -> None:
        self.assertTrue(self.view.previous_button.disabled)
        self.assertFalse(self.view.next_button.disabled)
        self.assertEqual(self.view.timeout, 180)
        interaction = make_interaction(self.guild, self.member)
        await self.view.previous_button.callback(interaction)
        interaction.response.defer.assert_awaited_once_with()
        interaction.edit_original_response.assert_not_awaited()

        interaction = make_interaction(self.guild, self.member)
        await self.view.next_button.callback(interaction)
        interaction.response.defer.assert_awaited_once_with()
        edit = interaction.edit_original_response.await_args.kwargs
        self.assertIs(edit["view"], self.view)
        self.assertEqual(edit["embed"].image.url, "attachment://wrapped-2026-2.png")
        self.assertEqual(len(edit["attachments"]), 1)
        file = edit["attachments"][0]
        self.assertEqual(file.filename, "wrapped-2026-2.png")
        self.assertIn(PAGE_TITLES[1], file.description)
        self.assertIn("02/01/2026", file.description)
        self.assertIs(self.view.message, interaction.edit_original_response.return_value)
        self.assertEqual(self.render.call_args.kwargs["page"], 1)
        self.assertFalse(self.view.previous_button.disabled)

        last_page = len(PAGE_TITLES) - 1
        for _ in range(last_page - 1):
            await self.view.next_button.callback(make_interaction(self.guild, self.member))
        self.assertEqual(self.view.page, last_page)
        self.assertTrue(self.view.next_button.disabled)
        await self.view.next_button.callback(make_interaction(self.guild, self.member))
        self.assertEqual(self.view.page, last_page)

        await self.view.previous_button.callback(make_interaction(self.guild, self.member))
        self.assertEqual(self.view.page, last_page - 1)
        self.assertFalse(self.view.next_button.disabled)

    async def test_empty_report_has_one_page_and_no_buttons(self) -> None:
        view = self.make_view(member=None, data_through=date(2026, 12, 31), is_final=True)
        self.assertFalse(view.has_pages)
        self.assertEqual(view.children, [])
        embed = view.current_embed(self.guild, self.member)
        self.assertIn("Chưa ghi nhận tin nhắn", embed.description)
        self.assertIn("Bản tổng kết · Đến hết 31/12/2026 · 1/1", embed.footer.text)

    async def test_month_outside_cutoff_differs_from_a_zero_month(self) -> None:
        preview = self.make_view(data_through=date(2026, 11, 30))
        preview.page = 3
        chart = preview.current_embed(self.guild, self.member).description
        self.assertIn("Tháng 11 · 0", chart)
        self.assertIn("Tháng 12 · Ngoài kỳ thống kê", chart)

        final = self.make_view(data_through=date(2026, 12, 31), is_final=True)
        final.page = 3
        chart = final.current_embed(self.guild, self.member).description
        self.assertNotIn("chưa hết tháng", chart)
        self.assertNotIn("Ngoài kỳ thống kê", chart)

    async def test_guards_reject_other_members_and_guilds_privately(self) -> None:
        own_interaction = make_interaction(self.guild, self.member)
        self.assertTrue(await self.view.interaction_check(own_interaction))
        stranger = MagicMock(spec=discord.Member, id=MEMBER_ID + 1)
        other_guild = MagicMock(spec=discord.Guild, id=GUILD_ID + 1)
        for guild, member in [(self.guild, stranger), (other_guild, self.member)]:
            interaction = make_interaction(guild, member)
            self.assertFalse(await self.view.interaction_check(interaction))
            self.assert_private_notice(interaction)
        self.assertEqual(self.view.page, 0)

    async def test_render_checks_current_channel_permissions_and_nsfw(self) -> None:
        self.view.page = 7
        public = self.make_channel()
        nsfw = self.make_channel()
        nsfw.is_nsfw.return_value = True
        nsfw_category = self.make_channel()
        nsfw_category.category = SimpleNamespace(is_nsfw=lambda: True)

        self.guild.get_channel.return_value = public
        self.assertIn("#tro-chuyen", self.view.current_embed(self.guild, self.member).description)
        unavailable_channels = (
            None,
            self.make_channel(public=False),
            self.make_channel(visible=False),
            nsfw,
            nsfw_category,
        )
        for channel in unavailable_channels:
            self.guild.get_channel.return_value = channel
            self.assertIn(
                "Chưa có kênh phù hợp",
                self.view.current_embed(self.guild, self.member).description,
            )
        self.guild.get_channel.assert_called_with(CHANNEL_ID)

    async def test_longest_messages_only_link_to_readable_public_channels(self) -> None:
        self.view.page = 8
        public = self.make_channel()
        self.guild.get_channel.return_value = public
        description = self.view.current_embed(self.guild, self.member).description
        for entry in STATS["longest_messages"]:
            jump_url = f"https://discord.com/channels/{GUILD_ID}/{CHANNEL_ID}/{entry['message_id']}"
            self.assertIn(f"[Mở tin nhắn]({jump_url})", description)

        nsfw = self.make_channel()
        nsfw.is_nsfw.return_value = True
        other_guild = self.make_channel()
        other_guild.guild = SimpleNamespace(id=GUILD_ID + 1)
        for channel in (
            None, self.make_channel(public=False), self.make_channel(visible=False),
            self.make_channel(read_history=False), nsfw, other_guild,
        ):
            self.guild.get_channel.return_value = channel
            description = self.view.current_embed(self.guild, self.member).description
            self.assertIn("1.999 ký tự", description)
            self.assertIn("04/12/2026", description)
            self.assertNotIn("https://discord.com/channels/", description)

    async def test_longest_messages_without_recorded_lengths_show_empty_state(self) -> None:
        previous_stats = {key: value for key, value in STATS.items() if key != "longest_messages"}
        for stats in (previous_stats, STATS | {"longest_messages": []}):
            view = self.make_view(member=stats)
            view.page = 8
            embed = view.current_embed(self.guild, self.member)
            self.assertIn("Chưa có dữ liệu độ dài tin nhắn", embed.description)

    async def test_image_only_links_to_readable_messages_and_passes_safe_channel_names(self) -> None:
        self.view.page = 7
        self.guild.get_channel.return_value = self.make_channel()
        await self.view.edit_current_page(make_interaction(self.guild, self.member))
        self.assertEqual(self.render.call_args.kwargs["channels"], [("tro-chuyen", 900)])

        self.guild.get_channel.return_value = self.make_channel(public=False)
        await self.view.edit_current_page(make_interaction(self.guild, self.member))
        self.assertEqual(self.render.call_args.kwargs["channels"], [])

        self.view.page = 8
        self.guild.get_channel.return_value = self.make_channel()
        interaction = make_interaction(self.guild, self.member)
        await self.view.edit_current_page(interaction)
        edit = interaction.edit_original_response.await_args.kwargs
        self.assertIn("[Mở tin nhắn 1](https://discord.com/channels/100/42/300)", edit["embed"].description)
        self.assertNotIn("ký tự", edit["embed"].description)
        self.assertIn("1.999 ký tự", edit["attachments"][0].description)
        self.assertNotIn("https://discord.com/channels/", edit["attachments"][0].description)

        self.guild.get_channel.return_value = self.make_channel(read_history=False)
        interaction = make_interaction(self.guild, self.member)
        await self.view.edit_current_page(interaction)
        self.assertIsNone(interaction.edit_original_response.await_args.kwargs["embed"].description)

    async def test_photo_page_shows_count_and_has_no_message_links(self) -> None:
        self.view.page = 9
        self.guild.get_channel.return_value = self.make_channel()
        interaction = make_interaction(self.guild, self.member)
        await self.view.edit_current_page(interaction)
        edit = interaction.edit_original_response.await_args.kwargs
        self.assertIsNone(edit["embed"].description)
        photo_card = edit["attachments"][0]
        self.assertEqual(photo_card.filename, "wrapped-2026-10.png")
        self.assertIn("1.406 ảnh đã gửi", photo_card.description)
        self.assertEqual(self.render.call_args.kwargs["stats"]["photo_count"], 1406)

    async def test_photo_page_distinguishes_zero_from_missing_data(self) -> None:
        legacy_stats = {key: value for key, value in STATS.items() if key != "photo_count"}
        for stats, expected in (
            (STATS | {"photo_count": 0}, "**0** ảnh đã gửi"),
            (legacy_stats, "Chưa có dữ liệu ảnh đã gửi trong kỳ thống kê."),
        ):
            with self.subTest(expected=expected):
                view = self.make_view(member=stats)
                view.page = 9
                embed = view.current_embed(self.guild, self.member)
                self.assertEqual(embed.title, "Ảnh đã gửi")
                self.assertEqual(embed.description, expected)

    async def test_writing_page_only_compares_known_character_totals(self) -> None:
        legacy = {
            key: value for key, value in STATS.items()
            if key not in ("character_count", "word_count", "link_count")
        }
        view = self.make_view(member=legacy)
        view.page = 13
        self.assertIn("Chưa có dữ liệu", view.current_embed(self.guild, self.member).description)

        view = self.make_view(member=legacy | {"word_count": 120, "link_count": 0})
        view.page = 13
        self.assertEqual(
            view.current_embed(self.guild, self.member).description,
            "**120** từ\n**0** liên kết",
        )
        for count, expected in (
            (0, "0 trang sách"),
            (1_999, "Chưa đầy 1 trang sách"),
            (2_000, "Khoảng 1 trang sách"),
            (2_500, "Khoảng 1,3 trang sách"),
            (2_001_000, "Khoảng 1.000,5 trang sách"),
        ):
            with self.subTest(characters=count):
                view = self.make_view(member=legacy | {"character_count": count})
                view.page = 13
                description = view.current_embed(self.guild, self.member).description
                self.assertIn(f"**{expected}** (2.000 ký tự/trang)", description)

    async def test_writing_card_alt_text_includes_totals_and_page_estimate(self) -> None:
        self.view.page = 13
        interaction = make_interaction(self.guild, self.member)
        await self.view.edit_current_page(interaction)
        attachment = interaction.edit_original_response.await_args.kwargs["attachments"][0]
        self.assertIn("124.600 ký tự", attachment.description)
        self.assertIn("21.302 từ", attachment.description)
        self.assertIn("83 liên kết", attachment.description)
        self.assertIn("Khoảng 62,3 trang sách (2.000 ký tự/trang)", attachment.description)

    async def test_conversation_pages_distinguish_empty_data_from_missing_fields(self) -> None:
        for page, field, empty, expected, unavailable in (
            (10, "reply_count", 0, "**0** tin nhắn trả lời · **0%**", "dữ liệu tin nhắn trả lời"),
            (11, "top_emojis", [], "Bạn chưa gửi emoji nào", "dữ liệu emoji"),
            (12, "top_reply_partners", [], "Chưa có lượt trả lời", "dữ liệu thành viên"),
        ):
            with self.subTest(field=field):
                view = self.make_view(member=STATS | {field: empty})
                view.page = page
                self.assertIn(expected, view.current_embed(self.guild, self.member).description)
                legacy_stats = {key: value for key, value in STATS.items() if key != field}
                view = self.make_view(member=legacy_stats)
                view.page = page
                self.assertIn(unavailable, view.current_embed(self.guild, self.member).description)

    async def test_emoji_page_passes_custom_cdn_images_to_renderer(self) -> None:
        stats = STATS | {"top_emojis": [
            {"emoji": ANIMATED_EMOJI, "count": 24},
            {"emoji": STATIC_EMOJI, "count": 20},
            {"emoji": "🔥", "count": 13},
        ]}
        view = self.make_view(member=stats)
        view.page = 10
        self.emoji_get.side_effect = [
            emoji_response(chunks=(b"still ", b"frame")),
            emoji_response(chunks=(b"static image",)),
        ]

        interaction = make_interaction(self.guild, self.member)
        await view.next_button.callback(interaction)

        self.assertEqual(self.emoji_get.call_args_list, [
            call(
                "https://cdn.discordapp.com/emojis/123456789012345678.webp?size=128",
                allow_redirects=False,
            ),
            call(
                "https://cdn.discordapp.com/emojis/123456789012345679.webp?size=128",
                allow_redirects=False,
            ),
        ])
        self.assertEqual(self.render.call_args.kwargs["emoji_images"], {
            ANIMATED_EMOJI: b"still frame",
            STATIC_EMOJI: b"static image",
        })
        image = interaction.edit_original_response.await_args.kwargs["attachments"][0]
        self.assertIn(":wave: · 24 lần", image.description)

    async def test_unavailable_emoji_keeps_other_images_and_the_card(self) -> None:
        stats = STATS | {"top_emojis": [
            {"emoji": ANIMATED_EMOJI, "count": 24},
            {"emoji": STATIC_EMOJI, "count": 20},
        ]}
        view = self.make_view(member=stats)
        view.page = 11
        timeout = emoji_response()
        timeout.__aenter__.side_effect = TimeoutError
        with patch("cogs.wrapped_up._wrapped_2026_ui._MAX_EMOJI_IMAGE_BYTES", 8):
            for failed in (
                emoji_response(status=404),
                timeout,
                emoji_response(chunks=(b"12345", b"67890")),
            ):
                self.emoji_get.side_effect = [failed, emoji_response(chunks=(b"image",))]
                interaction = make_interaction(self.guild, self.member)
                await view.edit_current_page(interaction)
                self.assertEqual(self.render.call_args.kwargs["emoji_images"], {
                    STATIC_EMOJI: b"image",
                })
                image = interaction.edit_original_response.await_args.kwargs["attachments"][0]
                self.assertIn(":wave: · 24 lần", image.description)

    async def test_emoji_page_skips_downloads_without_image_permissions(self) -> None:
        self.view.page = 11
        for permissions in (
            discord.Permissions(embed_links=True), discord.Permissions(attach_files=True),
        ):
            interaction = make_interaction(self.guild, self.member)
            interaction.app_permissions = permissions
            await self.view.edit_current_page(interaction)
            self.assertEqual(interaction.edit_original_response.await_args.kwargs["attachments"], [])
        self.emoji_session.assert_not_called()
        self.render.assert_not_called()

    async def test_partner_card_shows_current_non_bot_members_and_escapes_names(self) -> None:
        self.view.page = 12
        name = "Bạn *An* @everyone"
        self.guild.get_member.return_value = self.make_partner(display_name=name)
        partner_text = self.view.current_embed(self.guild, self.member).description
        self.assertIn(r"Bạn \*An\*", partner_text)
        self.assertIn("@\u200beveryone", partner_text)
        interaction = make_interaction(self.guild, self.member)
        await self.view.edit_current_page(interaction)
        self.assertEqual(self.render.call_args.kwargs["partners"], [(name, 27)])
        edit = interaction.edit_original_response.await_args.kwargs
        self.assertIn("27 lượt trả lời", edit["attachments"][0].description)
        self.assertEqual(edit["allowed_mentions"].to_dict(), {"parse": []})

        other_guild = SimpleNamespace(id=GUILD_ID + 1)
        for partner in (None, self.make_partner(bot=True), self.make_partner(guild=other_guild)):
            with self.subTest(partner=partner):
                self.guild.get_member.return_value = partner
                await self.view.edit_current_page(make_interaction(self.guild, self.member))
                self.assertEqual(self.render.call_args.kwargs["partners"], [])
                self.assertIn(
                    "Chưa có lượt trả lời",
                    self.view.current_embed(self.guild, self.member).description,
                )

        self_only = STATS | {"top_reply_partners": [{"member_id": MEMBER_ID, "count": 8}]}
        view = self.make_view(member=self_only)
        view.page = 12
        self.guild.get_member.reset_mock()
        self.assertIn("Chưa có lượt trả lời", view.current_embed(self.guild, self.member).description)
        self.guild.get_member.assert_not_called()

    async def test_text_fallback_clears_previous_attachment(self) -> None:
        interaction = make_interaction(self.guild, self.member)
        interaction.app_permissions = discord.Permissions(embed_links=True)
        await self.view.next_button.callback(interaction)
        self.render.assert_not_called()
        edit = interaction.edit_original_response.await_args.kwargs
        self.assertEqual(edit["attachments"], [])
        self.assertEqual(edit["embed"].title, PAGE_TITLES[1])

        interaction = make_interaction(self.guild, self.member)
        interaction.edit_original_response.side_effect = [
            discord.Forbidden(SimpleNamespace(status=403, reason="test"), "test"),
            object(),
        ]
        await self.view.next_button.callback(interaction)
        failed, fallback = interaction.edit_original_response.await_args_list
        self.assertEqual(len(failed.kwargs["attachments"]), 1)
        self.assertEqual(fallback.kwargs["attachments"], [])
        self.assertEqual(fallback.kwargs["embed"].title, PAGE_TITLES[2])

        self.render.side_effect = OSError("font unavailable")
        interaction = make_interaction(self.guild, self.member)
        with self.assertLogs("cogs.wrapped_up._wrapped_2026_ui", level="WARNING"):
            await self.view.next_button.callback(interaction)
        edit = interaction.edit_original_response.await_args.kwargs
        self.assertEqual(edit["attachments"], [])
        self.assertEqual(edit["embed"].title, PAGE_TITLES[3])

    async def test_overlapping_click_does_not_skip_a_page(self) -> None:
        edit_started = asyncio.Event()
        edit_complete = asyncio.Event()

        async def slow_edit(**kwargs: object) -> None:
            edit_started.set()
            await edit_complete.wait()

        first = make_interaction(self.guild, self.member)
        first.edit_original_response.side_effect = slow_edit
        pending = asyncio.create_task(self.view.next_button.callback(first))
        await edit_started.wait()
        concurrent = make_interaction(self.guild, self.member)
        try:
            await self.view.next_button.callback(concurrent)
            self.assert_private_notice(concurrent)
            self.assertEqual(self.view.page, 1)
        finally:
            edit_complete.set()
            await pending

    async def test_failed_edit_restores_page_and_explains_privately(self) -> None:
        interaction = make_interaction(self.guild, self.member)
        interaction.edit_original_response.side_effect = discord.HTTPException(
            SimpleNamespace(status=500, reason="test"), "test"
        )
        await self.view.next_button.callback(interaction)
        self.assertTrue(interaction.followup.send.await_args.kwargs["ephemeral"])
        self.assertEqual(self.view.page, 0)
        self.assertTrue(self.view.previous_button.disabled)

    async def test_timeout_disables_buttons_and_blocks_further_edits(self) -> None:
        self.view.message = SimpleNamespace(edit=AsyncMock())
        await self.view.on_timeout()

        self.assertTrue(self.view.is_finished())
        self.assertTrue(all(button.disabled for button in self.view.children))
        self.view.message.edit.assert_awaited_once_with(view=self.view)
        interaction = make_interaction(self.guild, self.member)
        await self.view.next_button.callback(interaction)
        self.assert_private_notice(interaction)
