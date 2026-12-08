"""Publish the invoking member's 2026 recap in the command channel."""

import asyncio
from dataclasses import dataclass
from datetime import date
import logging
from typing import Any
from weakref import WeakSet

import discord
from discord.ext import commands
from pymongo import timeout
from pymongo.database import Database
from pymongo.errors import PyMongoError

from cogs.wrapped_up._wrapped_2026_data import (
    FIRST_DAY,
    LAST_DAY,
    LEGACY_PUBLICATION_COLLECTION,
    MEMBER_COLLECTION,
    MEMBER_FIELDS,
    OPTIONAL_MEMBER_FIELDS,
    parse_date,
    validate_member,
)
from cogs.wrapped_up._wrapped_2026_ui import Wrapped2026View


logger = logging.getLogger(__name__)
NO_MENTIONS = discord.AllowedMentions.none()
UNAVAILABLE = "Chưa thể mở Wrapped 2026. Bạn thử lại sau nhé."
READ_TIMEOUT = 5


@dataclass(frozen=True)
class Recap:
    data_through: date
    is_final: bool
    member: dict[str, Any] | None


def read_recap(db: Database, guild_id: int, member_id: int) -> Recap | None:
    """Read one immutable generation using the pointer as the publication boundary."""
    with timeout(READ_TIMEOUT):
        members = db[MEMBER_COLLECTION]
        guild_filter = {"_id": guild_id}
        publication_fields = {"run_id": 1, "data_through": 1, "is_final": 1, "_id": 0}
        publication = members.find_one(guild_filter, publication_fields)
        if publication is None:
            publication = db[LEGACY_PUBLICATION_COLLECTION].find_one(
                guild_filter, publication_fields,
            )

        member_filter = {"guild_id": guild_id, "member_id": member_id}
        projection = dict.fromkeys(MEMBER_FIELDS | OPTIONAL_MEMBER_FIELDS, 1)
        projection["_id"] = 0
        if publication is None:
            # A standalone test row carries its cutoff and has no generation.
            member = members.find_one(
                {**member_filter, "run_id": {"$exists": False}, "data_through": {"$exists": True}},
                {**projection, "data_through": 1},
            )
            if member is None:
                return None
            data_through = parse_date(member["data_through"])
            validate_member(member, data_through)
            return Recap(data_through, data_through == LAST_DAY, member)

        run_id = publication.get("run_id")
        data_through = parse_date(publication.get("data_through"))
        is_final = publication.get("is_final")
        if (
            not isinstance(run_id, str)
            or not run_id
            or not FIRST_DAY <= data_through <= LAST_DAY
            or is_final is not (data_through == LAST_DAY)
        ):
            raise ValueError("Invalid Wrapped publication")

        member = members.find_one({**member_filter, "run_id": run_id}, projection)
        if member is not None:
            validate_member(member, data_through)
        return Recap(data_through, is_final, member)


class Wrapped2026(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._views: WeakSet[Wrapped2026View] = WeakSet()
        self._unloading = False

    def cog_unload(self) -> None:
        self._unloading = True
        for view in list(self._views):
            view.stop()
        self._views.clear()

    async def get_recap(self, guild_id: int, member_id: int) -> Recap | None:
        try:
            return await asyncio.to_thread(read_recap, self.bot.db, guild_id, member_id)
        except (PyMongoError, ValueError) as error:
            logger.warning(
                "Could not read 2026 Wrapped for guild %s (%s)",
                guild_id, type(error).__name__,
            )
            return None

    @commands.command(
        name="wrapped_2026", help="Chia sẻ bản tổng kết chat 2026 của bạn trong kênh này.",
        ignore_extra=False,
    )
    @commands.guild_only()
    @commands.cooldown(1, 10, commands.BucketType.member)
    async def wrapped_2026(self, ctx: commands.Context) -> None:
        recap = await self.get_recap(ctx.guild.id, ctx.author.id)
        if recap is None or self._unloading:
            await ctx.send(UNAVAILABLE, allowed_mentions=NO_MENTIONS)
            return

        view = Wrapped2026View(
            guild_id=ctx.guild.id,
            member_id=ctx.author.id,
            data_through=recap.data_through,
            is_final=recap.is_final,
            member=recap.member,
        )
        self._views.add(view)
        view.message = await view.send_current_page(ctx)
        if view.message is None:
            await ctx.send(UNAVAILABLE, allowed_mentions=NO_MENTIONS)

    @wrapped_2026.error
    async def wrapped_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        if isinstance(error, commands.NoPrivateMessage):
            message = "Hãy dùng lệnh Wrapped 2026 trong máy chủ bạn muốn xem."
        elif isinstance(error, commands.CommandOnCooldown):
            message = "Bạn vừa mở Wrapped. Hãy thử lại sau vài giây."
        elif isinstance(error, commands.TooManyArguments):
            message = f"Dùng `{ctx.clean_prefix}wrapped_2026` để xem bản tổng kết của bạn."
        else:
            return  # Discord.py passes unexpected errors to the global handler.
        await ctx.send(message, allowed_mentions=NO_MENTIONS)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Wrapped2026(bot))
