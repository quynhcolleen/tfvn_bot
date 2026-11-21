import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
from pymongo.errors import PyMongoError

from cogs.cotd.random_femboy import (
    ALREADY_GONE_NOTICE,
    BUSY_MESSAGE,
    DB_ERROR,
    DELETE_DENIED,
    DELETED_NOTICE,
    EMPTY_MESSAGE,
    MISSING_ID_MESSAGE,
    NEED_LIST_MESSAGE,
    NO_URL_MESSAGE,
    STALE_ACTION,
    UPDATE_ERROR,
    FemboyBrowserView,
    RandomFemboyCog,
    build_femboy_embed,
    clamp_index,
    member_can_delete,
    message_content,
    metadata_field_value,
)


DOCS = [
    {
        "_id": 3,
        "image_collection": "femboy",
        "url": "https://cdn.example/3.png",
        "metadata": {"ig": "https://ig.example/3"},
    },
    {
        "_id": 1,
        "image_collection": "femboy",
        "url": "https://cdn.example/1.png",
        "metadata": {"fb": "https://fb.example/1"},
    },
    {
        "_id": 9,
        "image_collection": "cat",
        "url": "https://cdn.example/cat.png",
        "metadata": {"x": "https://x.example/cat"},
    },
    {
        "_id": 2,
        "image_collection": "femboy",
        "url": "https://cdn.example/2.png",
        "metadata": {
            "fb": "https://fb.example/2",
            "ig": "  ",
            "x": "https://x.example/2",
            "extra": "ignore me",
        },
    },
]


def matches(document: dict, query: dict) -> bool:
    for key, expected in query.items():
        value = document.get(key)
        if isinstance(expected, dict) and "$lt" in expected:
            if value is None or not value < expected["$lt"]:
                return False
        elif value != expected:
            return False
    return True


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


def make_cog(docs: list[dict] | None = None) -> tuple[RandomFemboyCog, FakeImages]:
    images = FakeImages(DOCS if docs is None else docs)
    cog = RandomFemboyCog(SimpleNamespace(db={"images": images}))
    return cog, images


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


def button_labels(view: FemboyBrowserView) -> list[str]:
    return [child.label for child in view.children]


def edited_embed(interaction: SimpleNamespace) -> discord.Embed:
    return interaction.response.edit_message.await_args.kwargs["embed"]


class TestFemboyHelpers(unittest.TestCase):
    def test_delete_permission_reads_manage_messages(self) -> None:
        allowed = SimpleNamespace(guild_permissions=SimpleNamespace(manage_messages=True))
        denied = SimpleNamespace(guild_permissions=SimpleNamespace(manage_messages=False))

        self.assertTrue(member_can_delete(allowed))
        self.assertFalse(member_can_delete(denied))
        self.assertFalse(member_can_delete(SimpleNamespace()))

    def test_metadata_and_page_helpers(self) -> None:
        self.assertIsNone(metadata_field_value("  "))
        self.assertEqual(metadata_field_value("x" * 1024), "x" * 1024)
        self.assertEqual(metadata_field_value("x" * 1025), "x" * 1021 + "...")
        self.assertEqual(message_content({"url": " https://cdn.example/a.png "}), "https://cdn.example/a.png")
        self.assertEqual(message_content({"url": ""}), NO_URL_MESSAGE)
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
        self.assertIn("Ảnh 2/3", embed.footer.text or "")
        self.assertEqual(embed.color.value, 0xFF69B4)

        confirming = build_femboy_embed(image, confirming=True)
        self.assertEqual(confirming.title, "Xóa ảnh này?")
        self.assertIn("Không thể hoàn tác", confirming.description or "")
        self.assertEqual(confirming.color.value, 0xE74C3C)
        self.assertEqual(build_femboy_embed({"metadata": "nope"}).fields, [])


class TestFemboyBrowser(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.cog, self.images = make_cog()
        self.view = FemboyBrowserView(
            self.cog,
            author_id=42,
            prefix="!tf ",
            image=self.images.docs[3],
        )
        self.cog._views.add(self.view)

    async def asyncTearDown(self) -> None:
        for view in list(self.cog._views):
            view.stop()
        self.view.stop()

    async def test_random_command_sends_sorted_image_and_buttons(self) -> None:
        ctx = SimpleNamespace(
            author=SimpleNamespace(id=42),
            prefix="!tf ",
            send=AsyncMock(return_value=SimpleNamespace(edit=AsyncMock())),
        )
        with patch("cogs.cotd.random_femboy.random.randint", return_value=1):
            await self.cog.random_femboy.callback(self.cog, ctx)

        content = ctx.send.await_args.args[0]
        view = ctx.send.await_args.kwargs["view"]
        embed = ctx.send.await_args.kwargs["embed"]
        self.assertEqual(content, "https://cdn.example/2.png")
        self.assertEqual(button_labels(view), ["Trước", "Danh sách", "Sau", "Xóa"])
        self.assertTrue(view.prev_button.disabled)
        self.assertFalse(view.list_button.disabled)
        self.assertTrue(view.next_button.disabled)
        self.assertEqual([field.name for field in embed.fields], ["📘 Facebook", "❌ X"])
        self.assertIn(view, self.cog._views)
        self.assertEqual(view.message, ctx.send.return_value)

    async def test_empty_and_database_failures_stay_off_the_buttons(self) -> None:
        empty_cog, _ = make_cog([])
        ctx = SimpleNamespace(author=SimpleNamespace(id=42), prefix="!tf ", send=AsyncMock())
        await empty_cog.random_femboy.callback(empty_cog, ctx)
        self.assertEqual(ctx.send.await_args.args[0], EMPTY_MESSAGE)
        self.assertNotIn("view", ctx.send.await_args.kwargs)

        broken = RandomFemboyCog(SimpleNamespace(db={"images": BrokenImages()}))
        failed = SimpleNamespace(send=AsyncMock())
        await broken.random_femboy.callback(broken, failed)
        self.assertEqual(failed.send.await_args.args[0], DB_ERROR)

    async def test_list_and_paging_follow_saved_order(self) -> None:
        interaction = make_interaction()
        await self.view.list_button.callback(interaction)

        self.assertEqual(self.view.mode, "list")
        self.assertEqual(self.view.index, 1)
        self.assertEqual(self.view.total, 3)
        self.assertEqual(
            interaction.response.edit_message.await_args.kwargs["content"],
            "https://cdn.example/2.png",
        )
        self.assertIn("Ảnh 2/3", edited_embed(interaction).footer.text or "")
        self.assertFalse(self.view.prev_button.disabled)
        self.assertTrue(self.view.list_button.disabled)
        self.assertFalse(self.view.next_button.disabled)

        await self.view.next_button.callback(make_interaction())
        self.assertEqual(self.view.image["_id"], 3)
        self.assertTrue(self.view.next_button.disabled)

        await self.view.prev_button.callback(make_interaction())
        await self.view.prev_button.callback(make_interaction())
        self.assertEqual(self.view.image["_id"], 1)
        self.assertTrue(self.view.prev_button.disabled)
        self.assertEqual(
            [document["_id"] for document in self.images.docs if document["image_collection"] == "cat"],
            [9],
        )

    async def test_paging_before_list_asks_for_the_list_button(self) -> None:
        interaction = make_interaction()
        await self.view.prev_button.callback(interaction)

        self.assertEqual(self.view.mode, "random")
        interaction.response.send_message.assert_awaited()
        self.assertIn(NEED_LIST_MESSAGE, interaction.response.send_message.await_args.args)

    async def test_stranger_and_expired_panel_are_rejected(self) -> None:
        stranger = make_interaction(99)
        self.assertFalse(await self.view.interaction_check(stranger))
        self.assertIn("random_femboy", stranger.response.send_message.await_args.args[0])

        self.view.stop()
        expired = make_interaction()
        self.assertFalse(await self.view.interaction_check(expired))
        self.assertIn("hết hạn", expired.response.send_message.await_args.args[0])

    async def test_busy_click_does_not_start_another_edit(self) -> None:
        self.view._busy = True
        interaction = make_interaction()
        await self.view.list_button.callback(interaction)

        self.assertEqual(self.view.mode, "random")
        self.assertEqual(interaction.response.send_message.await_args.args[0], BUSY_MESSAGE)
        interaction.response.edit_message.assert_not_awaited()

    async def test_delete_requires_permission_then_confirmation(self) -> None:
        await self.view.show_list(make_interaction())
        denied = make_interaction(manage_messages=False)
        await self.view.delete_button.callback(denied)

        self.assertEqual(denied.response.send_message.await_args.args[0], DELETE_DENIED)
        self.assertEqual(self.view.mode, "list")
        self.assertEqual(len(self.images.docs), 4)

        confirming = make_interaction()
        await self.view.delete_button.callback(confirming)
        self.assertEqual(button_labels(self.view), ["Xác nhận xóa", "Huỷ"])
        self.assertEqual(edited_embed(confirming).title, "Xóa ảnh này?")
        self.assertEqual(len(self.images.docs), 4)

        await self.view.cancel_button.callback(make_interaction())
        self.assertEqual(self.view.mode, "list")
        self.assertEqual(self.view.image["_id"], 2)
        self.assertEqual(len(self.images.docs), 4)

    async def test_confirmed_delete_removes_only_that_femboy_image(self) -> None:
        await self.view.show_list(make_interaction())
        await self.view.ask_delete(make_interaction())
        deleted = make_interaction()
        await self.view.confirm_button.callback(deleted)

        self.assertNotIn(2, [document["_id"] for document in self.images.docs])
        self.assertEqual(self.view.image["_id"], 3)
        self.assertEqual(self.view.index, 1)
        self.assertEqual(self.view.total, 2)
        self.assertEqual(edited_embed(deleted).description, DELETED_NOTICE)
        self.assertEqual(
            [document["_id"] for document in self.images.docs],
            [3, 1, 9],
        )

        await self.view.ask_delete(make_interaction())
        await self.view.confirm_delete(make_interaction())
        self.assertEqual(self.view.image["_id"], 1)

        await self.view.ask_delete(make_interaction())
        finished = make_interaction()
        await self.view.confirm_delete(finished)
        self.assertEqual(
            finished.response.edit_message.await_args.kwargs["content"],
            EMPTY_MESSAGE,
        )
        self.assertIsNone(finished.response.edit_message.await_args.kwargs["view"])
        self.assertEqual([document["_id"] for document in self.images.docs], [9])
        self.assertNotIn(self.view, self.cog._views)

    async def test_confirm_checks_permission_again_and_keeps_a_missing_image(self) -> None:
        await self.view.ask_delete(make_interaction())
        user = SimpleNamespace(
            id=42,
            guild_permissions=SimpleNamespace(manage_messages=False),
        )
        denied = make_interaction()
        denied.user = user
        await self.view.confirm_delete(denied)

        self.assertEqual(denied.response.send_message.await_args.args[0], DELETE_DENIED)
        self.assertIn(2, [document["_id"] for document in self.images.docs])
        self.assertEqual(self.view.mode, "confirm")

        self.view.image = {"url": "https://cdn.example/2.png"}
        missing = make_interaction()
        await self.view.ask_delete(missing)
        self.assertEqual(missing.response.send_message.await_args.args[0], MISSING_ID_MESSAGE)

    async def test_delete_of_an_already_removed_image_shows_a_neighbor(self) -> None:
        await self.view.show_list(make_interaction())
        await self.view.ask_delete(make_interaction())
        self.images.docs = [
            document for document in self.images.docs if document["_id"] != 2
        ]
        interaction = make_interaction()
        await self.view.confirm_delete(interaction)

        self.assertEqual(edited_embed(interaction).description, ALREADY_GONE_NOTICE)
        self.assertEqual(self.view.image["_id"], 3)
        self.assertEqual(self.view.mode, "list")

    async def test_database_error_during_delete_leaves_the_confirm_step(self) -> None:
        await self.view.ask_delete(make_interaction())

        def fail(image_id):
            raise PyMongoError("down")

        self.cog.catalog.delete = fail
        interaction = make_interaction()
        await self.view.confirm_delete(interaction)

        self.assertEqual(interaction.response.send_message.await_args.args[0], DB_ERROR)
        self.assertEqual(self.view.mode, "confirm")
        self.assertIn(2, [document["_id"] for document in self.images.docs])

    async def test_stale_confirm_and_failed_message_edit(self) -> None:
        stale = make_interaction()
        await self.view.confirm_delete(stale)
        self.assertEqual(stale.response.send_message.await_args.args[0], STALE_ACTION)

        failing = make_interaction()
        failing.response.edit_message = AsyncMock(side_effect=http_error())
        await self.view.show_list(failing)
        self.assertEqual(failing.response.send_message.await_args.args[0], UPDATE_ERROR)

        done = make_interaction(done=True)
        await self.view.show_list(done)
        done.edit_original_response.assert_awaited()

    async def test_timeout_and_unload_disable_buttons(self) -> None:
        self.view.message = SimpleNamespace(edit=AsyncMock())
        await self.view.on_timeout()

        self.assertTrue(all(child.disabled for child in self.view.children))
        self.view.message.edit.assert_awaited()
        self.assertNotIn(self.view, self.cog._views)

        replacement = FemboyBrowserView(
            self.cog,
            author_id=42,
            prefix="!tf ",
            image=DOCS[1],
        )
        replacement.message = SimpleNamespace(edit=AsyncMock(side_effect=http_error()))
        self.cog._views.add(replacement)
        await self.cog.cog_unload()

        self.assertEqual(self.cog._views, set())
        self.assertTrue(all(child.disabled for child in replacement.children))
        replacement.message.edit.assert_awaited()
