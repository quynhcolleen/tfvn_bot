"""Build a cumulative Wrapped 2026 batch from Discord or archive NDJSON."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from collections.abc import Iterable
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
from typing import Any
from unicodedata import normalize

import emoji


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cogs.wrapped_up._wrapped_2026_data import (
    CUSTOM_EMOJI_PATTERN,
    FIRST_DAY,
    LAST_DAY,
    is_discord_id,
    parse_date,
)

# Vietnam stays on UTC+7 throughout the reporting year.
VIETNAM_TIMEZONE = timezone(timedelta(hours=7), name="Asia/Ho_Chi_Minh")
MESSAGE_TYPES = (0, 19)
CROSSPOST_COPY_FLAG = 1 << 1
LONGEST_MESSAGE_LIMIT = 3
_LINK_PATTERN = re.compile(
    r"(?<![\w@])(?:https?://|www\.)(?:[^\s<>()\[\]]|\([^\s<>()]*\))+",
    re.IGNORECASE,
)
_DISCORD_TAG = re.compile(
    r"<(?:@[!&]?|#)\d+>|<t:\d+(?::[tTdDfFR])?>|</[^:<>]+:\d+>|@(?:everyone|here)\b"
)
_WORD_PATTERN = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
_IMAGE_EXTENSIONS = frozenset({
    "apng", "avif", "bmp", "gif", "heic", "heif", "ico", "jfif", "jpeg",
    "jpg", "jxl", "png", "svg", "tif", "tiff", "webp",
})
_GENERIC_ATTACHMENT_TYPES = {"", "application/octet-stream", "binary/octet-stream"}


def default_data_through(now: datetime) -> date:
    """Use the most recent complete Vietnam date in the 2026 reporting period."""
    yesterday = now.astimezone(VIETNAM_TIMEZONE).date() - timedelta(days=1)
    return min(yesterday, LAST_DAY)


def _discord_id(value: object, field_name: str) -> int:
    if isinstance(value, dict) and value.keys() == {"$numberLong"}:
        value = value["$numberLong"]
    if isinstance(value, str) and len(value) <= 19 and value.isascii() and value.isdecimal():
        value = int(value)
    if not is_discord_id(value):
        raise ValueError(f"{field_name} must be a positive Discord ID.")
    return value


def _local_send_time(value: object) -> datetime:
    extended_date = isinstance(value, dict) and value.keys() == {"$date"}
    if extended_date:
        value = value["$date"]
    try:
        if isinstance(value, str):
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is not None:
                return parsed.astimezone(VIETNAM_TIMEZONE)
        if extended_date and isinstance(value, dict) and value.keys() == {"$numberLong"}:
            milliseconds = value["$numberLong"]
            if isinstance(milliseconds, str):
                digits = milliseconds.removeprefix("-")
                if len(digits) <= 19 and digits.isascii() and digits.isdecimal():
                    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
                    parsed = epoch + timedelta(milliseconds=int(milliseconds))
                    return parsed.astimezone(VIETNAM_TIMEZONE)
    except (OverflowError, ValueError):
        pass
    raise ValueError("timestamp must be an ISO 8601 datetime with an offset or an Extended JSON date.")


def _stored_count(row: dict[str, Any], key: str) -> int | None:
    if key not in row:
        return None
    count = row[key]
    if not isinstance(count, int) or isinstance(count, bool) or not 0 <= count < 2**63:
        raise ValueError(f"{key} must be a nonnegative integer within BSON range.")
    return int(count)


def _text_counts(row: dict[str, Any]) -> tuple[int | None, int | None, int | None]:
    """Count raw code points, words, and URL occurrences without retaining message text."""
    characters = _stored_count(row, "content_length")
    words = _stored_count(row, "word_count")
    links = _stored_count(row, "link_count")
    content = row.get("content")
    if not isinstance(content, str):
        return characters, words, links
    if characters is None:
        characters = len(content)
    if words is None or links is None:
        plain, occurrences = _LINK_PATTERN.subn(" ", content)
        if links is None:
            links = occurrences
        if words is None:
            plain = _DISCORD_TAG.sub(" ", CUSTOM_EMOJI_PATTERN.sub(" ", plain))
            words = sum(1 for _ in _WORD_PATTERN.finditer(normalize("NFC", plain)))
    return characters, words, links


def _is_image_attachment(attachment: object) -> bool | None:
    if not isinstance(attachment, dict):
        return None
    content_type = attachment.get("content_type")
    media_type = content_type.partition(";")[0].strip().lower() if isinstance(content_type, str) else ""
    if media_type not in _GENERIC_ATTACHMENT_TYPES:
        return media_type.startswith("image/")
    filename = attachment.get("filename")
    if not isinstance(filename, str) or not filename:
        return None
    return Path(filename).suffix.lower().lstrip(".") in _IMAGE_EXTENSIONS


def _photo_count(row: dict[str, Any]) -> int | None:
    if "photo_count" in row:
        return _stored_count(row, "photo_count")

    attachments = row.get("attachments")
    if not isinstance(attachments, list):
        return None
    count = 0
    for attachment in attachments:
        is_image = _is_image_attachment(attachment)
        if is_image is None:
            return None
        count += is_image
    return count


def _sent_emojis(content: object) -> tuple[str, ...] | None:
    if not isinstance(content, str):
        return None
    unicode_emojis = (match["emoji"] for match in emoji.emoji_list(content))
    custom_emojis = (
        match[0] for match in CUSTOM_EMOJI_PATTERN.finditer(content)
        if is_discord_id(int(match["id"]))
    )
    return (*unicode_emojis, *custom_emojis)


def _reply_target(row: dict[str, Any], guild_id: int, *, archive: bool) -> int | None:
    if archive:
        target = row.get("reply_to")
        return _discord_id(target, "reply_to") if target is not None else None

    reference = row.get("message_reference")
    if not isinstance(reference, dict) or reference.get("message_id") is None:
        return None
    reference_guild = reference.get("guild_id")
    if reference_guild is not None and _discord_id(reference_guild, "reference guild ID") != guild_id:
        return None
    return _discord_id(reference["message_id"], "message_reference.message_id")


@dataclass(frozen=True)
class _MessageMetadata:
    message_id: int
    member_id: int
    channel_id: int
    sent_at: datetime
    character_count: int | None
    word_count: int | None
    link_count: int | None
    photo_count: int | None
    is_reply: bool
    reply_to: int | None
    sent_emojis: tuple[str, ...] | None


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

    # Archive records omit Discord's type/author object after upstream filtering.
    archive = "message_id" in row and "id" not in row
    message_type = row.get("type")
    if archive and "type" not in row:
        message_type = 19 if row.get("reply_to") is not None else 0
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
    if archive:
        author_bot = author.get("bot", False) if isinstance(author, dict) else False
        is_bot = row.get("author_bot", row.get("bot", author_bot))
        if type(is_bot) is not bool:
            raise ValueError("Archive bot field must be a boolean.")
        author_id = row.get("author_id")
    else:
        if not isinstance(author, dict) or type(author.get("bot", False)) is not bool:
            raise ValueError("author must be a Discord author object.")
        is_bot = author.get("bot", False)
        author_id = author.get("id")
    if is_bot:
        return None
    message_id_field = "message_id" if archive else "id"
    is_reply = message_type == 19 or (archive and row.get("reply_to") is not None)
    characters, words, links = _text_counts(row)
    return _MessageMetadata(
        message_id=_discord_id(row.get(message_id_field), message_id_field),
        member_id=_discord_id(author_id, "author_id" if archive else "author.id"),
        channel_id=_discord_id(row.get("channel_id"), "channel_id"),
        sent_at=sent_at,
        character_count=characters,
        word_count=words,
        link_count=links,
        photo_count=_photo_count(row),
        is_reply=is_reply,
        reply_to=_reply_target(row, guild_id, archive=archive) if is_reply else None,
        sent_emojis=_sent_emojis(row.get("content")),
    )


def _sum_known(total: int | None, value: int | None) -> int | None:
    """A single missing measurement makes that member's total unknown."""
    return None if total is None or value is None else total + value


@dataclass
class _MemberActivity:
    dates: Counter[date] = field(default_factory=Counter)
    hours: Counter[int] = field(default_factory=Counter)
    channels: Counter[int] = field(default_factory=Counter)
    longest_messages: list[_MessageMetadata] = field(default_factory=list)
    character_count: int | None = 0
    word_count: int | None = 0
    link_count: int | None = 0
    photo_count: int | None = 0
    reply_count: int = 0
    reply_targets: Counter[int] = field(default_factory=Counter)
    sent_emojis: Counter[str] | None = field(default_factory=Counter)

    def add(self, message: _MessageMetadata, eligible_channel_ids: set[int]) -> None:
        self.dates[message.sent_at.date()] += 1
        self.hours[message.sent_at.hour] += 1
        if message.channel_id in eligible_channel_ids:
            self.channels[message.channel_id] += 1
        self.character_count = _sum_known(self.character_count, message.character_count)
        self.word_count = _sum_known(self.word_count, message.word_count)
        self.link_count = _sum_known(self.link_count, message.link_count)
        self.photo_count = _sum_known(self.photo_count, message.photo_count)
        self.reply_count += message.is_reply
        if message.reply_to is not None:
            self.reply_targets[message.reply_to] += 1
        if message.sent_emojis is None:
            self.sent_emojis = None
        elif self.sent_emojis is not None:
            self.sent_emojis.update(message.sent_emojis)
        if message.character_count:
            self.longest_messages.append(message)
            self.longest_messages.sort(key=lambda entry: (-entry.character_count, entry.message_id))
            del self.longest_messages[LONGEST_MESSAGE_LIMIT:]

    def document(self, member_id: int, message_authors: dict[int, int]) -> dict[str, Any]:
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
        reply_partners: Counter[int] = Counter()
        for message_id, count in self.reply_targets.items():
            partner = message_authors.get(message_id)
            if partner is not None and partner != member_id:
                reply_partners[partner] += count
        partners = sorted(reply_partners.items(), key=lambda item: (-item[1], item[0]))
        document = {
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
            "reply_count": self.reply_count,
            "top_reply_partners": [
                {"member_id": partner, "count": count} for partner, count in partners[:3]
            ],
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
        for key in ("character_count", "word_count", "link_count", "photo_count"):
            count = getattr(self, key)
            if count is not None:
                if count >= 2**63:
                    raise ValueError(f"Member {key} exceeds BSON integer range.")
                document[key] = count
        if self.sent_emojis is not None:
            ranked_emojis = sorted(self.sent_emojis.items(), key=lambda item: (-item[1], item[0]))
            document["top_emojis"] = [
                {"emoji": token, "count": count} for token, count in ranked_emojis[:3]
            ]
        return document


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
    message_authors: dict[int, int] = {}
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
        if message is None or message.message_id in message_authors:
            continue
        message_authors[message.message_id] = message.member_id
        members[message.member_id].add(message, eligible_channels)

    return {
        "guild_id": guild_id,
        "data_through": data_through.isoformat(),
        "members": [
            members[member_id].document(member_id, message_authors) for member_id in sorted(members)
        ],
    }


def _write_batch(batch: dict[str, Any], destination: Path | None) -> None:
    if destination is None:
        json.dump(batch, sys.stdout, separators=(",", ":"))
        sys.stdout.write("\n")
        return

    temporary: Path | None = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=destination.parent, delete=False,
        ) as output:
            temporary = Path(output.name)
            json.dump(batch, output, ensure_ascii=False, separators=(",", ":"))
            output.write("\n")
        temporary.replace(destination)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", default="-", help="Message NDJSON path or - for stdin.")
    parser.add_argument("--guild-id", required=True, type=int)
    parser.add_argument(
        "--data-through", type=parse_date,
        help="Inclusive cutoff. Defaults to yesterday in Vietnam, capped at December 31, 2026.",
    )
    parser.add_argument("--coverage-start", required=True, type=parse_date)
    parser.add_argument("--coverage-through", required=True, type=parse_date)
    parser.add_argument("--eligible-channel-id", action="append", type=int, default=[])
    parser.add_argument("--output", default="-", help="Batch JSON path or - for stdout.")
    parser.add_argument(
        "--assume-guild-for-missing",
        action="store_true",
        help="Use --guild-id for missing guild IDs in a trusted, guild-scoped export.",
    )
    args = parser.parse_args()
    input_path = Path(args.input) if args.input != "-" else None
    output_path = Path(args.output) if args.output != "-" else None
    data_through = args.data_through or default_data_through(datetime.now(timezone.utc))

    try:
        if input_path is not None and output_path is not None:
            if input_path.resolve() == output_path.resolve():
                parser.error("Input and output must be different files.")
        source = input_path.open(encoding="utf-8") if input_path else nullcontext(sys.stdin)
        with source as lines:
            batch = build_batch(
                lines,
                guild_id=args.guild_id,
                data_through=data_through,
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

    try:
        _write_batch(batch, output_path)
    except OSError:
        parser.error("Unable to write the Wrapped batch.")


if __name__ == "__main__":
    main()
