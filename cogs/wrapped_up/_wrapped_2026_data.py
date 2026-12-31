"""Shared document contract for the 2026 Wrapped publisher and bot."""

from collections.abc import Mapping
from datetime import date
import re
from typing import Any

import emoji


FIRST_DAY = date(2026, 1, 1)
LAST_DAY = date(2026, 12, 31)
MEMBER_COLLECTION = "wrapped_2026_members"
LEGACY_PUBLICATION_COLLECTION = "wrapped_2026_publications"
_CONTENT_LABELS = {
    "character_count": "Ký tự",
    "word_count": "Từ",
    "link_count": "Liên kết",
}
_CHARACTERS_PER_PAGE = 2_000
BOOK_PAGE_BASIS = f"{_CHARACTERS_PER_PAGE:,} ký tự/trang".replace(",", ".")
NO_CONTENT_TOTALS = "Chưa có dữ liệu về ký tự, từ và liên kết."
MEMBER_FIELDS = frozenset({
    "member_id", "message_count", "active_days", "first_active_date",
    "last_active_date", "longest_streak_days", "monthly_counts", "weekday_counts",
    "busiest_hour", "peak_date", "peak_count", "top_channels",
})
OPTIONAL_MEMBER_FIELDS = frozenset({
    "longest_messages", "photo_count", "reply_count", "top_emojis", "top_reply_partners",
    *_CONTENT_LABELS,
})
CUSTOM_EMOJI_PATTERN = re.compile(r"<a?:(?P<name>[A-Za-z0-9_]{2,32}):(?P<id>[1-9][0-9]{0,18})>")


def parse_date(value: object) -> date:
    if not isinstance(value, str):
        raise ValueError("Expected an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError("Expected YYYY-MM-DD") from None
    if parsed.isoformat() != value:
        raise ValueError("Expected YYYY-MM-DD")
    return parsed


def is_discord_id(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value < 2**63


def emoji_display_label(token: str) -> str:
    """Use a readable shortcode for custom emoji on cards and in alt text."""
    custom = CUSTOM_EMOJI_PATTERN.fullmatch(token)
    return f":{custom['name']}:" if custom else token


def format_message_share(count: int, total: int) -> str:
    """Format a share with up to one decimal place in Vietnamese."""
    tenths = (1000 * count + total // 2) // total if total else 0
    whole, fraction = divmod(tenths, 10)
    return f"{whole},{fraction}%" if fraction else f"{whole}%"


def content_totals(member: Mapping[str, Any]) -> list[tuple[str, int]]:
    """Keep reported zeroes and omit totals the counter did not supply."""
    return [(label, member[key]) for key, label in _CONTENT_LABELS.items() if key in member]


def format_book_pages(characters: int) -> str:
    """Estimate book length to a tenth of a page without rounding short texts to zero."""
    if characters == 0:
        return "0 trang sách"
    if characters < _CHARACTERS_PER_PAGE:
        return "Chưa đầy 1 trang sách"
    tenths = (characters * 10 + _CHARACTERS_PER_PAGE // 2) // _CHARACTERS_PER_PAGE
    pages, fraction = divmod(tenths, 10)
    amount = f"{pages:,}".replace(",", ".")
    if fraction:
        amount += f",{fraction}"
    return f"Khoảng {amount} trang sách"


def _count(value: object, minimum: int = 0) -> int:
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or not minimum <= value < 2**63
    ):
        raise ValueError("Invalid count")
    return value


def _validate_histogram(value: object, size: int, total: int) -> list[int]:
    if not isinstance(value, list) or len(value) != size:
        raise ValueError("Invalid histogram size")
    counts = [_count(item) for item in value]
    if sum(counts) != total:
        raise ValueError("Histogram does not match the message total")
    return counts


def _validate_channels(value: object, total: int) -> None:
    if not isinstance(value, list) or len(value) > 3:
        raise ValueError("Invalid top channels")
    ids = set()
    rank = []
    for entry in value:
        if not isinstance(entry, Mapping) or set(entry) != {"channel_id", "count"}:
            raise ValueError("Invalid channel entry")
        channel_id = entry["channel_id"]
        if not is_discord_id(channel_id) or channel_id in ids:
            raise ValueError("Invalid or repeated top channel")
        ids.add(channel_id)
        rank.append((-_count(entry["count"], minimum=1), channel_id))
    if sum(-count for count, _ in rank) > total or rank != sorted(rank):
        raise ValueError("Invalid top channel ranking")


def _validate_longest_messages(value: object, total: int, first: date, last: date) -> None:
    if not isinstance(value, list) or len(value) > min(3, total):
        raise ValueError("Invalid longest messages list")
    ids = set()
    rank = []
    for entry in value:
        if not isinstance(entry, Mapping) or set(entry) != {
            "message_id", "channel_id", "character_count", "sent_date",
        }:
            raise ValueError("Invalid longest message entry")
        message_id = entry["message_id"]
        if (
            not is_discord_id(message_id)
            or not is_discord_id(entry["channel_id"])
            or message_id in ids
        ):
            raise ValueError("Invalid or repeated longest message ID")
        if not first <= parse_date(entry["sent_date"]) <= last:
            raise ValueError("Longest message falls outside the active dates")
        ids.add(message_id)
        rank.append((-_count(entry["character_count"], minimum=1), message_id))
    if rank != sorted(rank):
        raise ValueError("Invalid longest message ranking")


def _validate_emojis(value: object) -> None:
    if not isinstance(value, list) or len(value) > 3:
        raise ValueError("Invalid top emojis")
    rank = []
    tokens = set()
    for entry in value:
        if not isinstance(entry, Mapping) or set(entry) != {"emoji", "count"}:
            raise ValueError("Invalid emoji entry")
        token = entry["emoji"]
        if not isinstance(token, str) or token in tokens:
            raise ValueError("Invalid or repeated emoji")
        custom = CUSTOM_EMOJI_PATTERN.fullmatch(token)
        if not emoji.is_emoji(token) and not (custom and is_discord_id(int(custom["id"]))):
            raise ValueError("Invalid emoji token")
        tokens.add(token)
        rank.append((-_count(entry["count"], minimum=1), token))
    if rank != sorted(rank):
        raise ValueError("Invalid emoji ranking")


def _validate_reply_partners(value: object, member_id: int, replies: int) -> None:
    if not isinstance(value, list) or len(value) > 3:
        raise ValueError("Invalid top reply partners")
    rank = []
    ids = set()
    for entry in value:
        if not isinstance(entry, Mapping) or set(entry) != {"member_id", "count"}:
            raise ValueError("Invalid reply partner entry")
        partner_id = entry["member_id"]
        if not is_discord_id(partner_id) or partner_id == member_id or partner_id in ids:
            raise ValueError("Invalid or repeated reply partner")
        ids.add(partner_id)
        rank.append((-_count(entry["count"], minimum=1), partner_id))
    if sum(-count for count, _ in rank) > replies or rank != sorted(rank):
        raise ValueError("Invalid reply partner ranking")


def validate_member(document: Mapping[str, object], data_through: date) -> None:
    """Reject unusable aggregate rows with ValueError."""
    if not MEMBER_FIELDS <= document.keys() or not is_discord_id(document["member_id"]):
        raise ValueError("Missing aggregate fields or invalid member ID")

    total = _count(document["message_count"], minimum=1)
    days = _count(document["active_days"], minimum=1)
    streak = _count(document["longest_streak_days"], minimum=1)
    peak_count = _count(document["peak_count"], minimum=1)
    first = parse_date(document["first_active_date"])
    last = parse_date(document["last_active_date"])
    peak = parse_date(document["peak_date"])
    if not FIRST_DAY <= first <= peak <= last <= data_through <= LAST_DAY:
        raise ValueError("Invalid active dates")
    if not streak <= days <= min((last - first).days + 1, total):
        raise ValueError("Invalid active days or streak")
    if not peak_count <= total or _count(document["busiest_hour"]) > 23:
        raise ValueError("Invalid peak activity")

    monthly = _validate_histogram(document["monthly_counts"], 12, total)
    if any(monthly[: first.month - 1]) or any(monthly[last.month :]):
        raise ValueError("Monthly activity falls outside the active dates")
    _validate_histogram(document["weekday_counts"], 7, total)
    _validate_channels(document["top_channels"], total)
    if "longest_messages" in document:
        _validate_longest_messages(document["longest_messages"], total, first, last)
    for field in ("photo_count", *_CONTENT_LABELS):
        if field in document:
            _count(document[field])
    replies = _count(document["reply_count"]) if "reply_count" in document else total
    if replies > total:
        raise ValueError("Reply count exceeds the message total")
    if "top_emojis" in document:
        _validate_emojis(document["top_emojis"])
    if "top_reply_partners" in document:
        _validate_reply_partners(document["top_reply_partners"], document["member_id"], replies)
