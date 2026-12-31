import asyncio
from asyncio import to_thread
from calendar import monthrange
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import date
from io import BytesIO
import logging
from typing import Any

import aiohttp
import discord
from discord.ext import commands

from cogs.wrapped_up._wrapped_2026_card import render_wrapped_card
from cogs.wrapped_up._wrapped_2026_data import (
    BOOK_PAGE_BASIS,
    CUSTOM_EMOJI_PATTERN,
    NO_CONTENT_TOTALS,
    content_totals,
    emoji_display_label,
    format_book_pages,
    format_message_share,
)


logger = logging.getLogger(__name__)

VIEW_TIMEOUT_SECONDS = 180
NO_MENTIONS = discord.AllowedMentions.none()
PAGE_TITLES = (
    "Tổng quan",
    "Những ngày đầu và cuối",
    "Chuỗi hoạt động",
    "Một năm qua từng tháng",
    "Nhịp chat trong tuần",
    "Giờ vàng",
    "Ngày sôi nổi nhất",
    "Kênh quen thuộc",
    "Tin nhắn dài nhất",
    "Ảnh đã gửi",
    "Bạn hay trả lời",
    "Emoji dùng nhiều nhất",
    "Bạn hay trò chuyện với ai",
    "Bạn đã viết bao nhiêu?",
)
PAGE_COLORS = (
    0xDD4462, 0xC44F80, 0xAA58A1, 0x8158BB,
    0x5D65C2, 0x3376A8, 0x008483, 0x288758, 0xA56C1A, 0x4769B3,
    0xB85574, 0x4D89A1, 0xB8694E, 0x6954AF,
)
REPLY_PARTNERS_PAGE = 12
_EMOJI_PAGE = 11
_EMOJI_DOWNLOAD_TIMEOUT = 3
_MAX_EMOJI_IMAGE_BYTES = 1024 * 1024
WEEKDAY_LABELS = (
    "Thứ hai", "Thứ ba", "Thứ tư", "Thứ năm", "Thứ sáu", "Thứ bảy", "Chủ nhật",
)


def _number(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def _display_date(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def _chart(labels: Sequence[str], counts: Sequence[int | None]) -> str:
    recorded = [count for count in counts if count is not None]
    largest = max(recorded)
    busiest = counts.index(largest)
    lines = []
    for index, (label, count) in enumerate(zip(labels, counts, strict=True)):
        if count is None:
            lines.append(f"{label} · Ngoài kỳ thống kê")
            continue
        bar_length = (count * 8 + largest - 1) // largest if count else 0
        bar = f"{'▰' * bar_length} " if bar_length else ""
        line = f"{label} · {bar}{_number(count)}"
        lines.append(f"**{line}**" if index == busiest else line)
    return "\n".join(lines)


def _public_text_channel(
    channel_id: int,
    guild: discord.Guild | None,
    member: discord.Member | discord.User,
    *,
    read_history: bool = False,
) -> discord.TextChannel | None:
    if guild is None or not isinstance(member, discord.Member):
        return None
    channel = guild.get_channel(channel_id)
    if (
        not isinstance(channel, discord.TextChannel)
        or channel.guild.id != guild.id
        or channel.type != discord.ChannelType.text
        or channel.is_nsfw()
        or (channel.category is not None and channel.category.is_nsfw())
        or not channel.permissions_for(guild.default_role).view_channel
    ):
        return None
    permissions = channel.permissions_for(member)
    if not permissions.view_channel or (read_history and not permissions.read_message_history):
        return None
    return channel


def _visible_channels(
    rows: Sequence[Mapping[str, int]],
    guild: discord.Guild | None,
    member: discord.Member | discord.User,
) -> list[tuple[str, int]]:
    channels = []
    for entry in rows:
        channel = _public_text_channel(entry["channel_id"], guild, member)
        if channel is not None:
            channels.append((channel.name, entry["count"]))
    return channels


def _channels(channels: Sequence[tuple[str, int]]) -> str:
    lines = []
    for name, count in channels:
        safe_name = discord.utils.escape_mentions(discord.utils.escape_markdown(name))
        lines.append(f"**#{safe_name}** · {_number(count)} tin nhắn")
    return "\n".join(lines) or "Chưa có kênh phù hợp để hiển thị."


def _jump_url(
    entry: Mapping[str, Any],
    guild: discord.Guild | None,
    member: discord.Member | discord.User,
) -> str | None:
    channel = _public_text_channel(entry["channel_id"], guild, member, read_history=True)
    if channel is not None:
        return channel.get_partial_message(entry["message_id"]).jump_url
    return None


def _longest_messages(
    rows: Sequence[Mapping[str, Any]],
    guild: discord.Guild | None,
    member: discord.Member | discord.User,
) -> str:
    lines = []
    for entry in rows:
        count = _number(entry["character_count"])
        sent_date = _display_date(date.fromisoformat(entry["sent_date"]))
        line = f"**{count} ký tự** · {sent_date}"
        url = _jump_url(entry, guild, member)
        if url:
            line += f" · [Mở tin nhắn]({url})"
        lines.append(line)
    return "\n".join(lines) or "Chưa có dữ liệu độ dài tin nhắn trong kỳ thống kê."


def _emoji_ranking(rows: Sequence[Mapping[str, Any]] | None) -> str:
    if rows is None:
        return "Chưa có dữ liệu emoji trong kỳ thống kê."
    if not rows:
        return "Bạn chưa gửi emoji nào trong kỳ thống kê."
    return "\n".join(
        f"{emoji_display_label(entry['emoji'])} · **{_number(entry['count'])}** lần"
        for entry in rows
    )


async def _download_emoji_image(session: aiohttp.ClientSession, url: str) -> bytes | None:
    try:
        async with session.get(url, allow_redirects=False) as response:
            if response.status != 200:
                return None
            if (
                response.content_length is not None
                and response.content_length > _MAX_EMOJI_IMAGE_BYTES
            ):
                return None
            image = bytearray()
            async for chunk in response.content.iter_chunked(16 * 1024):
                if len(image) + len(chunk) > _MAX_EMOJI_IMAGE_BYTES:
                    return None
                image.extend(chunk)
            return bytes(image) or None
    except (aiohttp.ClientError, TimeoutError, OSError):
        logger.debug("Could not download a Wrapped custom emoji", exc_info=True)
        return None


async def _load_emoji_images(rows: Sequence[Mapping[str, Any]]) -> dict[str, bytes]:
    urls = {}
    for entry in rows:
        token = entry["emoji"]
        match = CUSTOM_EMOJI_PATTERN.fullmatch(token)
        if match:
            # Request a still WebP so all uploaded emoji formats can appear in the PNG.
            urls[token] = f"https://cdn.discordapp.com/emojis/{match['id']}.webp?size=128"
    if not urls:
        return {}
    timeout = aiohttp.ClientTimeout(total=_EMOJI_DOWNLOAD_TIMEOUT)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        images = await asyncio.gather(*(_download_emoji_image(session, url) for url in urls.values()))
    return {token: image for token, image in zip(urls, images, strict=True) if image}


def _visible_reply_partners(
    rows: Sequence[Mapping[str, int]],
    guild: discord.Guild | None,
    member_id: int,
) -> list[tuple[str, int]]:
    if guild is None:
        return []
    partners = []
    for entry in rows:
        if entry["member_id"] == member_id:
            continue
        partner = guild.get_member(entry["member_id"])
        if partner is not None and not partner.bot and partner.guild.id == guild.id:
            partners.append((partner.display_name, entry["count"]))
    return partners


class Wrapped2026View(discord.ui.View):
    """Page through one member's recap on a shared channel message."""

    def __init__(
        self,
        *,
        guild_id: int,
        member_id: int,
        data_through: date,
        is_final: bool,
        member: Mapping[str, Any] | None,
    ) -> None:
        super().__init__(timeout=VIEW_TIMEOUT_SECONDS)
        self.guild_id = guild_id
        self.member_id = member_id
        self.data_through = data_through
        self.is_final = is_final
        self.stats = member
        self.page = 0
        self.message: discord.Message | None = None
        self._edit_lock = asyncio.Lock()
        if self.has_pages:
            self._set_buttons()
        else:
            self.clear_items()

    @property
    def has_pages(self) -> bool:
        return self.stats is not None

    def _set_buttons(self) -> None:
        self.previous_button.disabled = self.page == 0
        self.next_button.disabled = self.page == len(PAGE_TITLES) - 1

    def current_embed(
        self, guild: discord.Guild | None, member: discord.Member | discord.User
    ) -> discord.Embed:
        description = self._page_description(guild, member)
        embed = discord.Embed(
            title=PAGE_TITLES[self.page],
            description=description,
            color=PAGE_COLORS[self.page],
        )
        embed.set_author(name=member.display_name)
        status = "Bản tổng kết" if self.is_final else "Bản xem trước"
        page_count = len(PAGE_TITLES) if self.has_pages else 1
        cutoff = _display_date(self.data_through)
        embed.set_footer(
            text=f"Wrapped 2026 · {status} · Đến hết {cutoff} · {self.page + 1}/{page_count}"
        )
        return embed

    async def send_current_page(self, ctx: commands.Context) -> discord.Message | None:
        """Post the first recap page in the invoking channel."""
        return await self._deliver_page(ctx.guild, ctx.author, ctx.bot_permissions, ctx.send)

    async def edit_current_page(self, interaction: discord.Interaction) -> discord.Message | None:
        """Update the existing channel message with the selected recap page."""
        async def edit(*, content=None, embed=None, file=None, **kwargs) -> discord.Message:
            return await interaction.edit_original_response(
                content=content, embed=embed, attachments=[file] if file is not None else [],
                **kwargs,
            )

        return await self._deliver_page(
            interaction.guild, interaction.user, interaction.app_permissions, edit,
        )

    async def _deliver_page(
        self,
        guild: discord.Guild | None,
        member: discord.Member | discord.User,
        permissions: discord.Permissions,
        deliver: Callable[..., Awaitable[discord.Message]],
    ) -> discord.Message | None:
        if self.is_finished():
            return None
        embed = self.current_embed(guild, member)
        view = self if self.has_pages else None
        if not permissions.embed_links:
            name = discord.utils.escape_mentions(discord.utils.escape_markdown(member.display_name))
            content = f"**{name} · {embed.title}**\n{embed.description}\n{embed.footer.text}"
            return await deliver(content=content, view=view, allowed_mentions=NO_MENTIONS)

        png = None
        if permissions.attach_files:
            channels = (
                _visible_channels(self.stats["top_channels"], guild, member)
                if self.page == 7 and self.stats is not None else []
            )
            partners = (
                _visible_reply_partners(self.stats.get("top_reply_partners", ()), guild, self.member_id)
                if self.page == REPLY_PARTNERS_PAGE and self.stats is not None else []
            )
            try:
                emoji_images = (
                    await _load_emoji_images(self.stats.get("top_emojis", ()))
                    if self.page == _EMOJI_PAGE and self.stats is not None else {}
                )
                if self.is_finished():
                    return None
                png = await to_thread(
                    render_wrapped_card,
                    page=self.page,
                    title=PAGE_TITLES[self.page],
                    stats=self.stats,
                    data_through=self.data_through,
                    is_final=self.is_final,
                    display_name=member.display_name,
                    channels=channels,
                    partners=partners,
                    emoji_images=emoji_images,
                )
            except Exception:
                logger.exception("Could not render Wrapped page %s", self.page + 1)

        if self.is_finished():
            return None
        if png:
            filename = f"wrapped-2026-{self.page + 1}.png"
            description = self._card_links(guild, member)
            card = discord.Embed(description=description, color=embed.color)
            card.set_image(url=f"attachment://{filename}")
            alt = discord.utils.remove_markdown(embed.description or "", ignore_links=False)
            alt = "\n".join(line.rstrip(" ·") for line in alt.splitlines())
            alt = f"{member.display_name} · {embed.title}\n{alt}\n{embed.footer.text}"[:1024]
            with BytesIO(png) as image:
                file = discord.File(image, filename=filename, description=alt)
                try:
                    return await deliver(
                        embed=card, file=file, view=view, allowed_mentions=NO_MENTIONS,
                    )
                except discord.Forbidden:
                    logger.debug("Could not attach Wrapped page %s; using text", self.page + 1)
                finally:
                    file.close()

        return await deliver(embed=embed, view=view, allowed_mentions=NO_MENTIONS)

    def _card_links(
        self, guild: discord.Guild | None, member: discord.Member | discord.User,
    ) -> str | None:
        if self.page != 8 or self.stats is None:
            return None
        links = []
        for rank, entry in enumerate(self.stats.get("longest_messages", ()), start=1):
            url = _jump_url(entry, guild, member)
            if url:
                links.append(f"[Mở tin nhắn {rank}]({url})")
        return " · ".join(links) or None

    def _page_description(
        self, guild: discord.Guild | None, member: discord.Member | discord.User
    ) -> str:
        stats = self.stats
        if stats is None:
            return "Chưa ghi nhận tin nhắn nào của bạn trong kỳ thống kê."
        match self.page:
            case 0:
                messages = _number(stats["message_count"])
                active_days = _number(stats["active_days"])
                return f"**{messages}** tin nhắn đã gửi\n**{active_days}** ngày hoạt động"
            case 1:
                first = _display_date(date.fromisoformat(stats["first_active_date"]))
                last = _display_date(date.fromisoformat(stats["last_active_date"]))
                return f"Ngày hoạt động đầu tiên · **{first}**\nGần nhất · **{last}**"
            case 2:
                streak = _number(stats["longest_streak_days"])
                return f"Bạn đã gửi tin nhắn trong **{streak} ngày liên tiếp**."
            case 3:
                return self._monthly_chart(stats["monthly_counts"])
            case 4:
                return _chart(WEEKDAY_LABELS, stats["weekday_counts"])
            case 5:
                start = stats["busiest_hour"]
                end = (start + 1) % 24
                return f"Bạn chat nhiều nhất lúc **{start:02d}:00–{end:02d}:00** (giờ Việt Nam)."
            case 6:
                peak_date = _display_date(date.fromisoformat(stats["peak_date"]))
                count = _number(stats["peak_count"])
                return f"Ngày **{peak_date}**, bạn đã gửi **{count} tin nhắn**."
            case 7:
                return _channels(_visible_channels(stats["top_channels"], guild, member))
            case 8:
                return _longest_messages(stats.get("longest_messages", ()), guild, member)
            case 9:
                photos = stats.get("photo_count")
                if photos is None:
                    return "Chưa có dữ liệu ảnh đã gửi trong kỳ thống kê."
                return f"**{_number(photos)}** ảnh đã gửi"
            case 10:
                replies = stats.get("reply_count")
                if replies is None:
                    return "Chưa có dữ liệu tin nhắn trả lời trong kỳ thống kê."
                share = format_message_share(replies, stats["message_count"])
                return f"**{_number(replies)}** tin nhắn trả lời · **{share}** tổng số tin nhắn"
            case 11:
                return _emoji_ranking(stats.get("top_emojis"))
            case 12:
                rows = stats.get("top_reply_partners")
                if rows is None:
                    return "Chưa có dữ liệu thành viên được trả lời trong kỳ thống kê."
                partners = _visible_reply_partners(rows, guild, self.member_id)
                if not partners:
                    return "Chưa có lượt trả lời thành viên phù hợp trong kỳ thống kê."
                return "\n".join(
                    f"**{discord.utils.escape_mentions(discord.utils.escape_markdown(name))}**"
                    f" · {_number(count)} lượt trả lời"
                    for name, count in partners
                )
            case 13:
                lines = [
                    f"**{_number(count)}** {label.lower()}"
                    for label, count in content_totals(stats)
                ]
                if "character_count" in stats:
                    pages = format_book_pages(stats["character_count"])
                    lines.append(f"\n**{pages}** ({BOOK_PAGE_BASIS})")
                return "\n".join(lines) or NO_CONTENT_TOTALS

    def _monthly_chart(self, counts: Sequence[int]) -> str:
        cut_month = self.data_through.month
        labels = [f"Tháng {month:02d}" for month in range(1, 13)]
        if self.data_through.day < monthrange(self.data_through.year, cut_month)[1]:
            labels[cut_month - 1] += " (chưa hết tháng)"
        included_counts = [
            count if index < cut_month else None for index, count in enumerate(counts)
        ]
        return _chart(labels, included_counts)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.guild_id == self.guild_id and interaction.user.id == self.member_id:
            return True
        await self._notice(interaction, "Chỉ người mở Wrapped mới có thể chuyển trang.")
        return False

    @staticmethod
    async def _notice(interaction: discord.Interaction, text: str) -> None:
        try:
            send = (
                interaction.followup.send
                if interaction.response.is_done()
                else interaction.response.send_message
            )
            await send(text, ephemeral=True, allowed_mentions=NO_MENTIONS)
        except discord.HTTPException:
            logger.debug("Could not send Wrapped interaction notice", exc_info=True)

    @discord.ui.button(label="Trước", emoji="⬅️", style=discord.ButtonStyle.secondary)
    async def previous_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._move(interaction, -1)

    @discord.ui.button(label="Sau", emoji="➡️", style=discord.ButtonStyle.secondary)
    async def next_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._move(interaction, 1)

    async def _move(self, interaction: discord.Interaction, step: int) -> None:
        if self._edit_lock.locked():
            await self._notice(interaction, "Đang chuyển trang. Hãy thử lại sau giây lát.")
            return
        async with self._edit_lock:
            if self.is_finished():
                await self._notice(interaction, "Wrapped đã hết hạn. Hãy mở lại bằng lệnh.")
                return
            previous = self.page
            next_page = max(0, min(previous + step, len(PAGE_TITLES) - 1))
            if next_page == previous:
                await interaction.response.defer()
                return
            try:
                await interaction.response.defer()
                self.page = next_page
                self._set_buttons()
                message = await self.edit_current_page(interaction)
                if message is not None:
                    self.message = message
                else:
                    self.page = previous
                    self._set_buttons()
            except discord.HTTPException:
                self.page = previous
                self._set_buttons()
                logger.debug("Could not edit Wrapped recap page", exc_info=True)
                await self._notice(interaction, "Chưa thể chuyển trang. Hãy thử lại.")

    async def on_timeout(self) -> None:
        self.stop()
        async with self._edit_lock:
            for child in self.children:
                child.disabled = True
            if self.message is not None:
                try:
                    await self.message.edit(view=self)
                except discord.HTTPException:
                    logger.debug("Could not disable Wrapped recap buttons", exc_info=True)
