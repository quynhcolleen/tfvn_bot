"""Render staff log entries within Discord's embed limits."""

from collections.abc import Iterable, Iterator
from typing import Any

import discord

from cogs.mod_logs._embed_labels import (
    AUDIT_ACTION_LABELS,
    EVENT_TITLES,
    FIELD_LABELS,
    PERMISSION_LABELS,
)
from cogs.mod_logs._events import AUDIT_EVENT, LOG_EMBED_FOOTER, ModerationEvent
from cogs.operation._setup_helpers import parse_discord_id


_CONTEXT_REFERENCES = {
    "channel_id": ("Kênh", "channel"), "thread_id": ("Chủ đề", "channel"),
    "parent_id": ("Kênh cha", "channel"), "moderator_id": ("Người thực hiện", "user"),
    "author_id": ("Tác giả", "user"), "user_id": ("Thành viên", "user"),
    "role_id": ("Vai trò", "role"), "inviter_id": ("Người mời", "user"),
}
_ID_LABELS = {
    **{key: label for key, (label, _) in _CONTEXT_REFERENCES.items()},
    "message_id": "Tin nhắn", "target_id": "Đối tượng", "audit_entry_id": "Nhật ký quản trị",
    "guild_scheduled_event_id": "Sự kiện", "stage_instance_id": "Sân khấu", "rule_id": "Quy tắc",
    "alert_system_message_id": "Cảnh báo AutoMod", "application_id": "Ứng dụng",
    "command_id": "Lệnh",
    "integration_id": "Tích hợp", "interaction_id": "Tương tác", "webhook_id": "Webhook",
    "answer_id": "Lựa chọn", "sound_id": "Âm thanh", "emoji_id": "Emoji",
    "creator_id": "Người tạo",
    "owner_id": "Chủ server", "entitlement_id": "Quyền truy cập", "sku_id": "Sản phẩm",
    "entity_id": "Tài nguyên",
}
_AUDIT_TARGETS = {
    "user": ("Thành viên", "user"), "message": ("Tác giả", "user"),
    "role": ("Vai trò", "role"), "channel": ("Kênh", "channel"), "thread": ("Chủ đề", "channel"),
}
_AUTOMOD_ACTIONS = {
    1: "Chặn tin nhắn", 2: "Gửi cảnh báo", 3: "Hạn chế tương tác thành viên", 4: "Chặn tương tác",
}
_NESTED_FIELDS = {
    "user": ("username", "global_name"),
    "thread_metadata": (
        "archived", "locked", "invitable", "auto_archive_duration", "archive_timestamp",
    ),
    "colors": ("primary_color", "secondary_color", "tertiary_color"),
    "entity_metadata": ("location",),
}
_SUMMARY_FIELDS = (
    "name", "topic", "nick", "status", "description", "matched_keyword", "matched_content",
    "enabled", "code", "max_age", "max_uses", "emoji", "emoji_name", "volume", "available",
    "last_pin_timestamp", "scheduled_start_time", "scheduled_end_time", "location", "member_count",
    "communication_disabled_until", "permissions", "attachments", "embeds", "custom_id", "activities",
    "voice_start_time", "threads", "removed_member_ids", "added_members", "emojis", "stickers",
    "soundboard_sounds", "endpoint",
)
_TIME_FIELDS = {
    "archive_timestamp", "last_pin_timestamp", "premium_since", "communication_disabled_until",
    "scheduled_start_time", "scheduled_end_time", "request_to_speak_timestamp", "voice_start_time",
}
_ROLE_FIELDS = {"roles", "exempt_roles", "$add", "$remove"}
_PERMISSION_FIELDS = {"permissions", "allow", "deny"}
_DURATION_FIELDS = {
    "rate_limit_per_user", "default_thread_rate_limit_per_user", "max_age", "afk_timeout",
}
_COMMAND_PERMISSION_TARGETS = {1: "role", 2: "user", 3: "channel"}
_SUPPRESS_EMBEDS_FLAG = discord.MessageFlags(suppress_embeds=True).value
_EMBED_UPDATE_KEYS = {"id", "guild_id", "channel_id", "embeds"}


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 1].rstrip("\\") + "…"


def _escape(text: str, limit: int) -> str:
    text = discord.utils.escape_mentions(text).replace("<", "<\u200b")
    return _truncate(discord.utils.escape_markdown(text, ignore_links=False), limit)


def _reference(identifier: int, kind: str) -> str:
    prefix = {"channel": "<#", "user": "<@", "role": "<@&"}[kind]
    return f"{prefix}{identifier}>"


def _field_label(key: str) -> str:
    return FIELD_LABELS.get(key) or _escape(key.replace("_", " ").capitalize(), 65)


def _line(label: str, value: str) -> str:
    return f"**{label}** · {value}"


def _permission_names(bits: int) -> str:
    names = []
    for name, granted in discord.Permissions(bits):
        if granted:
            names.append(PERMISSION_LABELS.get(name, name.replace("_", " ").capitalize()))
            bits &= ~discord.Permissions.VALID_FLAGS[name]
    if bits:
        names.append(f"Quyền Discord khác ({bits})")
    return ", ".join(names) or "Trống"


def _role_ids(roles: list[Any]) -> set[int]:
    ids = set()
    for role in roles:
        identifier = parse_discord_id(role.get("id") if isinstance(role, dict) else role)
        if identifier is not None:
            ids.add(identifier)
    return ids


def _value_text(key: str, value: Any) -> str:
    if value is None:
        return "Trống"
    if isinstance(value, bool):
        return "Có" if value else "Không"
    if key in {"channel_id", "parent_id"} and (identifier := parse_discord_id(value)):
        return _reference(identifier, "channel")
    if key == "owner_id" and (identifier := parse_discord_id(value)):
        return _reference(identifier, "user")
    if key in _TIME_FIELDS and isinstance(value, (int, str)):
        if isinstance(value, int):
            return f"<t:{value}:f>"
        try:
            timestamp = discord.utils.parse_time(value)
        except ValueError:
            timestamp = None
        if timestamp is not None and timestamp.tzinfo is not None:
            return discord.utils.format_dt(timestamp, "f")
    if key in {"max_age", "max_uses", "user_limit"} and value == 0:
        return "Không giới hạn"
    if key in _DURATION_FIELDS and isinstance(value, int):
        return f"{value} giây"
    if key in {"auto_archive_duration", "default_auto_archive_duration"} and isinstance(value, int):
        return f"{value} phút"
    if key in {"color", "primary_color", "secondary_color", "tertiary_color"} and isinstance(value, int):
        return f"#{value:06X}"
    if key == "volume" and isinstance(value, (int, float)):
        return f"{value:.0%}"
    if key in _PERMISSION_FIELDS and isinstance(value, (int, str)):
        return _permission_names(parse_discord_id(value) or 0)
    if isinstance(value, list):
        if key in _ROLE_FIELDS:
            items = [_reference(role_id, "role") for role_id in sorted(_role_ids(value))[:6]]
        else:
            items = [_value_text(key, item) for item in value[:6]]
        if len(value) > 6:
            items.append(f"và {len(value) - 6} mục khác")
        return _truncate(", ".join(items), 190) or "Trống"
    if isinstance(value, dict):
        if key == "action":
            return _AUTOMOD_ACTIONS.get(value.get("type"), "Xử lý vi phạm")
        if key == "permissions" and (identifier := parse_discord_id(value.get("id"))):
            kind = _COMMAND_PERMISSION_TARGETS.get(value.get("type"))
            target = _reference(identifier, kind) if kind else f"`{identifier}`"
            setting = "Cho phép" if value.get("permission") else "Từ chối"
            return f"{target} · {setting}"
        for field in ("name", "filename", "title", "location", "username"):
            if isinstance(value.get(field), str):
                return _escape(value[field], 140) or "Trống"
        if key in {"added_members", "threads"} and (identifier := parse_discord_id(value.get("id"))):
            return f"`{identifier}`"
        return f"{len(value)} mục" if value else "Trống"
    return _escape(str(value), 140) or "Trống"


def _detail_fields(data: dict[str, Any]) -> dict[str, Any]:
    fields = data.copy()
    for key, included in _NESTED_FIELDS.items():
        section = fields.pop(key, None)
        if isinstance(section, dict):
            fields.update({child: section[child] for child in included if child in section})
    return fields


def _overwrite_changes(old: list[dict] | None, new: list[dict], guild_id: int) -> list[str]:
    def indexed(entries: list[dict]) -> dict[tuple[str, int], dict]:
        return {
            (str(entry.get("type")), identifier): entry for entry in entries
            if (identifier := parse_discord_id(entry.get("id"))) is not None
        }

    before, after = indexed(old or []), indexed(new)
    lines = []
    for kind, identifier in sorted(before.keys() | after.keys()):
        previous = before.get((kind, identifier), {})
        current = after.get((kind, identifier), {})
        old_allow, old_deny = (parse_discord_id(previous.get(key)) or 0 for key in ("allow", "deny"))
        new_allow, new_deny = (parse_discord_id(current.get(key)) or 0 for key in ("allow", "deny"))
        changed = (old_allow ^ new_allow) | (old_deny ^ new_deny)
        if not changed:
            continue
        target = "vai trò @\u200beveryone" if identifier == guild_id else _reference(
            identifier, "role" if kind == "0" else "user",
        )
        lines.append(f"**Quyền tại kênh của {target}**")
        if old is None:
            for label, bits in (("Cho phép", new_allow), ("Từ chối", new_deny)):
                if bits:
                    lines.append(f"{label} · {_permission_names(bits)}")
            continue
        states = (
            ("Cho phép", old_allow, new_allow),
            ("Từ chối", old_deny, new_deny),
            ("Kế thừa", changed & ~(old_allow | old_deny), changed & ~(new_allow | new_deny)),
        )
        for old_name, old_bits, _ in states:
            for new_name, _, new_bits in states:
                if old_name != new_name and (bits := old_bits & new_bits):
                    lines.append(f"{old_name} → {new_name} · {_permission_names(bits)}")
    return lines


def _field_changes(key: str, old: Any, new: Any, guild_id: int) -> list[str]:
    if old == new:
        return []
    if key == "permission_overwrites":
        return _overwrite_changes(old, new or [], guild_id)
    if key == "roles" and isinstance(old, list) and isinstance(new, list):
        before, after = _role_ids(old), _role_ids(new)
        return [
            _line(label, _value_text("roles", sorted(roles)))
            for label, roles in (("Thêm vai trò", after - before), ("Gỡ vai trò", before - after))
            if roles
        ]
    if key == "permissions" and not isinstance(old, (dict, list)) and not isinstance(new, (dict, list)):
        before, after = parse_discord_id(old) or 0, parse_discord_id(new) or 0
        return [
            _line(label, _permission_names(bits))
            for label, bits in (("Cấp quyền", after & ~before), ("Gỡ quyền", before & ~after))
            if bits
        ]
    before, after = _value_text(key, old), _value_text(key, new)
    if before == after:
        return []
    return [_line(_field_label(key), f"{before} → {after}")]


def _change_lines(event: ModerationEvent, data: dict[str, Any]) -> list[str]:
    lines = []
    if event.name == AUDIT_EVENT:
        for change in data.get("changes", ()):
            key = change.get("key")
            if not isinstance(key, str):
                continue
            old, new = change.get("old_value"), change.get("new_value")
            if key in {"$add", "$remove"} and isinstance(new, list):
                label = "Thêm vai trò" if key == "$add" else "Gỡ vai trò"
                lines.append(_line(label, _value_text(key, new)))
            else:
                lines.extend(_field_changes(key, old, new, event.guild_id))
        return lines

    skipped = {"content", "edited_timestamp", "flags"}
    if event.name == "VOICE_STATE_UPDATE":
        skipped.add("channel_id")
    before = _detail_fields(event.before)
    for key, value in before.items():
        if key in data and key not in skipped:
            lines.extend(_field_changes(key, value, data[key], event.guild_id))
    return lines


def _audit_action(data: dict[str, Any]) -> discord.AuditLogAction | None:
    action = data.get("action_type")
    if isinstance(action, int):
        return discord.enums.try_enum(discord.AuditLogAction, action)
    return None


def _message_update_title(event: ModerationEvent) -> str:
    before, data = event.before, event.data
    previous, current = before.get("content"), data.get("content")
    if isinstance(previous, str) and isinstance(current, str) and previous != current:
        return "Đã sửa tin nhắn"

    old_pin, pin = before.get("pinned"), data.get("pinned")
    if isinstance(old_pin, bool) and isinstance(pin, bool) and old_pin != pin:
        return "Đã ghim tin nhắn" if pin else "Đã bỏ ghim tin nhắn"

    old_flags, flags = before.get("flags"), data.get("flags")
    if isinstance(old_flags, int) and isinstance(flags, int):
        if (old_flags ^ flags) & _SUPPRESS_EMBEDS_FLAG:
            hidden = bool(flags & _SUPPRESS_EMBEDS_FLAG)
            return "Đã ẩn nội dung nhúng" if hidden else "Đã hiện lại nội dung nhúng"

    embeds = data.get("embeds")
    if isinstance(embeds, list):
        if "embeds" in before:
            # The cached embeds have already passed through Discord.py's message model.
            current_embeds = [discord.Embed.from_dict(embed).to_dict() for embed in embeds]
            if before["embeds"] != current_embeds:
                return "Đã cập nhật nội dung nhúng"
        elif data.keys() <= _EMBED_UPDATE_KEYS:
            return "Đã cập nhật nội dung nhúng"
    return EVENT_TITLES["MESSAGE_UPDATE"]


def _event_title(event: ModerationEvent, action: discord.AuditLogAction | None) -> str:
    name = event.name
    if name == AUDIT_EVENT and action is not None:
        if action.name.startswith("unknown_"):
            return f"Nhật ký quản trị · Thao tác {action.value}"
        label = AUDIT_ACTION_LABELS.get(action.name) or _field_label(action.name)
        return f"Nhật ký quản trị · {label}"
    if name == "GUILD_MEMBER_REMOVE" and action is discord.AuditLogAction.kick:
        return "Đã kick thành viên"
    if name == "MESSAGE_DELETE_BULK":
        return f"Đã xóa {event.data['count']} tin nhắn"
    if name == "MESSAGE_UPDATE":
        return _message_update_title(event)
    if name == "VOICE_STATE_UPDATE" and "channel_id" in event.before:
        previous = parse_discord_id(event.before["channel_id"])
        current = event.ids.get("channel_id")
        if previous != current:
            if previous is None:
                return "Đã vào kênh thoại"
            return "Đã rời kênh thoại" if current is None else "Đã chuyển kênh thoại"
    if name == "AUTO_MODERATION_ACTION_EXECUTION":
        action_data = event.data.get("action") or {}
        return "AutoMod · " + _value_text("action", action_data)
    return EVENT_TITLES.get(name, _field_label(name))


def _context_lines(
    event: ModerationEvent, ids: dict[str, int], action: discord.AuditLogAction | None,
) -> list[str]:
    lines = []
    for key, (label, kind) in _CONTEXT_REFERENCES.items():
        identifier = ids.get(key)
        if key == "channel_id" and event.name == "VOICE_STATE_UPDATE":
            previous = parse_discord_id(event.before.get("channel_id"))
            if previous is not None and previous != identifier:
                lines.append(_line("Kênh thoại trước", _reference(previous, "channel")))
            label = "Kênh thoại"
        if identifier is not None:
            value = _reference(identifier, kind)
            if event.name in {"CHANNEL_DELETE", "THREAD_DELETE", "GUILD_ROLE_DELETE"} and key in {
                "channel_id", "thread_id", "role_id",
            }:
                name = event.data.get("name") or event.before.get("name")
                if isinstance(name, str) and name:
                    value = _escape(name, 120)
            if key == "user_id" and event.name in {"GUILD_MEMBER_REMOVE", "GUILD_BAN_ADD"}:
                user = event.data.get("user") or {}
                name = user.get("global_name") or user.get("username")
                if isinstance(name, str) and name:
                    value = _escape(name, 120)
            lines.append(_line(label, value))

    if event.name == AUDIT_EVENT:
        target = ids.get("target_id")
        target_type = getattr(action, "target_type", None)
        if action is not None and action.name.startswith("soundboard_sound_"):
            target_type = None  # Discord.py reports these as user targets.
        if target is not None and target_type in _AUDIT_TARGETS and target != ids.get("channel_id"):
            label, kind = _AUDIT_TARGETS[target_type]
            lines.append(_line(label, _reference(target, kind)))
        count = parse_discord_id((event.data.get("options") or {}).get("count"))
        if count is not None:
            lines.append(_line("Số lượng", str(count)))
    if event.name == "MESSAGE_DELETE_BULK":
        deleted_ids = event.data["message_ids"]
        rows = ["  ".join(f"`{identifier}`" for identifier in deleted_ids[index:index + 3])
                for index in range(0, len(deleted_ids), 3)]
        lines.extend(("", "**ID tin nhắn đã xóa**", _truncate("\n".join(rows), 3300)))
    return lines


def _message_link(event: ModerationEvent) -> str | None:
    message_events = ("MESSAGE_CREATE", "MESSAGE_UPDATE", "MESSAGE_REACTION_", "MESSAGE_POLL_")
    if not event.name.startswith(message_events):
        return None
    channel_id, message_id = event.ids.get("channel_id"), event.ids.get("message_id")
    if channel_id is None or message_id is None:
        return None
    return f"https://discord.com/channels/{event.guild_id}/{channel_id}/{message_id}"


def _color(event: ModerationEvent) -> discord.Colour:
    name = event.name
    if name == "GUILD_BAN_ADD" or name.endswith(("_DELETE", "_DELETE_BULK")):
        return discord.Colour.red()
    if name == "AUTO_MODERATION_ACTION_EXECUTION" or name.endswith("_UPDATE"):
        return discord.Colour.orange()
    return discord.Colour.blurple()


def _add_content(embed: discord.Embed, event: ModerationEvent) -> None:
    previous = event.before.get("content")
    current = event.data.get("content")
    if event.name == "MESSAGE_UPDATE" and isinstance(current, str) and current != previous:
        if isinstance(previous, str):
            before = _escape(previous, 1000) if previous.strip() else "(Trống)"
            embed.add_field(
                name="Trước khi sửa", value=before, inline=False,
            )
        label = "Sau khi sửa" if isinstance(previous, str) else "Nội dung hiện tại"
        after = _escape(current, 1000) if current.strip() else "(Trống)"
        embed.add_field(name=label, value=after, inline=False)
    elif event.name != "MESSAGE_UPDATE":
        content = current if isinstance(current, str) else previous
        if isinstance(content, str) and content.strip():
            label = "Nội dung đã xóa" if event.name == "MESSAGE_DELETE" else "Nội dung"
            embed.add_field(name=label, value=_escape(content, 1000), inline=False)


def event_embed(event: ModerationEvent, audit: dict[str, Any] | None) -> discord.Embed:
    ids = event.ids.copy()
    audit_data = event.data if event.name == AUDIT_EVENT else audit or {}
    if audit:
        ids.update({key: audit[key] for key in ("moderator_id", "audit_entry_id") if key in audit})
    action = _audit_action(audit_data)
    embed = discord.Embed(
        title=_event_title(event, action), url=_message_link(event),
        description="\n".join(_context_lines(event, ids, action)) or None,
        timestamp=event.captured_at, colour=_color(event),
    )
    embed.set_footer(text=LOG_EMBED_FOOTER)
    _add_content(embed, event)
    reason = audit_data.get("reason")
    if isinstance(reason, str) and reason.strip():
        embed.add_field(name="Lý do", value=_escape(reason, 900), inline=False)

    data = event.data.get("role", event.data) if event.name.startswith("GUILD_ROLE_") else event.data
    if event.name == "INTERACTION_CREATE":
        data = data | data["data"]
    data = _detail_fields(data)
    changes = _change_lines(event, data)
    if changes:
        embed.add_field(name="Thay đổi", value=_truncate("\n".join(changes), 1000), inline=False)
    else:
        summary = _detail_fields(event.before) | data
        if event.name == "MESSAGE_UPDATE" and "embeds" in event.before:
            summary.pop("embeds", None)
        lines = [_line(_field_label(key), _value_text(key, summary[key]))
                 for key in _SUMMARY_FIELDS if key in summary and summary[key] is not None]
        if "permission_overwrites" not in event.before and data.get("permission_overwrites"):
            lines.extend(_overwrite_changes(None, data["permission_overwrites"], event.guild_id))
        if lines:
            embed.add_field(name="Chi tiết", value=_truncate("\n".join(lines), 1000), inline=False)
    if ids:
        references = " · ".join(f"{_ID_LABELS.get(key) or _field_label(key)} `{value}`"
                                for key, value in sorted(ids.items()))
        embed.add_field(name="ID tham chiếu", value=_truncate(references, 1000), inline=False)
    return embed


def embed_batches(embeds: Iterable[discord.Embed]) -> Iterator[list[discord.Embed]]:
    batch: list[discord.Embed] = []
    total = 0
    for embed in embeds:
        size = len(embed)
        if batch and (len(batch) == 10 or total + size > 6000):
            yield batch
            batch = []
            total = 0
        batch.append(embed)
        total += size
    if batch:
        yield batch
