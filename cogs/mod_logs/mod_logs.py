"""Capture guild activity and deliver moderation logs to MongoDB and Discord."""

import asyncio
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
import logging
import traceback
from typing import Any

import aiohttp
import discord
from discord.ext import commands
from pymongo import ASCENDING, DESCENDING, UpdateOne, timeout
from pymongo.errors import BulkWriteError, PyMongoError

from cogs.mod_logs._audit import AuditEntries
from cogs.mod_logs._channel import resolve_mod_log_channel
from cogs.mod_logs._embeds import embed_batches, event_embed
from cogs.mod_logs._event_flags import CHANNEL_EVENT_FLAGS, DATABASE_EVENT_FLAGS
from cogs.mod_logs._events import AUDIT_EVENT, ModerationEvent, capture_event
from cogs.settings._guild_variables import MOD_LOG_CHANNEL, get_guild_variable, valid_guild_id


logger = logging.getLogger(__name__)
MOD_LOG_COLLECTION = "mod_logs"
MOD_LOG_CONFIG_COLLECTION = "mod_log_config"
_DATABASE_QUEUE_SIZE = 2048
_CHANNEL_QUEUE_SIZE = 1024
_BATCH_SIZE = 100
_BATCH_DELAY = 0.75
_DATABASE_TIMEOUT = 5
_CONFIG_RETRY_DELAY = 30
_CHANNEL_TIMEOUT = 15
_SHUTDOWN_TIMEOUT = 5
_MOD_LOG_USAGE = "Dùng `mod_logs off` để tắt hoặc `mod_logs on` để bật."

Parser = Callable[[dict[str, Any]], None]


class ModerationLogs(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.collection = bot.db[MOD_LOG_COLLECTION]
        self._config = bot.db[MOD_LOG_CONFIG_COLLECTION]
        self._paused_guilds: set[int] | None = None
        self._config_lock = asyncio.Lock()
        self._queues: dict[str, asyncio.Queue[ModerationEvent]] = {
            "database": asyncio.Queue(maxsize=_DATABASE_QUEUE_SIZE),
            "channel": asyncio.Queue(maxsize=_CHANNEL_QUEUE_SIZE),
        }
        self._overflow = Counter[str]()
        self._in_flight = Counter[str]()
        self._workers: list[asyncio.Task[None]] = []
        self._parsers: dict[str, tuple[Parser | None, Parser]] = {}
        self._audit_entries = AuditEntries()
        self._index_ready = False
        self._next_index_attempt = 0.0

    async def cog_load(self) -> None:
        await self._load_config()
        enabled = {
            name for name in DATABASE_EVENT_FLAGS.keys() | CHANNEL_EVENT_FLAGS.keys()
            if DATABASE_EVENT_FLAGS.get(name) or CHANNEL_EVENT_FLAGS.get(name)
        }
        if enabled:
            # Audit entries can provide context even with both audit destinations disabled.
            enabled.add(AUDIT_EVENT)
        parsers = self.bot._connection.parsers
        for name in enabled:
            original = parsers.get(name)
            wrapper = self._wrap_parser(name, original)
            self._parsers[name] = (original, wrapper)
            parsers[name] = wrapper
        self._workers = [
            asyncio.create_task(self._run_database(), name="mod-logs-database"),
            asyncio.create_task(
                self._run_queue("channel", self._deliver_channels), name="mod-logs-channel",
            ),
        ]

    async def cog_unload(self) -> None:
        parsers = self.bot._connection.parsers
        for name, (original, wrapper) in self._parsers.items():
            if parsers.get(name) is wrapper:
                if original is None:
                    parsers.pop(name)
                else:
                    parsers[name] = original
        self._parsers.clear()
        try:
            async with asyncio.timeout(_SHUTDOWN_TIMEOUT):
                await asyncio.gather(*(queue.join() for queue in self._queues.values()))
        except TimeoutError:
            for destination, queue in self._queues.items():
                pending = queue.qsize() + self._in_flight[destination]
                if pending:
                    logger.warning(
                        "Moderation log %s delivery interrupted with %d events pending",
                        destination, pending,
                    )
        finally:
            for worker in self._workers:
                worker.cancel()
            await asyncio.gather(*self._workers, return_exceptions=True)
            for destination in self._queues:
                self._report_overflow(destination)

    def _read_paused_guilds(self) -> set[int]:
        with timeout(_DATABASE_TIMEOUT):
            rows = self._config.find({"enabled": False}, {"_id": 1})
            return {row["_id"] for row in rows if valid_guild_id(row.get("_id"))}

    async def _load_config(self) -> None:
        try:
            self._paused_guilds = await asyncio.to_thread(self._read_paused_guilds)
        except (PyMongoError, OSError) as error:
            logger.warning("Could not load moderation logging preferences (%s)", type(error).__name__)

    def _logging_enabled(self, guild_id: int) -> bool:
        return self._paused_guilds is not None and guild_id not in self._paused_guilds

    def _save_logging(self, guild_id: int, enabled: bool) -> None:
        with timeout(_DATABASE_TIMEOUT):
            self._config.update_one({"_id": guild_id}, {"$set": {"enabled": enabled}}, upsert=True)

    @commands.command(name="mod_logs")
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    async def mod_logs(self, ctx: commands.Context, *, mode: str | None = None) -> None:
        """Bật, tắt hoặc xem trạng thái nhật ký kiểm duyệt của server."""
        paused_guilds = self._paused_guilds
        if paused_guilds is None:
            await ctx.send("❌ Chưa tải được trạng thái nhật ký. Vui lòng thử lại sau.")
            return
        guild_id = ctx.guild.id
        if mode is None:
            state = "bật" if self._logging_enabled(guild_id) else "tắt"
            await ctx.send(f"Nhật ký kiểm duyệt của server đang **{state}**.\n{_MOD_LOG_USAGE}")
            return

        mode = mode.strip().lower()
        if mode not in {"on", "off"}:
            await ctx.send(f"❌ {_MOD_LOG_USAGE}")
            return
        enabled = mode == "on"
        # Save and apply concurrent configuration changes in the same order.
        try:
            async with self._config_lock:
                await asyncio.to_thread(self._save_logging, guild_id, enabled)
                if enabled:
                    paused_guilds.discard(guild_id)
                else:
                    paused_guilds.add(guild_id)
        except (PyMongoError, OSError) as error:
            logger.warning(
                "Could not change moderation logging for guild %s (%s)",
                guild_id, type(error).__name__,
            )
            await ctx.send("❌ Không lưu được trạng thái nhật ký. Vui lòng thử lại sau.")
            return
        state = "bật" if enabled else "tắt"
        await ctx.send(f"✅ Đã {state} nhật ký kiểm duyệt của server trong MongoDB và kênh staff.")

    def configure_presence_intent(self) -> None:
        """Request presence before the first Identify when Discord grants access."""
        if not (DATABASE_EVENT_FLAGS.get("PRESENCE_UPDATE")
                or CHANNEL_EVENT_FLAGS.get("PRESENCE_UPDATE")):
            return
        flags = self.bot.application_flags
        if flags.gateway_presence or flags.gateway_presence_limited:
            # Client.intents returns a copy. Identify uses the connection's intents.
            self.bot._connection._intents.presences = True

    def _wrap_parser(self, name: str, original: Parser | None) -> Parser:
        # The websocket has recorded the current session/sequence by this point.
        # An async socket listener would run after Discord.py mutated its cache.
        def parse(payload: dict[str, Any]) -> None:
            try:
                self._capture(name, payload)
            except Exception as error:
                logger.warning(
                    "Could not capture moderation event %s (%s)\n%s",
                    name, type(error).__name__, "".join(traceback.format_tb(error.__traceback__)),
                )
            if original is not None:
                original(payload)

        return parse

    def _capture(self, name: str, payload: dict[str, Any]) -> None:
        if self._paused_guilds is None:
            return
        ws = self.bot.ws
        event = capture_event(
            self.bot._connection, name, payload,
            ws.session_id if ws is not None else None,
            ws.sequence if ws is not None else None,
        )
        if event is None or not self._logging_enabled(event.guild_id):
            return
        if name == AUDIT_EVENT and "audit_entry_id" in event.ids:
            self._audit_entries.add(event)
        if DATABASE_EVENT_FLAGS.get(name):
            self.log_to_database(event)
        if CHANNEL_EVENT_FLAGS.get(name):
            self.log_to_channel(event)

    def log_to_database(self, event: ModerationEvent) -> None:
        """Queue a database log without blocking the Gateway."""
        self._enqueue("database", event)

    def log_to_channel(self, event: ModerationEvent) -> None:
        """Queue a staff-channel log if the guild configured a destination."""
        if get_guild_variable(self.bot, event.guild_id, MOD_LOG_CHANNEL):
            self._enqueue("channel", event)

    def _enqueue(self, destination: str, event: ModerationEvent) -> None:
        try:
            self._queues[destination].put_nowait(event)
        except asyncio.QueueFull:
            self._overflow[destination] += 1

    def _report_overflow(self, destination: str) -> None:
        count = self._overflow.pop(destination, 0)
        if count:
            logger.warning("Moderation log %s queue overflow dropped %d events", destination, count)

    async def _run_queue(
        self,
        destination: str,
        deliver: Callable[[list[ModerationEvent]], Awaitable[None]],
    ) -> None:
        queue = self._queues[destination]
        while True:
            batch = [await queue.get()]
            self._in_flight[destination] = 1
            try:
                await asyncio.sleep(_BATCH_DELAY)
                while len(batch) < _BATCH_SIZE and not queue.empty():
                    batch.append(queue.get_nowait())
                self._in_flight[destination] = len(batch)
                await deliver(batch)
            except Exception as error:
                logger.warning(
                    "Moderation log %s batch failed to deliver %d events (%s)\n%s",
                    destination, len(batch), type(error).__name__,
                    "".join(traceback.format_tb(error.__traceback__)),
                )
            finally:
                for _ in batch:
                    queue.task_done()
                self._in_flight[destination] = 0
                self._report_overflow(destination)

    async def _run_database(self) -> None:
        while self._paused_guilds is None:
            await asyncio.sleep(_CONFIG_RETRY_DELAY)
            await self._load_config()
        await self._ensure_index()
        await self._run_queue("database", self._deliver_database)

    def _create_index(self) -> None:
        with timeout(_DATABASE_TIMEOUT):
            self.collection.create_index(
                [("guild_id", ASCENDING), ("captured_at", DESCENDING)], name="guild_captured_at",
            )

    async def _ensure_index(self) -> None:
        now = asyncio.get_running_loop().time()
        if self._index_ready or now < self._next_index_attempt:
            return
        self._next_index_attempt = now + 60
        try:
            await asyncio.to_thread(self._create_index)
        except (PyMongoError, OSError) as error:
            logger.warning("Could not create the moderation log index (%s)", type(error).__name__)
        else:
            self._index_ready = True

    def _upsert_batch(self, operations: list[UpdateOne]) -> None:
        with timeout(_DATABASE_TIMEOUT):
            self.collection.bulk_write(operations, ordered=False)

    async def _deliver_database(self, events: list[ModerationEvent]) -> None:
        unique_events: dict[str, ModerationEvent] = {}
        for event in events:
            unique_events.setdefault(event.id, event)
        for attempt in (1, 2):
            operations = []
            for event in unique_events.values():
                if not self._logging_enabled(event.guild_id):
                    continue
                document = event.document(self._audit_entries.for_event(event))
                event_id = document.pop("_id")
                operations.append(UpdateOne(
                    {"_id": event_id}, {"$setOnInsert": document}, upsert=True,
                ))
            if not operations:
                return
            try:
                await asyncio.to_thread(self._upsert_batch, operations)
            except (PyMongoError, OSError) as error:
                if attempt == 1:
                    continue  # An ambiguous acknowledgement is safe to retry with these IDs.
                count = len(operations)
                if isinstance(error, BulkWriteError) and not error.details.get("writeConcernErrors"):
                    count = len(error.details.get("writeErrors", ())) or count
                logger.warning(
                    "Moderation log database failed to deliver %d events (%s)",
                    count, type(error).__name__,
                )
            else:
                await self._ensure_index()
                return

    async def _deliver_channels(self, events: list[ModerationEvent]) -> None:
        by_guild: dict[int, list[ModerationEvent]] = defaultdict(list)
        for event in events:
            if self._logging_enabled(event.guild_id):
                by_guild[event.guild_id].append(event)

        failures = Counter[str]()
        for guild_id, guild_events in by_guild.items():
            embeds = (event_embed(event, self._audit_entries.for_event(event)) for event in guild_events)
            for batch in embed_batches(embeds):
                if not self._logging_enabled(guild_id):
                    break
                guild = self.bot.get_guild(guild_id)
                channel_id = get_guild_variable(self.bot, guild_id, MOD_LOG_CHANNEL)
                channel = resolve_mod_log_channel(guild, channel_id) if guild is not None else None
                if channel is None:
                    failures["channel unavailable or permissions missing"] += len(batch)
                    continue
                try:
                    async with asyncio.timeout(_CHANNEL_TIMEOUT):
                        await channel.send(embeds=batch, allowed_mentions=discord.AllowedMentions.none())
                except (discord.HTTPException, aiohttp.ClientError, OSError) as error:
                    failures[type(error).__name__] += len(batch)
        for reason, count in failures.items():
            logger.warning("Moderation log channel failed to deliver %d events (%s)", count, reason)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ModerationLogs(bot))
