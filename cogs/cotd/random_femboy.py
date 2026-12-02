"""Show, browse, and delete saved femboy images."""

import logging
import random
from typing import Any
from urllib.parse import urlsplit

import discord
from discord.ext import commands
from pymongo.errors import PyMongoError

logger = logging.getLogger(__name__)

FEMBOY_COLLECTION = "femboy"
IMAGES_COLLECTION = "images"
VIEW_TIMEOUT_SECONDS = 180
FEMBOY_PINK = 0xFF69B4
DELETE_RED = 0xE74C3C
NO_MENTIONS = discord.AllowedMentions.none()
FEMBOY_QUERY: dict[str, str] = {"image_collection": FEMBOY_COLLECTION}
DISCORD_ATTACHMENT_HOSTS = {
    "cdn.discordapp.com",
    "cdn.discordapp.net",
    "media.discordapp.com",
    "media.discordapp.net",
}

EMPTY_MESSAGE = "Hiện không có hình femboy nào được lưu trong cơ sở dữ liệu."
DB_ERROR = "Không đọc được cơ sở dữ liệu. Hãy thử lại sau."
UPDATE_ERROR = "Không cập nhật được tin nhắn. Hãy gọi lại lệnh."
LIST_DENIED = "Bạn cần quyền Quản lý tin nhắn trong server để xem danh sách ảnh."
DELETE_DENIED = "Bạn cần quyền Quản lý tin nhắn để xóa ảnh."
BUSY_MESSAGE = "Đang xử lý. Chờ một chút nhé."
MISSING_ID_MESSAGE = "Ảnh này không có mã để xóa."
STALE_ACTION = "Thao tác này không còn hiệu lực."
DELETED_NOTICE = "Đã xóa ảnh khỏi bộ sưu tập."
ALREADY_GONE_NOTICE = "Ảnh này đã được xóa trước đó."
CANCELLED_NOTICE = "Đã hủy xóa ảnh."
NO_URL_MESSAGE = "Ảnh này không có đường dẫn."
GENERIC_ERROR = "Có lỗi xảy ra. Hãy thử lại."
CONFIRM_DESCRIPTION = "Ảnh sẽ bị xóa khỏi bộ sưu tập femboy. Không thể hoàn tác."
FOOTER_HINT = "Chỉ người gọi lệnh được bấm • Hết hạn sau 3 phút"

SOCIAL_FIELDS = (
    ("fb", "📘 Facebook"),
    ("ig", "📸 Instagram"),
    ("x", "❌ X"),
)


def has_manage_messages(user: Any) -> bool:
    """Return whether this member has the guild's Manage Messages permission."""
    permissions = getattr(user, "guild_permissions", None)
    return bool(getattr(permissions, "manage_messages", False))


def metadata_field_value(value: Any) -> str | None:
    """Return embed-safe social text, or None when the value is blank."""
    text = str(value).strip()
    if not text:
        return None
    if len(text) > 1024:
        return text[:1021] + "..."
    return text


def image_embed_url(image: dict[str, Any]) -> str | None:
    """Use the base CDN URL so Discord can refresh its signature for the embed."""
    for key in ("url", "proxy_url"):
        value = image.get(key)
        if not isinstance(value, str):
            continue
        url = value.strip()
        try:
            parsed = urlsplit(url)
            host = parsed.hostname
        except ValueError:
            continue
        if (
            parsed.scheme not in {"http", "https"}
            or not host
            or parsed.username is not None
            or any(character.isspace() for character in url)
        ):
            continue
        if host in DISCORD_ATTACHMENT_HOSTS and parsed.path.startswith("/attachments/"):
            return f"https://cdn.discordapp.com{parsed.path}"
        return url
    return None


def build_femboy_embed(
    image: dict[str, Any],
    *,
    index: int | None = None,
    total: int | None = None,
    description: str | None = None,
) -> discord.Embed:
    """Embed the saved photo and its metadata with an optional page number."""
    embed = discord.Embed(
        title="Thông tin thêm về femboy này",
        description=description,
        color=FEMBOY_PINK,
    )
    url = image_embed_url(image)
    if url is not None:
        embed.set_image(url=url)
    else:
        embed.description = f"{description}\n{NO_URL_MESSAGE}" if description else NO_URL_MESSAGE
    metadata = image.get("metadata")
    if isinstance(metadata, dict):
        for key, label in SOCIAL_FIELDS:
            if key not in metadata:
                continue
            value = metadata_field_value(metadata[key])
            if value is not None:
                embed.add_field(name=label, value=value, inline=False)
    if index is not None and total:
        embed.set_footer(text=f"Ảnh {index + 1}/{total} • {FOOTER_HINT}")
    return embed


def build_delete_embed(image: dict[str, Any], number: int) -> discord.Embed:
    """Preview the saved image selected for deletion."""
    embed = build_femboy_embed(image, description=CONFIRM_DESCRIPTION)
    embed.title = f"Xóa ảnh số {number}?"
    embed.color = DELETE_RED
    embed.set_footer(text=FOOTER_HINT)
    return embed


def clamp_index(index: int, total: int) -> int | None:
    """Keep a page index inside the remaining images."""
    if total <= 0:
        return None
    return max(0, min(index, total - 1))


class FemboyImageCatalog:
    """Read and delete `images` documents in the femboy collection."""

    def __init__(self, database: Any) -> None:
        self.collection = database[IMAGES_COLLECTION]

    def count(self) -> int:
        return int(self.collection.count_documents(FEMBOY_QUERY))

    def at(self, index: int) -> dict[str, Any] | None:
        if index < 0:
            return None
        found = list(
            self.collection.find(FEMBOY_QUERY).sort("_id", 1).skip(index).limit(1)
        )
        return found[0] if found else None

    def page(self, index: int) -> tuple[dict[str, Any], int, int] | None:
        """Return the image, page index, and count for the nearest available page."""
        total = self.count()
        page_index = clamp_index(index, total)
        if page_index is None:
            return None
        image = self.at(page_index)
        if image is None:
            return None
        return image, page_index, total

    def pick_random(self) -> dict[str, Any] | None:
        total = self.count()
        if total <= 0:
            return None
        return self.at(random.randint(0, total - 1))

    def delete(self, image_id: Any) -> bool:
        result = self.collection.delete_one(
            {"_id": image_id, "image_collection": FEMBOY_COLLECTION}
        )
        return bool(getattr(result, "deleted_count", 0))


async def send_private(interaction: discord.Interaction, content: str) -> None:
    try:
        if interaction.response.is_done():
            await interaction.followup.send(
                content,
                ephemeral=True,
                allowed_mentions=NO_MENTIONS,
            )
        else:
            await interaction.response.send_message(
                content,
                ephemeral=True,
                allowed_mentions=NO_MENTIONS,
            )
    except discord.HTTPException:
        logger.debug("Could not send femboy interaction notice", exc_info=True)


class _FemboyView(discord.ui.View):
    """Track an author-only view until it closes or times out."""

    def __init__(
        self,
        cog: "RandomFemboyCog",
        *,
        author_id: int,
        command_display: str,
    ) -> None:
        super().__init__(timeout=VIEW_TIMEOUT_SECONDS)
        self.cog = cog
        self.author_id = author_id
        self.command_display = command_display
        self.message: discord.Message | None = None
        self._busy = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await send_private(interaction, "Chỉ người gọi lệnh được dùng các nút này.")
            return False
        if self.is_finished():
            await send_private(
                interaction,
                f"Bảng đã đóng. Hãy gọi lại `{self.command_display}`.",
            )
            return False
        return True

    def _close(self) -> None:
        self.stop()
        self.cog._views.discard(self)

    async def _claim(self, interaction: discord.Interaction) -> bool:
        if self.is_finished():
            await send_private(interaction, STALE_ACTION)
            return False
        if self._busy:
            await send_private(interaction, BUSY_MESSAGE)
            return False
        self._busy = True
        return True

    async def on_timeout(self) -> None:
        self._close()
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                logger.debug("Could not disable femboy view", exc_info=True)

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,
    ) -> None:
        logger.exception("Femboy view button failed", exc_info=error)
        await send_private(interaction, GENERIC_ERROR)

    async def _edit(
        self,
        interaction: discord.Interaction,
        *,
        content: str | None,
        embed: discord.Embed | None,
        view: discord.ui.View | None,
        failure_notice: str = UPDATE_ERROR,
    ) -> bool:
        payload = {
            "content": content,
            "embed": embed,
            "view": view,
            "allowed_mentions": NO_MENTIONS,
        }
        try:
            if interaction.response.is_done():
                await interaction.edit_original_response(**payload)
            else:
                await interaction.response.edit_message(**payload)
        except discord.HTTPException:
            logger.warning("Could not update femboy view message", exc_info=True)
            await send_private(interaction, failure_notice)
            return False
        return True

    async def _finish(self, interaction: discord.Interaction, notice: str) -> None:
        if self.is_finished():
            await send_private(interaction, STALE_ACTION)
            return
        self._close()
        await self._edit(
            interaction, content=notice, embed=None, view=None, failure_notice=notice
        )

    async def _replace(
        self,
        interaction: discord.Interaction,
        replacement: "_FemboyView",
        *,
        embed: discord.Embed,
        failure_notice: str = UPDATE_ERROR,
    ) -> bool:
        if not await self._edit(
            interaction,
            content=None,
            embed=embed,
            view=replacement,
            failure_notice=failure_notice,
        ):
            replacement.stop()
            return False
        replacement.message = self.message
        if self.is_finished():
            await replacement.on_timeout()
            return False
        self._close()
        self.cog._views.add(replacement)
        return True


class FemboyBrowserView(_FemboyView):
    """Page through the current numbered collection."""

    def __init__(
        self,
        cog: "RandomFemboyCog",
        *,
        author_id: int,
        command_display: str,
        image: dict[str, Any],
        index: int,
        total: int,
    ) -> None:
        super().__init__(cog, author_id=author_id, command_display=command_display)
        self.image = image
        self.index = index
        self.total = total
        self._update_buttons(self.index, self.total)

    def _update_buttons(self, index: int, total: int) -> None:
        self.prev_button.disabled = index == 0
        self.next_button.disabled = index >= total - 1

    @discord.ui.button(label="Trước", emoji="⬅️", style=discord.ButtonStyle.secondary)
    async def prev_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self.move(interaction, -1)

    @discord.ui.button(label="Sau", emoji="➡️", style=discord.ButtonStyle.secondary)
    async def next_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self.move(interaction, 1)

    @discord.ui.button(label="Xóa", emoji="🗑️", style=discord.ButtonStyle.danger)
    async def delete_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not has_manage_messages(interaction.user):
            await send_private(interaction, DELETE_DENIED)
            return
        if not await self._claim(interaction):
            return
        try:
            image_id = self.image.get("_id")
            if image_id is None:
                await send_private(interaction, MISSING_ID_MESSAGE)
                return
            confirmation = FemboyDeleteView(
                self.cog,
                author_id=self.author_id,
                command_display=self.command_display,
                image_id=image_id,
                return_index=self.index,
            )
            await self._replace(
                interaction,
                confirmation,
                embed=build_delete_embed(self.image, self.index + 1),
            )
        finally:
            self._busy = False

    async def move(self, interaction: discord.Interaction, delta: int) -> None:
        if not has_manage_messages(interaction.user):
            await send_private(interaction, LIST_DENIED)
            return
        if not await self._claim(interaction):
            return
        try:
            try:
                page = self.cog.catalog.page(self.index + delta)
            except PyMongoError:
                logger.exception("Could not page femboy images")
                await send_private(interaction, DB_ERROR)
                return
            if page is None:
                await self._finish(interaction, EMPTY_MESSAGE)
                return
            image, index, total = page
            self._update_buttons(index, total)
            updated = await self._edit(
                interaction,
                content=None,
                embed=build_femboy_embed(image, index=index, total=total),
                view=self,
            )
            if updated:
                self.image, self.index, self.total = image, index, total
            elif not self.is_finished():
                self._update_buttons(self.index, self.total)
        finally:
            self._busy = False


class FemboyDeleteView(_FemboyView):
    """Confirm deletion of the one document shown in the preview."""

    def __init__(
        self,
        cog: "RandomFemboyCog",
        *,
        author_id: int,
        command_display: str,
        image_id: Any,
        return_index: int | None = None,
    ) -> None:
        super().__init__(cog, author_id=author_id, command_display=command_display)
        self.image_id = image_id
        self.return_index = return_index

    @discord.ui.button(label="Xác nhận xóa", emoji="✅", style=discord.ButtonStyle.danger)
    async def confirm_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not has_manage_messages(interaction.user):
            await send_private(interaction, DELETE_DENIED)
            return
        if not await self._claim(interaction):
            return
        try:
            try:
                deleted = self.cog.catalog.delete(self.image_id)
            except PyMongoError:
                logger.exception("Could not delete femboy image %s", self.image_id)
                await send_private(interaction, DB_ERROR)
                return
            if deleted:
                logger.info("Deleted femboy image %s", self.image_id)
            notice = DELETED_NOTICE if deleted else ALREADY_GONE_NOTICE
            await self._complete(interaction, notice)
        finally:
            self._busy = False

    @discord.ui.button(label="Hủy", emoji="❎", style=discord.ButtonStyle.secondary)
    async def cancel_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await self._claim(interaction):
            return
        try:
            await self._complete(interaction, CANCELLED_NOTICE)
        finally:
            self._busy = False

    async def _complete(self, interaction: discord.Interaction, notice: str) -> None:
        if self.return_index is None or not has_manage_messages(interaction.user):
            await self._finish(interaction, notice)
            return
        try:
            page = self.cog.catalog.page(self.return_index)
        except PyMongoError:
            logger.exception("Could not reopen femboy browser after confirmation")
            await self._finish(interaction, f"{notice}\n{DB_ERROR}")
            return
        if page is None:
            await self._finish(interaction, f"{notice}\n{EMPTY_MESSAGE}")
            return

        image, index, total = page
        browser = FemboyBrowserView(
            self.cog,
            author_id=self.author_id,
            command_display=self.command_display,
            image=image,
            index=index,
            total=total,
        )
        if not await self._replace(
            interaction,
            browser,
            embed=build_femboy_embed(image, index=index, total=total, description=notice),
            failure_notice=f"{notice}\n{UPDATE_ERROR}",
        ):
            self._close()


class RandomFemboyCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.db = bot.db
        self.catalog = FemboyImageCatalog(bot.db)
        self._views: set[_FemboyView] = set()

    async def cog_unload(self) -> None:
        for view in list(self._views):
            await view.on_timeout()

    @commands.group(
        name="random_femboy",
        invoke_without_command=True,
        help="Xem ảnh femboy ngẫu nhiên kèm thông tin mạng xã hội.",
    )
    async def random_femboy(self, ctx: commands.Context) -> None:
        """Show one random saved femboy image with its metadata."""
        try:
            image = self.catalog.pick_random()
        except PyMongoError:
            logger.exception("Could not load a random femboy image")
            await ctx.send(DB_ERROR)
            return
        if image is None:
            await ctx.send(EMPTY_MESSAGE)
            return

        await ctx.send(
            embed=build_femboy_embed(image),
            allowed_mentions=NO_MENTIONS,
        )

    @random_femboy.command(name="list", help="Duyệt và xóa ảnh femboy đã lưu.")
    @commands.has_guild_permissions(manage_messages=True)
    async def list_femboy(self, ctx: commands.Context) -> None:
        """Open the collection browser on the first saved image."""
        try:
            page = self.catalog.page(0)
        except PyMongoError:
            logger.exception("Could not list femboy images")
            await ctx.send(DB_ERROR)
            return
        if page is None:
            await ctx.send(EMPTY_MESSAGE)
            return

        image, index, total = page
        view = FemboyBrowserView(
            self,
            author_id=ctx.author.id,
            command_display=f"{ctx.prefix or '!tf '}random_femboy list",
            image=image,
            index=index,
            total=total,
        )
        message = await ctx.send(
            embed=build_femboy_embed(image, index=index, total=total),
            view=view,
            allowed_mentions=NO_MENTIONS,
        )
        view.message = message
        self._views.add(view)

    @list_femboy.error
    async def list_femboy_error(
        self, ctx: commands.Context, error: commands.CommandError
    ) -> None:
        if isinstance(error, (commands.NoPrivateMessage, commands.MissingPermissions)):
            await ctx.send(LIST_DENIED, allowed_mentions=NO_MENTIONS)
            return
        raise error

    @random_femboy.command(
        name="delete",
        help="Xem trước và xác nhận xóa ảnh theo số thứ tự trong danh sách.",
        ignore_extra=False,
    )
    @commands.has_guild_permissions(manage_messages=True)
    async def delete_femboy(
        self, ctx: commands.Context, number: commands.Range[int, 1]
    ) -> None:
        """Look up the current list number and confirm removal of that document."""
        prefix = ctx.prefix or "!tf "
        try:
            total = self.catalog.count()
            image = self.catalog.at(number - 1) if number <= total else None
        except PyMongoError:
            logger.exception("Could not load a femboy image for deletion")
            await ctx.send(DB_ERROR)
            return
        if image is None:
            await ctx.send(
                f"Không tìm thấy ảnh theo số này. Hãy xem `{prefix}random_femboy list`.",
                allowed_mentions=NO_MENTIONS,
            )
            return
        image_id = image.get("_id")
        if image_id is None:
            await ctx.send(MISSING_ID_MESSAGE)
            return

        view = FemboyDeleteView(
            self,
            author_id=ctx.author.id,
            command_display=f"{prefix}random_femboy delete {number}",
            image_id=image_id,
        )
        view.message = await ctx.send(
            embed=build_delete_embed(image, number),
            view=view,
            allowed_mentions=NO_MENTIONS,
        )
        self._views.add(view)

    @delete_femboy.error
    async def delete_femboy_error(
        self, ctx: commands.Context, error: commands.CommandError
    ) -> None:
        if isinstance(error, commands.NoPrivateMessage):
            message = "Lệnh xóa ảnh chỉ dùng được trong server."
        elif isinstance(error, commands.MissingPermissions):
            message = DELETE_DENIED
        elif isinstance(error, commands.UserInputError):
            prefix = ctx.prefix or "!tf "
            message = f"Dùng `{prefix}random_femboy delete <số thứ tự>` với số nguyên dương."
        else:
            raise error
        await ctx.send(message, allowed_mentions=NO_MENTIONS)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RandomFemboyCog(bot))
