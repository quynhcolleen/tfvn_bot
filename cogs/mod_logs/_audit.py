"""Attach recent audit context when Discord supplies a matching target."""

from collections import deque
from datetime import timedelta
from typing import Any

from discord import AuditLogAction

from cogs.mod_logs._events import ModerationEvent


_MATCH_WINDOW = timedelta(seconds=5)
_TARGET_ACTIONS = {
    "GUILD_UPDATE": ("guild_id", AuditLogAction.guild_update),
    "CHANNEL_CREATE": ("channel_id", AuditLogAction.channel_create),
    "CHANNEL_UPDATE": ("channel_id", AuditLogAction.channel_update),
    "CHANNEL_DELETE": ("channel_id", AuditLogAction.channel_delete),
    "THREAD_CREATE": ("thread_id", AuditLogAction.thread_create),
    "THREAD_UPDATE": ("thread_id", AuditLogAction.thread_update),
    "THREAD_DELETE": ("thread_id", AuditLogAction.thread_delete),
    "GUILD_ROLE_CREATE": ("role_id", AuditLogAction.role_create),
    "GUILD_ROLE_UPDATE": ("role_id", AuditLogAction.role_update),
    "GUILD_ROLE_DELETE": ("role_id", AuditLogAction.role_delete),
    "GUILD_BAN_ADD": ("user_id", AuditLogAction.ban),
    "GUILD_BAN_REMOVE": ("user_id", AuditLogAction.unban),
    "GUILD_MEMBER_REMOVE": ("user_id", AuditLogAction.kick),
    "STAGE_INSTANCE_CREATE": ("stage_instance_id", AuditLogAction.stage_instance_create),
    "STAGE_INSTANCE_UPDATE": ("stage_instance_id", AuditLogAction.stage_instance_update),
    "STAGE_INSTANCE_DELETE": ("stage_instance_id", AuditLogAction.stage_instance_delete),
    "INTEGRATION_CREATE": ("integration_id", AuditLogAction.integration_create),
    "INTEGRATION_UPDATE": ("integration_id", AuditLogAction.integration_update),
    "INTEGRATION_DELETE": ("integration_id", AuditLogAction.integration_delete),
    "GUILD_SCHEDULED_EVENT_CREATE": (
        "guild_scheduled_event_id", AuditLogAction.scheduled_event_create,
    ),
    "GUILD_SCHEDULED_EVENT_UPDATE": (
        "guild_scheduled_event_id", AuditLogAction.scheduled_event_update,
    ),
    "GUILD_SCHEDULED_EVENT_DELETE": (
        "guild_scheduled_event_id", AuditLogAction.scheduled_event_delete,
    ),
    "AUTO_MODERATION_RULE_CREATE": ("rule_id", AuditLogAction.automod_rule_create),
    "AUTO_MODERATION_RULE_UPDATE": ("rule_id", AuditLogAction.automod_rule_update),
    "AUTO_MODERATION_RULE_DELETE": ("rule_id", AuditLogAction.automod_rule_delete),
    "APPLICATION_COMMAND_PERMISSIONS_UPDATE": (
        "command_id", AuditLogAction.app_command_permission_update,
    ),
    "GUILD_SOUNDBOARD_SOUND_CREATE": ("sound_id", AuditLogAction.soundboard_sound_create),
    "GUILD_SOUNDBOARD_SOUND_UPDATE": ("sound_id", AuditLogAction.soundboard_sound_update),
    "GUILD_SOUNDBOARD_SOUND_DELETE": ("sound_id", AuditLogAction.soundboard_sound_delete),
}


class AuditEntries:
    def __init__(self) -> None:
        self._entries: deque[ModerationEvent] = deque(maxlen=256)

    def add(self, entry: ModerationEvent) -> None:
        self._entries.append(entry)

    def for_event(self, event: ModerationEvent) -> dict[str, Any] | None:
        target = self._target(event)
        if target is None:
            return None
        key, identifier, action = target
        matches = {
            entry.id: entry for entry in self._entries
            if entry.guild_id == event.guild_id
            and abs(event.captured_at - entry.captured_at) <= _MATCH_WINDOW
            and entry.data.get("action_type") == action.value
            and entry.ids.get(key) == identifier
        }
        if len(matches) != 1:
            return None
        entry = next(iter(matches.values()))
        result = {"audit_entry_id": entry.ids["audit_entry_id"], "action_type": action.value}
        if "moderator_id" in entry.ids:
            result["moderator_id"] = entry.ids["moderator_id"]
        if isinstance(entry.data.get("reason"), str):
            result["reason"] = entry.data["reason"]
        return result

    @staticmethod
    def _target(event: ModerationEvent) -> tuple[str, int, AuditLogAction] | None:
        if event.name == "MESSAGE_UPDATE":
            pinned = event.data.get("pinned")
            previous = event.before.get("pinned")
            if isinstance(pinned, bool) and isinstance(previous, bool) and pinned != previous:
                action = AuditLogAction.message_pin if pinned else AuditLogAction.message_unpin
                return "message_id", event.ids["message_id"], action
            return None
        if event.name == "GUILD_MEMBER_UPDATE":
            user_id = event.ids.get("user_id")
            if user_id is None:
                return None
            roles = event.data.get("roles")
            if roles is not None and "roles" in event.before and set(roles) != set(event.before["roles"]):
                return "target_id", user_id, AuditLogAction.member_role_update
            if any(
                field in event.data and field in event.before and event.data[field] != event.before[field]
                for field in ("nick", "communication_disabled_until", "flags")
            ):
                return "target_id", user_id, AuditLogAction.member_update
            return None
        target = _TARGET_ACTIONS.get(event.name)
        if target is None:
            return None
        key, action = target
        identifier = event.guild_id if key == "guild_id" else event.ids.get(key)
        return ("target_id", identifier, action) if identifier is not None else None
