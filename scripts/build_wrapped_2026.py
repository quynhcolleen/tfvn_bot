"""Build a cumulative Wrapped 2026 batch from a lake's Discord NDJSON export."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from collections.abc import Iterable
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cogs.wrapped_up._wrapped_2026_data import FIRST_DAY, LAST_DAY, is_discord_id, parse_date

# Vietnam stays on UTC+7 throughout the reporting year.
VIETNAM_TIMEZONE = timezone(timedelta(hours=7), name="Asia/Ho_Chi_Minh")
MESSAGE_TYPES = (0, 19)
CROSSPOST_COPY_FLAG = 1 << 1
LONGEST_MESSAGE_LIMIT = 3


def _discord_id(value: object, field_name: str) -> int:
    if isinstance(value, str) and len(value) <= 19 and value.isascii() and value.isdecimal():
        value = int(value)
    if not is_discord_id(value):
        raise ValueError(f"{field_name} must be a positive Discord ID.")
    return value


def _local_send_time(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO 8601 datetime with an offset.")
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is not None:
            return parsed.astimezone(VIETNAM_TIMEZONE)
    except (OverflowError, ValueError):
        pass
    raise ValueError("timestamp must be an ISO 8601 datetime with an offset.")


def _content_length(row: dict[str, Any]) -> int:
    if "content_length" in row:
        count = row["content_length"]
        if type(count) is not int or not 0 <= count < 2**63:
            raise ValueError("content_length must be a nonnegative integer within BSON range.")
        return count

    content = row.get("content")
    return len(content) if isinstance(content, str) else 0


@dataclass(frozen=True)
class _MessageMetadata:
    message_id: int
    member_id: int
    channel_id: int
    sent_at: datetime
    character_count: int


def _eligible_message(
    row: dict[str, Any],
    *,
    guild_id: int,
    data_through: date,
    assume_guild_for_missing: bool,
) -> _MessageMetadata | None:
    if "guild_id" not in row:
        if not assume_guild_for_missing:
            return None
    elif row["guild_id"] is None or _discord_id(row["guild_id"], "guild_id") != guild_id:
        return None

    message_type = row.get("type")
    if type(message_type) is not int:
        raise ValueError("type must be a Discord message type.")
    if message_type not in MESSAGE_TYPES or row.get("webhook_id") is not None:
        return None
    flags = row.get("flags", 0)
    if type(flags) is not int or flags < 0:
        raise ValueError("flags must be a nonnegative Discord message bit field.")
    if flags & CROSSPOST_COPY_FLAG:
        return None

    sent_at = _local_send_time(row.get("timestamp"))
    if not FIRST_DAY <= sent_at.date() <= data_through:
        return None

    author = row.get("author")
    if not isinstance(author, dict) or type(author.get("bot", False)) is not bool:
        raise ValueError("author must be a Discord author object.")
    if author.get("bot", False):
        return None
    return _MessageMetadata(
        message_id=_discord_id(row.get("id"), "id"),
        member_id=_discord_id(author.get("id"), "author.id"),
        channel_id=_discord_id(row.get("channel_id"), "channel_id"),
        sent_at=sent_at,
        character_count=_content_length(row),
    )


@dataclass
class _MemberActivity:
    dates: Counter[date] = field(default_factory=Counter)
    hours: Counter[int] = field(default_factory=Counter)
    channels: Counter[int] = field(default_factory=Counter)
    longest_messages: list[_MessageMetadata] = field(default_factory=list)

    def add(self, message: _MessageMetadata, eligible_channel_ids: set[int]) -> None:
        self.dates[message.sent_at.date()] += 1
        self.hours[message.sent_at.hour] += 1
        if message.channel_id in eligible_channel_ids:
            self.channels[message.channel_id] += 1
        if message.character_count:
            self.longest_messages.append(message)
            self.longest_messages.sort(key=lambda entry: (-entry.character_count, entry.message_id))
            del self.longest_messages[LONGEST_MESSAGE_LIMIT:]

    def document(self, member_id: int) -> dict[str, Any]:
        active_dates = sorted(self.dates)
        monthly = [0] * 12
        weekdays = [0] * 7
        longest_streak = streak = 0
        previous: date | None = None
        for active_date in active_dates:
            count = self.dates[active_date]
            monthly[active_date.month - 1] += count
            weekdays[active_date.weekday()] += count
            consecutive = previous is not None and (active_date - previous).days == 1
            streak = streak + 1 if consecutive else 1
            longest_streak = max(longest_streak, streak)
            previous = active_date

        peak_date = max(active_dates, key=self.dates.__getitem__)
        channels = sorted(self.channels.items(), key=lambda item: (-item[1], item[0]))
        return {
            "member_id": member_id,
            "message_count": sum(monthly),
            "active_days": len(active_dates),
            "first_active_date": active_dates[0].isoformat(),
            "last_active_date": active_dates[-1].isoformat(),
            "longest_streak_days": longest_streak,
            "monthly_counts": monthly,
            "weekday_counts": weekdays,
            "busiest_hour": max(range(24), key=self.hours.__getitem__),
            "peak_date": peak_date.isoformat(),
            "peak_count": self.dates[peak_date],
            "top_channels": [
                {"channel_id": channel_id, "count": count}
                for channel_id, count in channels[:3]
            ],
            "longest_messages": [
                {
                    "message_id": entry.message_id,
                    "channel_id": entry.channel_id,
                    "character_count": entry.character_count,
                    "sent_date": entry.sent_at.date().isoformat(),
                }
                for entry in self.longest_messages
            ],
        }


def build_batch(
    lines: Iterable[str],
    *,
    guild_id: int,
    data_through: date,
    coverage_start: date,
    coverage_through: date,
    eligible_channel_ids: Iterable[int] = (),
    assume_guild_for_missing: bool = False,
) -> dict[str, Any]:
    """Aggregate one guild from NDJSON after checking inclusive lake coverage."""
    guild_id = _discord_id(guild_id, "guild_id")
    if not FIRST_DAY <= data_through <= LAST_DAY:
        raise ValueError("data_through must be a 2026 Vietnam calendar date.")
    if coverage_start > FIRST_DAY or coverage_through < data_through:
        raise ValueError("The archive must cover January 1 through data_through.")
    eligible_channels = {
        _discord_id(value, "eligible channel ID") for value in eligible_channel_ids
    }

    members: defaultdict[int, _MemberActivity] = defaultdict(_MemberActivity)
    seen: set[int] = set()
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("Expected one Discord message object.")
            message = _eligible_message(
                row,
                guild_id=guild_id,
                data_through=data_through,
                assume_guild_for_missing=assume_guild_for_missing,
            )
        except json.JSONDecodeError:
            raise ValueError(f"Line {line_number}: Invalid JSON.") from None
        except ValueError as error:
            raise ValueError(f"Line {line_number}: {error}") from None
        if message is None or message.message_id in seen:
            continue
        seen.add(message.message_id)
        members[message.member_id].add(message, eligible_channels)

    return {
        "guild_id": guild_id,
        "data_through": data_through.isoformat(),
        "members": [members[member_id].document(member_id) for member_id in sorted(members)],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", default="-", help="Discord NDJSON path or - for stdin.")
    parser.add_argument("--guild-id", required=True, type=int)
    parser.add_argument("--data-through", required=True, type=parse_date)
    parser.add_argument("--coverage-start", required=True, type=parse_date)
    parser.add_argument("--coverage-through", required=True, type=parse_date)
    parser.add_argument("--eligible-channel-id", action="append", type=int, default=[])
    parser.add_argument(
        "--assume-guild-for-missing",
        action="store_true",
        help="Use --guild-id for missing guild IDs in a trusted, guild-scoped export.",
    )
    args = parser.parse_args()

    try:
        source = (
            nullcontext(sys.stdin)
            if args.input == "-"
            else Path(args.input).open(encoding="utf-8")
        )
        with source as lines:
            batch = build_batch(
                lines,
                guild_id=args.guild_id,
                data_through=args.data_through,
                coverage_start=args.coverage_start,
                coverage_through=args.coverage_through,
                eligible_channel_ids=args.eligible_channel_id,
                assume_guild_for_missing=args.assume_guild_for_missing,
            )
    except UnicodeError:
        parser.error("The message metadata input must be UTF-8.")
    except OSError:
        parser.error("Unable to read the message metadata input.")
    except ValueError as error:
        parser.error(str(error))

    json.dump(batch, sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
