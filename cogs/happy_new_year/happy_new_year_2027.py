import datetime

import discord
from discord.ext import commands


VIETNAM_TIME = datetime.timezone(datetime.timedelta(hours=7))


class HappyNewYear2027CommandCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.start_time = datetime.datetime(2027, 1, 1, tzinfo=VIETNAM_TIME)
        self.end_time = self.start_time + datetime.timedelta(days=1)

    @commands.Cog.listener()
    async def on_message(self, ctx: discord.Message) -> None:
        now = datetime.datetime.now(datetime.timezone.utc)
        if ctx.author == self.bot.user or not self.start_time <= now < self.end_time:
            return

        content = ctx.content.lower()
        if not any(keyword in content for keyword in ("năm mới", "nmvv", "2027", "new year")):
            return

        greetings = self.bot.db["happy_new_year_2027"]
        if greetings.find_one({"user_id": ctx.author.id}):
            return

        await ctx.reply(
            f"Chúc mừng năm mới 2027 {ctx.author.mention}! 🎉🎊\n"
            f"Chúc bạn năm mới giỏi giang hơn nè, giàu sang hơn nè, và ngày càng xinh xắnnn, đáng yêu hếttt phần thiên hạ luôn nha UwU 🥳 \n"
            f"Cảm ơn bạn vì đã ở đây và là một mảnh ghép siêu quan trọng của server, thương bạn nhiều ơi là nhiều luôn óoooo  ❣️ ❣️ ❣️ \n"
            f"Năm mới hy vọng được tương tác với nhau nhiều hơn nhóoooooo 😘"
        )

        greetings.insert_one({"user_id": ctx.author.id, "timestamp": now})


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(HappyNewYear2027CommandCog(bot))
