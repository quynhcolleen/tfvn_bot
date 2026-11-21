import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
from discord.ext import commands
from pymongo.errors import PyMongoError

from cogs.cotd.random_femboy import (
    ALREADY_GONE_NOTICE,
    BUSY_MESSAGE,
    CANCELLED_NOTICE,
    DB_ERROR,
    DELETE_DENIED,
    DELETED_NOTICE,
    EMPTY_MESSAGE,
    LIST_DENIED,
    NO_URL_MESSAGE,
    STALE_ACTION,
    UPDATE_ERROR,
    FemboyDeleteView,
    build_femboy_embed,
    clamp_index,
    has_manage_messages,
    metadata_field_value,
)


ATTACHMENT_URL = "https://cdn.discordapp.com/attachments/1/20/2.png"
SIGNED_ATTACHMENT_URL = f"{ATTACHMENT_URL}?ex=65d903de&is=65c68ede&hm=sample"

DOCS = [
    {
        "_id": 30,
        "image_collection": "femboy",
        "url": "https://cdn.example/3.png",
        "metadata": {"ig": "https://ig.example/3"},
    },
    {
        "_id": 10,
        "image_collection": "femboy",
        "url": "https://cdn.example/1.png",
        "metadata": {"fb": "https://fb.example/1"},
    },
    {
        "_id": 2,
        "image_collection": "cat",
        "url": "https://cdn.example/cat.png",
        "metadata": {"x": "https://x.example/cat"},
    },
    {
        "_id": 20,
        "image_collection": "femboy",
        "url": SIGNED_ATTACHMENT_URL,
        "metadata": {
            "fb": "https://fb.example/2",
            "ig": "  ",
            "x": "https://x.example/2",
            "extra": "ignore me",
        },
    },
]


def matches(document: dict, query: dict) -> bool:
    return all(document.get(key) == expected for key, expected in query.items())


class FakeCursor:
    def __init__(self, docs: list[dict]) -> None:
        self.docs = list(docs)

    def sort(self, key: str, direction: int) -> "FakeCursor":
        self.docs.sort(key=lambda document: document[key], reverse=direction < 0)
        return self

    def skip(self, count: int) -> "FakeCursor":
        self.docs = self.docs[count:]
        return self

    def limit(self, count: int) -> "FakeCursor":
        self.docs = self.docs[:count]
        return self

    def __iter__(self):
        return iter(self.docs)


class FakeImages:
    def __init__(self, docs: list[dict]) -> None:
        self.docs = [dict(document) for document in docs]

    def count_documents(self, query: dict) -> int:
        return sum(1 for document in self.docs if matches(document, query))

    def find(self, query: dict) -> FakeCursor:
        return FakeCursor(
            [document for document in self.docs if matches(document, query)]
        )

    def delete_one(self, query: dict) -> SimpleNamespace:
        deleted = 0
        kept = []
        for document in self.docs:
            if deleted == 0 and matches(document, query):
                deleted += 1
                continue
            kept.append(document)
        self.docs = kept
        return SimpleNamespace(deleted_count=deleted)


class BrokenImages:
    def count_documents(self, query: dict) -> int:
        raise PyMongoError("down")


def make_interaction(
    user_id: int = 42,
    *,
    manage_messages: bool = True,
    done: bool = False,
) -> SimpleNamespace:
    acknowledged = {"done": done}

    async def acknowledge(*args, **kwargs):
        acknowledged["done"] = True

    return SimpleNamespace(
        user=SimpleNamespace(
            id=user_id,
            guild_permissions=SimpleNamespace(manage_messages=manage_messages),
        ),
        response=SimpleNamespace(
            send_message=AsyncMock(side_effect=acknowledge),
            edit_message=AsyncMock(side_effect=acknowledge),
            is_done=lambda: acknowledged["done"],
        ),
        edit_original_response=AsyncMock(),
        followup=SimpleNamespace(send=AsyncMock()),
    )


def http_error() -> discord.HTTPException:
    response = SimpleNamespace(status=500, reason="Server error")
    return discord.HTTPException(response, "Temporary failure")


def button_labels(view: discord.ui.View) -> list[str]:
    return [child.label for child in view.children]


def edited_embed(interaction: SimpleNamespace) -> discord.Embed:
    return interaction.response.edit_message.await_args.kwargs["embed"]


class TestFemboyHelpers(unittest.TestCase):
    def test_manage_messages_uses_guild_permissions(self) -> None:
        allowed = SimpleNamespace(guild_permissions=SimpleNamespace(manage_messages=True))
        denied = SimpleNamespace(guild_permissions=SimpleNamespace(manage_messages=False))

        self.assertTrue(has_manage_messages(allowed))
        self.assertFalse(has_manage_messages(denied))
        self.assertFalse(has_manage_messages(SimpleNamespace()))

    def test_metadata_and_page_helpers(self) -> None:
        self.assertIsNone(metadata_field_value("  "))
        self.assertEqual(metadata_field_value("x" * 1024), "x" * 1024)
        self.assertEqual(metadata_field_value("x" * 1025), "x" * 1021 + "...")
        self.assertIsNone(clamp_index(0, 0))
        self.assertEqual(clamp_index(-4, 3), 0)
        self.assertEqual(clamp_index(8, 3), 2)

    def test_embed_keeps_known_socials_and_list_position(self) -> None:
        image = DOCS[3]
        embed = build_femboy_embed(image, index=1, total=3)

        self.assertEqual(embed.title, "Thông tin thêm về femboy này")
        self.assertEqual(
            [field.name for field in embed.fields],
            ["📘 Facebook", "❌ X"],
        )
        self.assertEqual(embed.fields[0].value, "https://fb.example/2")
        self.assertEqual(embed.image.url, ATTACHMENT_URL)
        self.assertIn("Ảnh 2/3", embed.footer.text or "")
        self.assertEqual(embed.color.value, 0xFF69B4)

        self.assertEqual(build_femboy_embed({"metadata": "nope"}).fields, [])

    def test_embed_preserves_query_parameters_for_external_images(self) -> None:
        url = "https://cdn.example/a.png?width=400&token=sample"
        embed = build_femboy_embed({"url": f" {url} "})
        self.assertEqual(embed.image.url, url)

    def test_embed_can_use_a_saved_discord_proxy_url(self) -> None:
        proxy_url = SIGNED_ATTACHMENT_URL.replace("cdn.discordapp.com", "media.discordapp.net")
        embed = build_femboy_embed({"url": "", "proxy_url": proxy_url})
        self.assertEqual(embed.image.url, ATTACHMENT_URL)

    def test_missing_image_url_keeps_the_confirmation_description(self) -> None:
        embed = build_femboy_embed({"url": "not a URL"}, description="Xác nhận xóa")
        self.assertIsNone(embed.image.url)
        self.assertEqual(embed.description, f"Xác nhận xóa\n{NO_URL_MESSAGE}")


class TestFemboyCommands(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.images = FakeImages(DOCS)
        self.bot = commands.Bot(command_prefix="!tf ", intents=discord.Intents.none())
        await self.bot.__aenter__()
        self.addAsyncCleanup(self.bot.close)
        self.bot._connection.user = SimpleNamespace(id=999)
        self.bot.db = {"images": self.images}
        await self.bot.load_extension("cogs.cotd.random_femboy")
        self.cog = self.bot.get_cog("RandomFemboyCog")

    async def invoke(
        self, command: str, *, manage_messages: bool = True, in_guild: bool = True
    ) -> commands.Context:
        message = SimpleNamespace(
            content=f"!tf random_femboy {command}".rstrip(),
            author=SimpleNamespace(
                id=42,
                guild_permissions=discord.Permissions(manage_messages=manage_messages),
            ),
            guild=SimpleNamespace(id=123) if in_guild else None,
            attachments=[],
            _state=self.bot._connection,
        )
        ctx = await self.bot.get_context(message)
        self.assertTrue(ctx.valid)
        ctx.send = AsyncMock(return_value=SimpleNamespace(edit=AsyncMock()))
        await self.bot.invoke(ctx)
        ctx.send.assert_awaited_once()
        return ctx

    async def open_delete(self) -> FemboyDeleteView:
        ctx = await self.invoke("delete 2")
        return ctx.send.await_args.kwargs["view"]

    async def test_random_command_sends_image_and_metadata_without_buttons(self) -> None:
        with patch("cogs.cotd.random_femboy.random.randint", return_value=1):
            ctx = await self.invoke("", manage_messages=False, in_guild=False)

        sent = ctx.send.await_args
        self.assertEqual(sent.args, ())
        embed = sent.kwargs["embed"]
        self.assertEqual(embed.image.url, ATTACHMENT_URL)
        self.assertEqual([field.name for field in embed.fields], ["📘 Facebook", "❌ X"])
        self.assertIsNone(embed.footer.text)
        self.assertNotIn("view", sent.kwargs)

    async def test_list_starts_at_first_image_and_pages_in_saved_order(self) -> None:
        ctx = await self.invoke("list")
        sent = ctx.send.await_args
        view = sent.kwargs["view"]
        self.assertEqual(sent.kwargs["embed"].image.url, "https://cdn.example/1.png")
        self.assertIn("Ảnh 1/3", sent.kwargs["embed"].footer.text)
        self.assertEqual(button_labels(view), ["Trước", "Sau", "Xóa"])
        self.assertTrue(view.prev_button.disabled)
        self.assertFalse(view.next_button.disabled)

        interaction = make_interaction()
        await view.next_button.callback(interaction)
        self.assertIsNone(interaction.response.edit_message.await_args.kwargs["content"])
        self.assertEqual(edited_embed(interaction).image.url, ATTACHMENT_URL)
        self.assertIn("Ảnh 2/3", edited_embed(interaction).footer.text)
        self.assertFalse(view.prev_button.disabled)
        self.assertFalse(view.next_button.disabled)

        await view.next_button.callback(make_interaction())
        self.assertEqual(view.index, 2)
        self.assertTrue(view.next_button.disabled)

        await view.prev_button.callback(make_interaction())
        await view.prev_button.callback(make_interaction())
        self.assertEqual(view.index, 0)
        self.assertTrue(view.prev_button.disabled)

    async def test_list_requires_manage_messages_in_a_server(self) -> None:
        with patch.object(self.cog.catalog, "count") as count:
            denied = await self.invoke("list", manage_messages=False)
            dm = await self.invoke("list", in_guild=False)
        for ctx in (denied, dm):
            self.assertEqual(ctx.send.await_args.args, (LIST_DENIED,))
            self.assertNotIn("view", ctx.send.await_args.kwargs)
        count.assert_not_called()

    async def test_paging_rechecks_manage_messages(self) -> None:
        ctx = await self.invoke("list")
        view = ctx.send.await_args.kwargs["view"]
        denied = make_interaction(manage_messages=False)
        with patch.object(self.cog.catalog, "count") as count:
            await view.next_button.callback(denied)

        self.assertEqual(denied.response.send_message.await_args.args, (LIST_DENIED,))
        denied.response.edit_message.assert_not_awaited()
        count.assert_not_called()

    async def test_list_delete_targets_the_displayed_image_after_its_number_changes(self) -> None:
        ctx = await self.invoke("list")
        browser = ctx.send.await_args.kwargs["view"]
        await browser.next_button.callback(make_interaction())
        self.images.docs = [doc for doc in self.images.docs if doc["_id"] != 10]

        requested = make_interaction()
        await browser.delete_button.callback(requested)
        preview = requested.response.edit_message.await_args.kwargs
        confirmation = preview["view"]
        self.assertEqual(preview["embed"].image.url, ATTACHMENT_URL)
        self.assertEqual(button_labels(confirmation), ["Xác nhận xóa", "Hủy"])
        self.assertEqual([doc["_id"] for doc in self.images.docs], [30, 2, 20])
        self.assertNotIn(browser, self.cog._views)

        confirmed = make_interaction()
        await confirmation.confirm_button.callback(confirmed)
        restored = confirmed.response.edit_message.await_args.kwargs
        self.assertEqual([doc["_id"] for doc in self.images.docs], [30, 2])
        self.assertIn(DELETED_NOTICE, restored["embed"].description)
        self.assertIn("Ảnh 1/1", restored["embed"].footer.text)
        self.assertEqual(restored["embed"].image.url, "https://cdn.example/3.png")
        self.assertEqual(button_labels(restored["view"]), ["Trước", "Sau", "Xóa"])
        self.assertIs(restored["view"].message, browser.message)
        self.assertNotIn(confirmation, self.cog._views)
        self.assertIn(restored["view"], self.cog._views)

    async def test_cancel_delete_from_list_restores_the_page(self) -> None:
        ctx = await self.invoke("list")
        browser = ctx.send.await_args.kwargs["view"]
        await browser.next_button.callback(make_interaction())
        requested = make_interaction()
        await browser.delete_button.callback(requested)
        confirmation = requested.response.edit_message.await_args.kwargs["view"]

        cancelled = make_interaction()
        await confirmation.cancel_button.callback(cancelled)
        restored = cancelled.response.edit_message.await_args.kwargs
        self.assertEqual(restored["embed"].image.url, ATTACHMENT_URL)
        self.assertIn("Ảnh 2/3", restored["embed"].footer.text)
        self.assertEqual(self.images.docs, DOCS)

    async def test_deleting_the_last_list_image_closes_the_browser(self) -> None:
        self.images.docs = [doc for doc in self.images.docs if doc["_id"] in (2, 10)]
        ctx = await self.invoke("list")
        browser = ctx.send.await_args.kwargs["view"]
        requested = make_interaction()
        await browser.delete_button.callback(requested)
        confirmation = requested.response.edit_message.await_args.kwargs["view"]

        confirmed = make_interaction()
        await confirmation.confirm_button.callback(confirmed)
        edited = confirmed.response.edit_message.await_args.kwargs
        self.assertEqual(edited["content"], f"{DELETED_NOTICE}\n{EMPTY_MESSAGE}")
        self.assertIsNone(edited["view"])
        self.assertEqual([doc["_id"] for doc in self.images.docs], [2])
        self.assertEqual(self.cog._views, set())

    async def test_list_delete_rechecks_manage_messages(self) -> None:
        ctx = await self.invoke("list")
        browser = ctx.send.await_args.kwargs["view"]
        denied = make_interaction(manage_messages=False)
        await browser.delete_button.callback(denied)
        self.assertEqual(denied.response.send_message.await_args.args, (DELETE_DENIED,))
        denied.response.edit_message.assert_not_awaited()

        requested = make_interaction()
        await browser.delete_button.callback(requested)
        confirmation = requested.response.edit_message.await_args.kwargs["view"]
        denied = make_interaction(manage_messages=False)
        await confirmation.confirm_button.callback(denied)
        self.assertEqual(denied.response.send_message.await_args.args, (DELETE_DENIED,))
        self.assertEqual(self.images.docs, DOCS)

    async def test_list_delete_reports_success_when_restoring_the_message_fails(self) -> None:
        ctx = await self.invoke("list")
        browser = ctx.send.await_args.kwargs["view"]
        requested = make_interaction()
        await browser.delete_button.callback(requested)
        confirmation = requested.response.edit_message.await_args.kwargs["view"]

        confirmed = make_interaction()
        confirmed.response.edit_message.side_effect = http_error()
        await confirmation.confirm_button.callback(confirmed)
        notice = confirmed.response.send_message.await_args.args[0]
        self.assertIn(DELETED_NOTICE, notice)
        self.assertIn(UPDATE_ERROR, notice)
        self.assertTrue(confirmation.is_finished())
        self.assertEqual([doc["_id"] for doc in self.images.docs], [30, 2, 20])
        self.assertEqual(self.cog._views, set())

    async def test_empty_collection_and_database_errors(self) -> None:
        self.images.docs.clear()
        for command in ("", "list"):
            ctx = await self.invoke(command)
            ctx.send.assert_awaited_once_with(EMPTY_MESSAGE)

        self.cog.catalog.collection = BrokenImages()
        for command in ("", "list", "delete 1"):
            ctx = await self.invoke(command)
            ctx.send.assert_awaited_once_with(DB_ERROR)

    async def test_list_refresh_handles_empty_collection(self) -> None:
        ctx = await self.invoke("list")
        view = ctx.send.await_args.kwargs["view"]
        self.images.docs.clear()
        interaction = make_interaction()
        await view.next_button.callback(interaction)

        edited = interaction.response.edit_message.await_args.kwargs
        self.assertEqual(edited["content"], EMPTY_MESSAGE)
        self.assertIsNone(edited["view"])
        self.assertNotIn(view, self.cog._views)

    async def test_panels_reject_strangers_and_close_on_timeout_or_unload(self) -> None:
        ctx = await self.invoke("list")
        view = ctx.send.await_args.kwargs["view"]
        confirmation = await self.open_delete()
        for panel in (view, confirmation):
            stranger = make_interaction(99)
            self.assertFalse(await panel.interaction_check(stranger))
            stranger.response.send_message.assert_awaited_once()

        await view.on_timeout()
        self.assertTrue(all(child.disabled for child in view.children))
        view.message.edit.assert_awaited_once()
        self.assertNotIn(view, self.cog._views)
        expired = make_interaction()
        self.assertFalse(await view.interaction_check(expired))
        self.assertIn(
            "!tf random_femboy list", expired.response.send_message.await_args.args[0]
        )

        confirmation.message.edit.side_effect = http_error()
        await self.bot.unload_extension("cogs.cotd.random_femboy")
        self.assertTrue(confirmation.is_finished())
        self.assertTrue(all(child.disabled for child in confirmation.children))
        confirmation.message.edit.assert_awaited_once()
        self.assertEqual(self.cog._views, set())

    async def test_busy_click_and_failed_message_edit_do_not_advance_the_list(self) -> None:
        ctx = await self.invoke("list")
        view = ctx.send.await_args.kwargs["view"]
        view._busy = True
        interaction = make_interaction()
        await view.next_button.callback(interaction)
        self.assertEqual(interaction.response.send_message.await_args.args[0], BUSY_MESSAGE)
        interaction.response.edit_message.assert_not_awaited()
        self.assertEqual(view.index, 0)

        view._busy = False
        failing = make_interaction()
        failing.response.edit_message.side_effect = http_error()
        await view.next_button.callback(failing)
        self.assertEqual(failing.response.send_message.await_args.args[0], UPDATE_ERROR)
        self.assertEqual(view.index, 0)
        self.assertTrue(view.prev_button.disabled)

        done = make_interaction(done=True)
        await view.next_button.callback(done)
        done.edit_original_response.assert_awaited_once()
        self.assertEqual(view.index, 1)

    async def test_delete_checks_permissions_and_input_before_reading_database(self) -> None:
        with patch.object(self.cog.catalog, "count") as count:
            denied = await self.invoke("delete 2", manage_messages=False)
            self.assertEqual(denied.send.await_args.args, (DELETE_DENIED,))
            dm = await self.invoke("delete 2", in_guild=False)
            self.assertIn("server", dm.send.await_args.args[0])

            for invalid in ("delete", "delete abc", "delete 0", "delete -1", "delete 1 2"):
                with self.subTest(invalid=invalid):
                    ctx = await self.invoke(invalid)
                    self.assertIn("!tf random_femboy delete", ctx.send.await_args.args[0])
                    self.assertNotIn("view", ctx.send.await_args.kwargs)
            count.assert_not_called()

    async def test_delete_rejects_out_of_range_numbers(self) -> None:
        for number in (4, 10 ** 30):
            with self.subTest(number=number):
                ctx = await self.invoke(f"delete {number}")
                self.assertIn("!tf random_femboy list", ctx.send.await_args.args[0])
                self.assertNotIn("view", ctx.send.await_args.kwargs)
        self.assertEqual(self.images.docs, DOCS)

    async def test_delete_previews_the_numbered_image_and_cancels_without_mutation(self) -> None:
        ctx = await self.invoke("delete 2")
        sent = ctx.send.await_args
        view = sent.kwargs["view"]
        self.assertEqual(sent.kwargs["embed"].image.url, ATTACHMENT_URL)
        self.assertEqual(sent.kwargs["embed"].title, "Xóa ảnh số 2?")
        self.assertEqual(sent.kwargs["embed"].color.value, 0xE74C3C)
        self.assertEqual(button_labels(view), ["Xác nhận xóa", "Hủy"])
        self.assertEqual(self.images.docs, DOCS)

        cancelled = make_interaction()
        await view.cancel_button.callback(cancelled)
        self.assertEqual(
            cancelled.response.edit_message.await_args.kwargs["content"], CANCELLED_NOTICE
        )
        stale = make_interaction()
        await view.confirm_button.callback(stale)
        self.assertEqual(stale.response.send_message.await_args.args, (STALE_ACTION,))
        self.assertEqual(self.images.docs, DOCS)

    async def test_delete_keeps_the_previewed_target_when_numbers_change(self) -> None:
        view = await self.open_delete()
        self.images.docs = [doc for doc in self.images.docs if doc["_id"] != 10]

        confirmed = make_interaction()
        await view.confirm_button.callback(confirmed)
        edited = confirmed.response.edit_message.await_args.kwargs
        self.assertEqual(edited["content"], DELETED_NOTICE)
        self.assertIsNone(edited["view"])
        self.assertEqual([doc["_id"] for doc in self.images.docs], [30, 2])
        self.assertNotIn(view, self.cog._views)

        repeated = make_interaction()
        await view.confirm_button.callback(repeated)
        self.assertEqual(repeated.response.send_message.await_args.args, (STALE_ACTION,))
        self.assertEqual([doc["_id"] for doc in self.images.docs], [30, 2])

    async def test_confirmation_rechecks_manage_messages(self) -> None:
        view = await self.open_delete()
        denied = make_interaction(manage_messages=False)
        await view.confirm_button.callback(denied)
        self.assertEqual(denied.response.send_message.await_args.args, (DELETE_DENIED,))
        self.assertEqual(self.images.docs, DOCS)
        self.assertFalse(view.is_finished())

    async def test_confirming_an_already_deleted_image_leaves_its_neighbor(self) -> None:
        view = await self.open_delete()
        self.images.docs = [doc for doc in self.images.docs if doc["_id"] != 20]

        confirmed = make_interaction()
        await view.confirm_button.callback(confirmed)
        self.assertEqual(
            confirmed.response.edit_message.await_args.kwargs["content"], ALREADY_GONE_NOTICE
        )
        self.assertEqual([doc["_id"] for doc in self.images.docs], [30, 10, 2])

    async def test_database_error_during_confirmation_allows_a_retry(self) -> None:
        view = await self.open_delete()
        with patch.object(self.cog.catalog, "delete", side_effect=PyMongoError("down")):
            failed = make_interaction()
            await view.confirm_button.callback(failed)
        self.assertEqual(failed.response.send_message.await_args.args, (DB_ERROR,))
        self.assertEqual(self.images.docs, DOCS)
        self.assertFalse(view.is_finished())

        confirmed = make_interaction()
        await view.confirm_button.callback(confirmed)
        self.assertEqual(
            confirmed.response.edit_message.await_args.kwargs["content"], DELETED_NOTICE
        )
        self.assertEqual([doc["_id"] for doc in self.images.docs], [30, 10, 2])
