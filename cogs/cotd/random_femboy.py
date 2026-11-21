"""Random femboy image, plus a button browser to list and delete saved images."""

import logging
import random
from typing import Any

import discord
from discord.ext import commands
from pymongo.errors import PyMongoError

logger = logging.getLogger(__name__)

FEMBOY_COLLECTION = "femboy"
IMAGES_COLLECTION = "images"
BROWSER_TIMEOUT_SECONDS = 180
FEMBOY_PINK = 0xFF69B4
DELETE_RED = 0xE74C3C
NO_MENTIONS = discord.AllowedMentions.none()
FEMBOY_QUERY: dict[str, str] = {"image_collection": FEMBOY_COLLECTION}

EMPTY_MESSAGE = "Hiện không có hình femboy nào được lưu trong cơ sở dữ liệu."
DB_ERROR = "Không đọc được cơ sở dữ liệu. Hãy thử lại sau."
UPDATE_ERROR = "Không cập nhật được tin nhắn. Hãy gọi lại lệnh."
DELETE_DENIED = "Bạn cần quyền Quản lý tin nhắn để xóa ảnh."
BUSY_MESSAGE = "Đang xử lý. Chờ một chút nhé."
MISSING_ID_MESSAGE = "Ảnh này không có mã để xóa."
STALE_ACTION = "Thao tác này không còn hiệu lực."
DELETED_NOTICE = "Đã xóa ảnh khỏi bộ sưu tập."
ALREADY_GONE_NOTICE = "Ảnh này đã được xóa trước đó."
NO_URL_MESSAGE = "Ảnh này không có đường dẫn."
GENERIC_ERROR = "Có lỗi xảy ra. Hãy thử lại."
CONFIRM_DESCRIPTION = "Ảnh sẽ bị xóa khỏi bộ sưu tập femboy. Không thể hoàn tác."
NEED_LIST_MESSAGE = "Hãy bấm Danh sách trước."
FOOTER_HINT = "Chỉ người gọi lệnh được bấm • Hết hạn sau 3 phút"

SOCIAL_FIELDS = (
    ("fb", "📘 Facebook"),
    ("ig", "📸 Instagram"),
    ("x", "❌ X"),
)


def member_can_delete(user: Any) -> bool:
    """Return whether this member may remove a saved femboy image."""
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


def message_content(image: dict[str, Any]) -> str:
    """Use the saved URL so Discord previews the image."""
    url = image.get("url")
    if isinstance(url, str) and url.strip():
        return url.strip()
    return NO_URL_MESSAGE


def build_femboy_embed(
    image: dict[str, Any],
    *,
    index: int | None = None,
    total: int | None = None,
    confirming: bool = False,
    notice: str | None = None,
) -> discord.Embed:
    """Build the pink metadata embed, or the red delete confirmation."""
    embed = discord.Embed(
        title="Xóa ảnh này?" if confirming else "Thông tin thêm về femboy này",
        description=CONFIRM_DESCRIPTION if confirming else notice,
        color=DELETE_RED if confirming else FEMBOY_PINK,
    )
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
    else:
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

    def index_of(self, image_id: Any) -> int:
        return int(
            self.collection.count_documents(
                {
                    "image_collection": FEMBOY_COLLECTION,
                    "_id": {"$lt": image_id},
                }
            )
        )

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
        logger.debug("Could not send femboy browser notice", exc_info=True)


class FemboyNavButton(discord.ui.Button["FemboyBrowserView"]):
    def __init__(self, *, label: str, emoji: str, delta: int) -> None:
        super().__init__(
            label=label,
            emoji=emoji,
            style=discord.ButtonStyle.secondary,
            row=0,
        )
        self.delta = delta

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if isinstance(view, FemboyBrowserView):
            await view.move(interaction, self.delta)


class FemboyListButton(discord.ui.Button["FemboyBrowserView"]):
    def __init__(self) -> None:
        super().__init__(
            label="Danh sách",
            emoji="📋",
            style=discord.ButtonStyle.primary,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if isinstance(view, FemboyBrowserView):
            await view.show_list(interaction)


class FemboyDeleteButton(discord.ui.Button["FemboyBrowserView"]):
    def __init__(self) -> None:
        super().__init__(
            label="Xóa",
            emoji="🗑️",
            style=discord.ButtonStyle.danger,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if isinstance(view, FemboyBrowserView):
            await view.ask_delete(interaction)


class FemboyConfirmDeleteButton(discord.ui.Button["FemboyBrowserView"]):
    def __init__(self) -> None:
        super().__init__(
            label="Xác nhận xóa",
            emoji="✅",
            style=discord.ButtonStyle.danger,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if isinstance(view, FemboyBrowserView):
            await view.confirm_delete(interaction)


class FemboyCancelDeleteButton(discord.ui.Button["FemboyBrowserView"]):
    def __init__(self) -> None:
        super().__init__(
            label="Huỷ",
            emoji="❎",
            style=discord.ButtonStyle.secondary,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if isinstance(view, FemboyBrowserView):
            await view.cancel_delete(interaction)


class FemboyBrowserView(discord.ui.View):
    """Author-only panel to browse the femboy collection and confirm a delete."""

    def __init__(
        self,
        cog: "RandomFemboyCog",
        *,
        author_id: int,
        prefix: str,
        image: dict[str, Any],
    ) -> None:
        super().__init__(timeout=BROWSER_TIMEOUT_SECONDS)
        self.cog = cog
        self.author_id = author_id
        self.prefix = prefix
        self.image = image
        self.mode = "random"
        self._return_mode = "random"
        self.index = 0
        self.total = 0
        self.message: discord.Message | None = None
        self._busy = False
        self._closed = False
        self.prev_button = FemboyNavButton(label="Trước", emoji="⬅️", delta=-1)
        self.list_button = FemboyListButton()
        self.next_button = FemboyNavButton(label="Sau", emoji="➡️", delta=1)
        self.delete_button = FemboyDeleteButton()
        self.confirm_button = FemboyConfirmDeleteButton()
        self.cancel_button = FemboyCancelDeleteButton()
        self._apply_buttons()

    def _apply_buttons(self) -> None:
        self.clear_items()
        if self.mode == "confirm":
            self.add_item(self.confirm_button)
            self.add_item(self.cancel_button)
            return
        listing = self.mode == "list"
        self.prev_button.disabled = not (listing and self.index > 0)
        self.next_button.disabled = not (listing and self.index < self.total - 1)
        self.list_button.disabled = listing
        self.add_item(self.prev_button)
        self.add_item(self.list_button)
        self.add_item(self.next_button)
        self.add_item(self.delete_button)

    def _position(self) -> tuple[int | None, int | None]:
        showing_list = self.mode == "list" or (
            self.mode == "confirm" and self._return_mode == "list"
        )
        if showing_list and self.total > 0:
            return self.index, self.total
        return None, None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await send_private(
                interaction,
                "Chỉ người gọi lệnh được dùng các nút này. "
                f"Hãy gọi `{self.prefix}random_femboy`.",
            )
            return False
        if self._closed or self.is_finished():
            await send_private(
                interaction,
                f"Bảng đã hết hạn. Hãy gọi lại `{self.prefix}random_femboy`.",
            )
            return False
        return True

    async def on_timeout(self) -> None:
        self._closed = True
        for child in self.children:
            child.disabled = True
        self.cog._views.discard(self)
        message = self.message
        if message is None:
            return
        try:
            await message.edit(view=self)
        except discord.HTTPException:
            logger.debug("Could not disable expired femboy browser", exc_info=True)

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,
    ) -> None:
        logger.exception("Femboy browser button failed", exc_info=error)
        self._busy = False
        await send_private(interaction, GENERIC_ERROR)

    def _claim(self) -> bool:
        if self._busy:
            return False
        self._busy = True
        return True

    async def _reject_if_busy(self, interaction: discord.Interaction) -> bool:
        if self._claim():
            return False
        await send_private(interaction, BUSY_MESSAGE)
        return True

    async def _edit(
        self,
        interaction: discord.Interaction,
        *,
        confirming: bool = False,
        notice: str | None = None,
    ) -> None:
        self._apply_buttons()
        index, total = self._position()
        payload = {
            "content": message_content(self.image),
            "embed": build_femboy_embed(
                self.image,
                index=index,
                total=total,
                confirming=confirming,
                notice=notice,
            ),
            "view": self,
            "allowed_mentions": NO_MENTIONS,
        }
        try:
            if interaction.response.is_done():
                await interaction.edit_original_response(**payload)
            else:
                await interaction.response.edit_message(**payload)
        except discord.HTTPException:
            logger.warning("Could not update femboy browser message", exc_info=True)
            await send_private(interaction, UPDATE_ERROR)

    async def _show_empty(self, interaction: discord.Interaction) -> None:
        self._closed = True
        self.cog._views.discard(self)
        self.stop()
        try:
            if interaction.response.is_done():
                await interaction.edit_original_response(
                    content=EMPTY_MESSAGE,
                    embed=None,
                    view=None,
                )
            else:
                await interaction.response.edit_message(
                    content=EMPTY_MESSAGE,
                    embed=None,
                    view=None,
                )
        except discord.HTTPException:
            logger.warning("Could not clear empty femboy browser", exc_info=True)
            await send_private(interaction, UPDATE_ERROR)

    async def show_list(self, interaction: discord.Interaction) -> None:
        if await self._reject_if_busy(interaction):
            return
        try:
            try:
                total = self.cog.catalog.count()
                image_id = self.image.get("_id")
                raw_index = (
                    self.cog.catalog.index_of(image_id) if image_id is not None else 0
                )
                index = clamp_index(raw_index, total)
                image = self.cog.catalog.at(index) if index is not None else None
            except PyMongoError:
                logger.exception("Could not list femboy images")
                await send_private(interaction, DB_ERROR)
                return
            if image is None:
                await self._show_empty(interaction)
                return
            self.mode = "list"
            self._return_mode = "list"
            self.total = total
            self.index = index
            self.image = image
            await self._edit(interaction)
        finally:
            self._busy = False

    async def move(self, interaction: discord.Interaction, delta: int) -> None:
        if await self._reject_if_busy(interaction):
            return
        try:
            if self.mode != "list":
                await send_private(interaction, NEED_LIST_MESSAGE)
                return
            try:
                total = self.cog.catalog.count()
                index = clamp_index(self.index + delta, total)
                image = self.cog.catalog.at(index) if index is not None else None
            except PyMongoError:
                logger.exception("Could not page femboy images")
                await send_private(interaction, DB_ERROR)
                return
            if index is None or image is None:
                await self._show_empty(interaction)
                return
            self.total = total
            self.index = index
            self.image = image
            await self._edit(interaction)
        finally:
            self._busy = False

    async def ask_delete(self, interaction: discord.Interaction) -> None:
        if await self._reject_if_busy(interaction):
            return
        try:
            if not member_can_delete(interaction.user):
                await send_private(interaction, DELETE_DENIED)
                return
            if self.image.get("_id") is None:
                await send_private(interaction, MISSING_ID_MESSAGE)
                return
            if self.mode == "confirm":
                await send_private(interaction, STALE_ACTION)
                return
            self._return_mode = self.mode
            self.mode = "confirm"
            await self._edit(interaction, confirming=True)
        finally:
            self._busy = False

    async def cancel_delete(self, interaction: discord.Interaction) -> None:
        if await self._reject_if_busy(interaction):
            return
        try:
            if self.mode != "confirm":
                await send_private(interaction, STALE_ACTION)
                return
            self.mode = (
                self._return_mode
                if self._return_mode in {"list", "random"}
                else "random"
            )
            await self._edit(interaction)
        finally:
            self._busy = False

    async def confirm_delete(self, interaction: discord.Interaction) -> None:
        if await self._reject_if_busy(interaction):
            return
        try:
            if self.mode != "confirm":
                await send_private(interaction, STALE_ACTION)
                return
            if not member_can_delete(interaction.user):
                await send_private(interaction, DELETE_DENIED)
                return
            image_id = self.image.get("_id")
            try:
                deleted = self.cog.catalog.delete(image_id)
                total = self.cog.catalog.count()
                raw_index = (
                    self.cog.catalog.index_of(image_id) if image_id is not None else 0
                )
                index = clamp_index(raw_index, total)
                image = self.cog.catalog.at(index) if index is not None else None
            except PyMongoError:
                logger.exception("Could not delete femboy image %s", image_id)
                await send_private(interaction, DB_ERROR)
                return
            if deleted:
                logger.info("Deleted femboy image %s", image_id)
            if index is None or image is None:
                await self._show_empty(interaction)
                return
            self.mode = "list"
            self._return_mode = "list"
            self.total = total
            self.index = index
            self.image = image
            notice = DELETED_NOTICE if deleted else ALREADY_GONE_NOTICE
            await self._edit(interaction, notice=notice)
        finally:
            self._busy = False


class RandomFemboyCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.db = bot.db
        self.catalog = FemboyImageCatalog(bot.db)
        self._views: set[FemboyBrowserView] = set()

    async def cog_unload(self) -> None:
        for view in list(self._views):
            view._closed = True
            for child in view.children:
                child.disabled = True
            message = view.message
            view.stop()
            if message is None:
                continue
            try:
                await message.edit(view=view)
            except discord.HTTPException:
                logger.debug("Could not disable femboy browser on unload", exc_info=True)
        self._views.clear()

    @commands.command(
        name="random_femboy",
        help="Xem ảnh femboy ngẫu nhiên, rồi duyệt hoặc xóa bằng nút.",
    )
    async def random_femboy(self, ctx: commands.Context) -> None:
        """Show one random saved femboy image and attach list/delete buttons."""
        try:
            image = self.catalog.pick_random()
        except PyMongoError:
            logger.exception("Could not load a random femboy image")
            await ctx.send(DB_ERROR)
            return
        if image is None:
            await ctx.send(EMPTY_MESSAGE)
            return

        view = FemboyBrowserView(
            self,
            author_id=ctx.author.id,
            prefix=ctx.prefix or "!tf ",
            image=image,
        )
        message = await ctx.send(
            message_content(image),
            embed=build_femboy_embed(image),
            view=view,
            allowed_mentions=NO_MENTIONS,
        )
        view.message = message
        self._views.add(view)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RandomFemboyCog(bot))
