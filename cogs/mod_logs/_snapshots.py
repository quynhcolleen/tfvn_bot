"""Read the values Discord.py caches before its Gateway parsers mutate them."""

from datetime import datetime
from typing import Any

import discord


def _fields(entity: Any, names: str, **aliases: str) -> dict[str, Any]:
    fields = {name: name for name in names.split()} | aliases
    result = {}
    for name, attribute in fields.items():
        if not hasattr(entity, attribute):
            continue
        value = getattr(entity, attribute)
        result[name] = value.isoformat() if isinstance(value, datetime) else getattr(
            value, "value", value,
        )
    return result


def _id_string(value: int | None) -> str | None:
    return str(value) if value is not None else None


def _channel(channel: discord.abc.GuildChannel) -> dict[str, Any]:
    snapshot = _fields(
        channel, "name type topic position nsfw bitrate user_limit default_auto_archive_duration",
        rate_limit_per_user="slowmode_delay",
        default_thread_rate_limit_per_user="default_thread_slowmode_delay",
    )
    snapshot["parent_id"] = _id_string(channel.category_id)
    snapshot["permission_overwrites"] = [
        {"id": str(item.id), "type": item.type, "allow": str(item.allow), "deny": str(item.deny)}
        for item in channel._overwrites
    ]
    return snapshot


def _thread(thread: discord.Thread) -> dict[str, Any]:
    snapshot = _fields(
        thread, "name type flags member_count message_count", rate_limit_per_user="slowmode_delay",
    )
    snapshot["parent_id"] = str(thread.parent_id)
    snapshot["thread_metadata"] = _fields(
        thread, "archived locked invitable auto_archive_duration archive_timestamp",
        create_timestamp="created_at",
    )
    return snapshot


def _role(role: discord.Role) -> dict[str, Any]:
    snapshot = _fields(role, "name position hoist mentionable flags", color="colour")
    snapshot["permissions"] = str(role.permissions.value)
    snapshot["colors"] = _fields(
        role, "", primary_color="colour", secondary_color="secondary_colour",
        tertiary_color="tertiary_colour",
    )
    return snapshot


def _member(member: discord.Member) -> dict[str, Any]:
    snapshot = _fields(
        member, "nick pending premium_since flags", communication_disabled_until="timed_out_until",
    )
    snapshot["roles"] = [str(role_id) for role_id in member._roles]
    snapshot["user"] = _fields(member, "global_name", username="name")
    snapshot["avatar"] = member.guild_avatar.key if member.guild_avatar else None
    snapshot["banner"] = member.guild_banner.key if member.guild_banner else None
    return snapshot


def _presence(member: discord.Member) -> dict[str, Any]:
    return {
        "status": str(member.status),
        "activities": [activity.to_dict() for activity in member.activities],
        "client_status": {
            key: value for key, value in _fields(member.client_status, "desktop mobile web").items()
            if value is not None
        },
    }


def _sound(sound: discord.SoundboardSound) -> dict[str, Any]:
    emoji = sound.emoji
    return {
        "sound_id": str(sound.id), "name": sound.name, "volume": sound.volume,
        "available": sound.available, "emoji_id": _id_string(getattr(emoji, "id", None)),
        "emoji_name": getattr(emoji, "name", emoji),
    }


def _scheduled_event(event: discord.ScheduledEvent) -> dict[str, Any]:
    snapshot = _fields(
        event, "name description status privacy_level entity_type user_count",
        scheduled_start_time="start_time", scheduled_end_time="end_time",
    )
    snapshot["channel_id"] = _id_string(event.channel_id)
    snapshot["entity_metadata"] = {"location": event.location} if event.location else None
    return snapshot


def cached_before(
    guild: discord.Guild | None,
    event_name: str,
    ids: dict[str, int],
    data: dict[str, Any],
    message: discord.Message | None,
) -> dict[str, Any]:
    if message is not None:
        snapshot = _fields(message, "content pinned flags", edited_timestamp="edited_at")
        if "attachments" in data:
            snapshot["attachments"] = [attachment.to_dict() for attachment in message.attachments]
        if "embeds" in data:
            snapshot["embeds"] = [embed.to_dict() for embed in message.embeds]
        return snapshot
    if guild is None:
        return {}

    if event_name in {"CHANNEL_UPDATE", "CHANNEL_DELETE"}:
        channel = guild.get_channel(ids.get("channel_id", 0))
        return _channel(channel) if channel is not None else {}
    if event_name in {"THREAD_UPDATE", "THREAD_DELETE", "THREAD_MEMBERS_UPDATE"}:
        thread = guild.get_thread(ids.get("thread_id", 0))
        return _thread(thread) if thread is not None else {}
    if event_name in {"GUILD_ROLE_UPDATE", "GUILD_ROLE_DELETE"}:
        role = guild.get_role(ids.get("role_id", 0))
        return _role(role) if role is not None else {}
    if event_name in {"GUILD_MEMBER_UPDATE", "GUILD_MEMBER_REMOVE", "PRESENCE_UPDATE"}:
        member = guild.get_member(ids.get("user_id", 0))
        if member is None:
            return {}
        return _presence(member) if event_name == "PRESENCE_UPDATE" else _member(member)
    if event_name == "VOICE_STATE_UPDATE":
        voice = guild._voice_state_for(ids.get("user_id", 0))
        if voice is None:
            return {"channel_id": None}
        snapshot = _fields(
            voice, "deaf mute self_deaf self_mute self_stream self_video suppress",
            request_to_speak_timestamp="requested_to_speak_at",
        )
        snapshot["channel_id"] = _id_string(voice.channel.id if voice.channel else None)
        return snapshot
    if event_name in {"GUILD_SCHEDULED_EVENT_UPDATE", "GUILD_SCHEDULED_EVENT_DELETE"}:
        scheduled = guild.get_scheduled_event(ids.get("guild_scheduled_event_id", 0))
        return _scheduled_event(scheduled) if scheduled is not None else {}
    if event_name in {"STAGE_INSTANCE_UPDATE", "STAGE_INSTANCE_DELETE"}:
        stage = guild.get_stage_instance(ids.get("stage_instance_id", 0))
        return _fields(stage, "topic privacy_level discoverable_disabled")
    if event_name == "GUILD_EMOJIS_UPDATE":
        return {"emojis": [
            _fields(emoji, "name animated available managed require_colons")
            | {"id": str(emoji.id), "roles": [str(role_id) for role_id in emoji._roles]}
            for emoji in guild.emojis
        ]}
    if event_name == "GUILD_STICKERS_UPDATE":
        return {"stickers": [
            _fields(sticker, "name description available type", format_type="format", tags="emoji")
            | {"id": str(sticker.id)}
            for sticker in guild.stickers
        ]}
    if event_name in {"GUILD_SOUNDBOARD_SOUND_UPDATE", "GUILD_SOUNDBOARD_SOUND_DELETE"}:
        sound = guild.get_soundboard_sound(ids.get("sound_id", 0))
        return _sound(sound) if sound is not None else {}
    if event_name in {"GUILD_SOUNDBOARD_SOUNDS_UPDATE", "SOUNDBOARD_SOUNDS"}:
        return {"soundboard_sounds": [_sound(sound) for sound in guild.soundboard_sounds]}
    if event_name == "GUILD_UPDATE":
        return _fields(
            guild, "name description afk_timeout verification_level explicit_content_filter "
            "features preferred_locale premium_progress_bar_enabled nsfw_level mfa_level",
            default_message_notifications="default_notifications",
        ) | {"owner_id": _id_string(guild.owner_id)}
    return {}
