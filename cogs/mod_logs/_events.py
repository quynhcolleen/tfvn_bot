"""Normalize a Gateway dispatch while its previous cache values are available."""

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import json
from typing import Any

import discord
from discord.state import ConnectionState

from cogs.mod_logs._snapshots import cached_before
from cogs.operation._setup_helpers import parse_discord_id


LOG_EMBED_FOOTER = "TFVN · Nhật ký kiểm duyệt"
AUDIT_EVENT = "GUILD_AUDIT_LOG_ENTRY_CREATE"
_GUILD_EVENTS = {"GUILD_CREATE", "GUILD_UPDATE", "GUILD_DELETE"}
_MESSAGE_EVENTS = {"MESSAGE_CREATE", "MESSAGE_UPDATE", "MESSAGE_DELETE"}
_ID_FIELDS = {
    "application_id", "channel_id", "parent_id", "message_id", "user_id", "role_id",
    "rule_id", "target_id", "guild_scheduled_event_id", "sound_id", "webhook_id",
    "alert_system_message_id", "creator_id", "owner_id", "sku_id", "answer_id", "entity_id",
}
_OBJECT_TYPES = (
    ("CHANNEL_", "channel_id"), ("VOICE_CHANNEL_", "channel_id"),
    ("THREAD_", "thread_id"), ("GUILD_ROLE_", "role_id"),
    ("GUILD_SCHEDULED_EVENT_", "guild_scheduled_event_id"),
    ("STAGE_INSTANCE_", "stage_instance_id"), ("AUTO_MODERATION_RULE_", "rule_id"),
    ("INTEGRATION_", "integration_id"), ("ENTITLEMENT_", "entitlement_id"),
)
# These IDs identify a single occurrence of this event. An update, join, vote, or
# reaction can occur again for the same entity and must use the dispatch sequence.
_OCCURRENCE_IDS = {
    "MESSAGE_CREATE": "message_id",
    "MESSAGE_DELETE": "message_id",
    AUDIT_EVENT: "audit_entry_id",
    "INTERACTION_CREATE": "interaction_id",
    "CHANNEL_CREATE": "channel_id",
    "CHANNEL_DELETE": "channel_id",
    "THREAD_DELETE": "thread_id",
    "GUILD_ROLE_CREATE": "role_id",
    "GUILD_ROLE_DELETE": "role_id",
    "GUILD_SCHEDULED_EVENT_CREATE": "guild_scheduled_event_id",
    "GUILD_SCHEDULED_EVENT_DELETE": "guild_scheduled_event_id",
    "STAGE_INSTANCE_CREATE": "stage_instance_id",
    "STAGE_INSTANCE_DELETE": "stage_instance_id",
    "AUTO_MODERATION_RULE_CREATE": "rule_id",
    "AUTO_MODERATION_RULE_DELETE": "rule_id",
    "AUTO_MODERATION_ACTION_EXECUTION": "alert_system_message_id",
    "GUILD_SOUNDBOARD_SOUND_CREATE": "sound_id",
    "GUILD_SOUNDBOARD_SOUND_DELETE": "sound_id",
    "ENTITLEMENT_CREATE": "entitlement_id",
    "ENTITLEMENT_DELETE": "entitlement_id",
}
_CREDENTIAL_KEYS = {"token", "access_token", "refresh_token", "session_id", "secrets"}


@dataclass(frozen=True)
class ModerationEvent:
    id: str
    guild_id: int
    name: str
    captured_at: datetime
    ids: dict[str, int]
    data: dict[str, Any]
    before: dict[str, Any]

    def document(self, audit: dict[str, Any] | None) -> dict[str, Any]:
        details = {"data": self.data}
        if self.before:
            details["before"] = self.before
        if audit:
            details["audit"] = audit
        return {
            "_id": self.id,
            "guild_id": self.guild_id,
            "event_name": self.name,
            "captured_at": self.captured_at,
            "ids": self.ids,
            "details": details,
        }


def _safe_value(value: Any) -> Any:
    """Copy away from parser-owned data and omit Gateway credentials."""
    if isinstance(value, dict):
        # Audit log changes use key/old_value/new_value records.
        change_key = value.get("key")
        if isinstance(change_key, str) and change_key in _CREDENTIAL_KEYS:
            return {"key": change_key}
        return {key: _safe_value(item) for key, item in value.items() if key not in _CREDENTIAL_KEYS}
    if isinstance(value, (list, tuple)):
        return [_safe_value(item) for item in value]
    return value


def _details(event_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    if event_name == "MESSAGE_DELETE_BULK":
        message_ids = [identifier for value in payload.get("ids", ())
                       if (identifier := parse_discord_id(value)) is not None]
        return {"count": len(message_ids), "message_ids": message_ids}
    if event_name == "GUILD_CREATE":
        # GUILD_CREATE can contain the whole startup cache for a guild.
        keys = ("name", "owner_id", "member_count", "unavailable")
        return {key: payload[key] for key in keys if key in payload}
    if event_name == "INTERACTION_CREATE":
        # Capture command/component usage without duplicating message text or private inputs.
        data = payload.get("data") or {}
        keys = ("id", "name", "type", "custom_id", "component_type", "target_id")
        return {"type": payload.get("type"), "data": {key: data[key] for key in keys if key in data}}
    return _safe_value(payload)


def _event_ids(event_name: str, payload: dict[str, Any]) -> dict[str, int]:
    values = {key: payload[key] for key in _ID_FIELDS.intersection(payload)}
    if event_name in _MESSAGE_EVENTS:
        values["message_id"] = payload.get("id")
        values["author_id"] = (payload.get("author") or {}).get("id")
    else:
        user = payload.get("user") or (payload.get("member") or {}).get("user") or {}
        if "user_id" not in values and isinstance(user, dict):
            values["user_id"] = user.get("id")
        if "id" in payload:
            for prefix, key in _OBJECT_TYPES:
                if event_name.startswith(prefix):
                    values[key] = payload["id"]
                    break

    if event_name == AUDIT_EVENT:
        options = payload.get("options") or {}
        values["audit_entry_id"] = payload.get("id")
        values["moderator_id"] = values.pop("user_id", None)
        values["channel_id"] = options.get("channel_id")
        values["message_id"] = options.get("message_id")
    elif event_name.startswith("GUILD_ROLE_") and "role" in payload:
        values["role_id"] = payload["role"].get("id")
    elif event_name == "INTERACTION_CREATE":
        data = payload.get("data") or {}
        values["interaction_id"] = payload.get("id")
        values["message_id"] = (payload.get("message") or {}).get("id")
        values["target_id"] = data.get("target_id")
        values["command_id"] = data.get("id")
    elif event_name == "APPLICATION_COMMAND_PERMISSIONS_UPDATE":
        values["command_id"] = payload.get("id")
    elif event_name in {"MESSAGE_REACTION_ADD", "MESSAGE_REACTION_REMOVE", "MESSAGE_REACTION_REMOVE_EMOJI"}:
        values["emoji_id"] = (payload.get("emoji") or {}).get("id")
    elif event_name == "INVITE_CREATE":
        values["inviter_id"] = (payload.get("inviter") or {}).get("id")
    return {key: identifier for key, value in values.items()
            if (identifier := parse_discord_id(value)) is not None}


def _event_id(
    name: str, guild_id: int, ids: dict[str, int], payload: dict[str, Any],
    session_id: str | None, sequence: int | None,
) -> str | None:
    occurrence_id = ids.get(_OCCURRENCE_IDS.get(name, ""))
    if name == "THREAD_CREATE" and payload.get("newly_created") is True:
        occurrence_id = ids.get("thread_id")
    if occurrence_id is not None:
        key = [name, guild_id, "discord", occurrence_id]
    elif session_id and sequence is not None:
        key = [name, guild_id, "gateway", session_id, sequence]
    else:
        return None
    return sha256(json.dumps(key, separators=(",", ":")).encode()).hexdigest()


def _is_log_output(
    payload: dict[str, Any], cached: discord.Message | None, bot_id: int | None,
) -> bool:
    if bot_id is None:
        return False
    if cached is not None and cached.author.id == bot_id and any(
        embed.footer.text == LOG_EMBED_FOOTER for embed in cached.embeds
    ):
        return True
    author_id = parse_discord_id((payload.get("author") or {}).get("id"))
    return author_id == bot_id and any(
        (embed.get("footer") or {}).get("text") == LOG_EMBED_FOOTER
        for embed in payload.get("embeds", ())
    )


def capture_event(
    state: ConnectionState,
    name: str,
    payload: dict[str, Any],
    session_id: str | None,
    sequence: int | None,
) -> ModerationEvent | None:
    captured_at = discord.utils.utcnow()
    guild_key = "id" if name in _GUILD_EVENTS else "guild_id"
    guild_id = parse_discord_id(payload.get(guild_key))
    if guild_id is None:
        return None
    ids = _event_ids(name, payload)
    event_id = _event_id(name, guild_id, ids, payload, session_id, sequence)
    if event_id is None:
        return None

    message = None
    if name in _MESSAGE_EVENTS:
        if name != "MESSAGE_CREATE":
            message = state._get_message(ids.get("message_id"))
        if _is_log_output(payload, message, state.self_id):
            return None
        if message is not None:
            ids.setdefault("author_id", message.author.id)

    return ModerationEvent(
        event_id, guild_id, name, captured_at, ids, _details(name, payload),
        _safe_value(cached_before(state._get_guild(guild_id), name, ids, payload, message)),
    )
