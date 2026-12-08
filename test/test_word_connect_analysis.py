import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from cogs.minigames.word_connect.word_connect import WordConnectCommandCog
from test_word_game_rewards import (
    make_word_game,
    make_word_game_command_context,
    make_word_game_message,
)


class TestWordConnectAnalysis(unittest.IsolatedAsyncioTestCase):
    def make_position(self, history, continuations=(), *, channel_id=7, move_id=99,
                      dictionary=None):
        fixture = make_word_game("word_connect", add_cleanup=self.addCleanup)
        fixture.bot.WORD_CONNECT_WORDS = (
            [*history, *continuations] if dictionary is None else dictionary
        )
        fixture.context.record.update(
            current_word=history[-1], used_words=history,
            last_player_id=13 if len(history) > 1 else None,
            last_valid_message_id=move_id,
        )
        cog = WordConnectCommandCog(fixture.bot)
        command = make_word_game_message(
            fixture, content="!tf noitu analyze", channel_id=channel_id,
        )
        ctx = make_word_game_command_context(command)
        move = make_word_game_message(fixture, content=history[-1], message_id=move_id)
        ctx.channel.fetch_message = AsyncMock(return_value=move)
        return cog, ctx, move

    async def assert_rating(self, expected, history, continuations):
        cog, ctx, move = self.make_position(history, continuations)

        await cog.wordconnect_analyze.callback(cog, ctx)

        ctx.send.assert_awaited_once()
        self.assertIn(history[-1], ctx.send.await_args.args[0])
        ctx.channel.fetch_message.assert_awaited_once_with(move.id)
        move.add_reaction.assert_awaited_once_with(cog.rate_icon[expected])
        ctx.message.add_reaction.assert_not_awaited()
        self.assertEqual(cog.used_words, history)
        self.assertEqual(cog.current_word, history[-1])

    async def test_forced_move_excludes_used_words_and_nearby_syllables(self):
        # Only lá cây was legal. It allows an immediate win by cây cỏ.
        await self.assert_rating(
            "forced",
            ["lá sen", "sen vàng", "vàng hoa", "hoa lá", "lá cây"],
            ["lát hoa", "cây cỏ"],
        )

    async def test_one_opponent_reply_wins_when_its_only_continuation_was_used(self):
        await self.assert_rating(
            "blunder",
            ["sen vàng", "vàng hoa", "hoa lá"],
            ["hoa sen", "lá cây", "cây cỏ", "lá sen"],
        )

    async def test_opponent_cannot_reuse_a_self_loop_as_its_own_continuation(self):
        await self.assert_rating(
            "blunder", ["khó gần", "gần xa"], ["gần gũi", "xa xa"],
        )

    async def test_passing_up_an_immediate_win_takes_precedence_over_a_winning_counter(self):
        # Hoa hồng would have ended the round before the opponent could reply.
        await self.assert_rating(
            "miss", ["bông hoa", "hoa lá"], ["hoa hồng", "lá sen", "sen vàng"],
        )

    async def test_brilliant_move_has_a_winning_counter_to_every_reply(self):
        # Cây xanh allows play to continue, but cây cỏ wins against lá cây.
        await self.assert_rating(
            "brilliant",
            ["bông hoa", "hoa lá"],
            ["hoa sen", "lá cây", "cây xanh", "xanh xao", "cây cỏ", "lá sen", "sen vàng"],
        )

    async def test_winning_counter_cannot_replay_the_opponents_hypothetical_word(self):
        # Cây cỏ ends the line because the opponent just used cỏ cây.
        await self.assert_rating(
            "brilliant",
            ["cánh đồng", "đồng cỏ"],
            ["đồng tiền", "tiền lẻ", "cỏ cây", "cây cỏ"],
        )

    async def test_unplayed_self_loop_would_have_allowed_the_actual_move_as_a_reply(self):
        # Gần gần was no missed win because the opponent could have played gần xa.
        await self.assert_rating(
            "brilliant", ["khó gần", "gần xa"], ["gần gần", "xa hoa", "hoa lá"],
        )

    async def test_great_move_is_the_only_choice_avoiding_an_immediate_opponent_win(self):
        # Sen vàng and cúc bấm can finish the opponent's turn after the alternatives.
        await self.assert_rating(
            "great",
            ["bông hoa", "hoa lá"],
            ["hoa sen", "sen vàng", "hoa cúc", "cúc bấm", "lá cây", "cây cỏ", "cỏ lau"],
        )

    async def test_one_safe_opponent_reply_prevents_a_brilliant_rating(self):
        # Lá sen allows a winning counter, while lá cây keeps the chain alive.
        await self.assert_rating(
            "good",
            ["bông hoa", "hoa lá"],
            ["hoa cúc", "cúc hoa", "hoa hồng", "hồng hào",
             "lá sen", "sen vàng", "lá cây", "cây cỏ", "cỏ lau"],
        )

    async def test_the_actual_move_can_counter_a_reply_after_an_alternative_choice(self):
        # After hoa cúc, cúc hoa would allow hoa lá. Both original choices are safe.
        await self.assert_rating(
            "good", ["bông hoa", "hoa lá"],
            ["hoa cúc", "cúc hoa", "lá cây", "cây cỏ", "cỏ lau"],
        )

    async def test_round_starter_has_no_move_to_rate(self):
        cog, ctx, move = self.make_position(["bông hoa"], ["hoa lá"], move_id=None)

        await cog.wordconnect_analyze.callback(cog, ctx)

        ctx.send.assert_awaited_once()
        self.assertIn("chưa có nước đi", ctx.send.await_args.args[0].lower())
        ctx.channel.fetch_message.assert_not_awaited()
        move.add_reaction.assert_not_awaited()
        ctx.message.add_reaction.assert_not_awaited()

    async def test_restored_move_missing_from_the_dictionary_is_reported(self):
        cog, ctx, move = self.make_position(
            ["bông hoa", "hoa lá"], dictionary=["bông hoa", "hoa sen", "lá cây"],
        )

        await cog.wordconnect_analyze.callback(cog, ctx)

        ctx.send.assert_awaited_once()
        self.assertIn("không có trong từ điển", ctx.send.await_args.args[0].lower())
        ctx.channel.fetch_message.assert_not_awaited()
        move.add_reaction.assert_not_awaited()
        ctx.message.add_reaction.assert_not_awaited()

    async def test_restored_move_without_unused_continuations_is_reported(self):
        cog, ctx, move = self.make_position(["cỏ cây", "cây cỏ"])

        await cog.wordconnect_analyze.callback(cog, ctx)

        ctx.send.assert_awaited_once()
        self.assertIn("không có từ nào", ctx.send.await_args.args[0].lower())
        ctx.channel.fetch_message.assert_not_awaited()
        move.add_reaction.assert_not_awaited()
        ctx.message.add_reaction.assert_not_awaited()

    async def test_analyze_is_silent_outside_a_game_channel(self):
        cog, ctx, _ = self.make_position(["bông hoa", "hoa lá"], ["lá sen"], channel_id=8)

        await cog.wordconnect_analyze.callback(cog, ctx)

        ctx.send.assert_not_awaited()
        ctx.channel.fetch_message.assert_not_awaited()

    async def test_rating_is_sent_if_last_move_message_is_unavailable(self):
        cog, ctx, move = self.make_position(["bông hoa", "hoa lá"], ["lá sen"])
        ctx.channel.fetch_message.side_effect = discord.NotFound(
            SimpleNamespace(status=404, reason="Not Found"), "deleted",
        )

        await cog.wordconnect_analyze.callback(cog, ctx)

        ctx.send.assert_awaited_once()
        move.add_reaction.assert_not_awaited()
        ctx.message.add_reaction.assert_not_awaited()

    async def test_saved_move_without_a_message_id_still_gets_the_analysis(self):
        history = ["bông hoa", "hoa lá"]
        cog, ctx, _ = self.make_position(history, ["lá sen"], move_id=None)
        saved_cog, saved_ctx, _ = self.make_position(history, ["lá sen"])

        await cog.wordconnect_analyze.callback(cog, ctx)
        await saved_cog.wordconnect_analyze.callback(saved_cog, saved_ctx)

        ctx.send.assert_awaited_once()
        self.assertEqual(ctx.send.await_args, saved_ctx.send.await_args)
        ctx.channel.fetch_message.assert_not_awaited()
        ctx.message.add_reaction.assert_not_awaited()

    async def test_rating_is_sent_if_adding_the_reaction_is_forbidden(self):
        cog, ctx, move = self.make_position(["bông hoa", "hoa lá"], ["lá sen"])
        move.add_reaction.side_effect = discord.Forbidden(
            SimpleNamespace(status=403, reason="Forbidden"), "missing permissions",
        )

        await cog.wordconnect_analyze.callback(cog, ctx)

        ctx.send.assert_awaited_once()
        move.add_reaction.assert_awaited_once_with(cog.rate_icon["forced"])
        ctx.message.add_reaction.assert_not_awaited()
