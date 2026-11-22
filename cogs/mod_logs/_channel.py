import discord

from cogs.operation._setup_helpers import parse_discord_id


def resolve_mod_log_channel(
    guild: discord.Guild, channel_id: int | str | None,
) -> discord.TextChannel | None:
    """Resolve a staff log destination using the guild's current permissions."""
    channel_id = parse_discord_id(channel_id)
    if channel_id is None or guild.unavailable:
        return None
    channel = guild.get_channel(channel_id)
    if not isinstance(channel, discord.TextChannel) or channel.guild.id != guild.id:
        return None
    everyone = guild.default_role
    bot_member = guild.me
    if everyone is None or bot_member is None:
        return None
    if channel.permissions_for(everyone).view_channel:
        return None
    permissions = channel.permissions_for(bot_member)
    if permissions.view_channel and permissions.send_messages and permissions.embed_links:
        return channel
    return None
