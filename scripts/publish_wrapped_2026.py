"""Validate and publish a full guild's aggregate 2026 Wrapped snapshot."""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from pymongo import ASCENDING
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cogs.wrapped_up._wrapped_2026_data import (
    FIRST_DAY,
    LAST_DAY,
    LEGACY_PUBLICATION_COLLECTION,
    MEMBER_COLLECTION,
    MEMBER_FIELDS,
    OPTIONAL_MEMBER_FIELDS,
    is_discord_id,
    parse_date,
    validate_member,
)

MEMBER_INDEX = "guild_run_member"


@dataclass(frozen=True)
class PublicationBatch:
    guild_id: int
    data_through: date
    members: tuple[dict[str, Any], ...]


def validate_batch(payload: object) -> PublicationBatch:
    """Check the entire lake batch before creating any MongoDB records."""
    if not isinstance(payload, dict) or set(payload) != {"guild_id", "data_through", "members"}:
        raise ValueError("Expected a batch with guild_id, data_through, and members.")

    guild_id = payload["guild_id"]
    if not is_discord_id(guild_id):
        raise ValueError("guild_id must be a positive Discord ID integer.")
    data_through = parse_date(payload["data_through"])
    if not FIRST_DAY <= data_through <= LAST_DAY:
        raise ValueError("data_through must be a date within 2026.")

    members = payload["members"]
    if not isinstance(members, list):
        raise ValueError("members must be a JSON array.")
    seen = set()
    for index, member in enumerate(members, start=1):
        if (
            not isinstance(member, dict)
            or not member.keys() <= (MEMBER_FIELDS | OPTIONAL_MEMBER_FIELDS)
        ):
            raise ValueError(f"Member row {index} must contain only aggregate fields.")
        try:
            validate_member(member, data_through)
        except ValueError as error:
            raise ValueError(f"Member row {index}: {error}") from error
        member_id = member["member_id"]
        if member_id in seen:
            raise ValueError(f"Member row {index} repeats a member ID.")
        seen.add(member_id)

    return PublicationBatch(guild_id, data_through, tuple(members))


def publish_batch(database: Database[dict[str, Any]], batch: PublicationBatch) -> bool:
    """Publish a validated snapshot, or return False if its cutoff is already covered."""
    wrapped = database[MEMBER_COLLECTION]
    data_through = batch.data_through.isoformat()
    guild_key = {"_id": batch.guild_id}
    publication_fields = {"data_through": 1, "is_final": 1}
    publication = wrapped.find_one(guild_key, publication_fields)
    if publication is None:
        publication = database[LEGACY_PUBLICATION_COLLECTION].find_one(
            guild_key, publication_fields,
        )
    if publication is not None:
        published_through = publication.get("data_through")
        if publication.get("is_final") is True or (
            isinstance(published_through, str) and published_through >= data_through
        ):
            return False

    wrapped.create_index(
        [("guild_id", ASCENDING), ("run_id", ASCENDING), ("member_id", ASCENDING)],
        name=MEMBER_INDEX,
        unique=True,
    )
    run_id = uuid4().hex
    if batch.members:
        wrapped.insert_many(
            {**member, "guild_id": batch.guild_id, "run_id": run_id}
            for member in batch.members
        )

    pointer = {
        "_id": batch.guild_id,
        "guild_id": batch.guild_id,
        "run_id": run_id,
        "data_through": data_through,
        "published_at": datetime.now(timezone.utc),
        "is_final": batch.data_through == LAST_DAY,
    }
    older = {
        "_id": batch.guild_id,
        "data_through": {"$lt": data_through},
        "is_final": {"$ne": True},
    }
    try:
        wrapped.replace_one(older, pointer, upsert=True)
    except DuplicateKeyError:
        # A concurrent first publish may still be older than this batch.
        return wrapped.replace_one(older, pointer).matched_count == 1
    return True


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", help="Aggregate batch JSON file, or - for standard input.")
    parser.add_argument("--apply", action="store_true", help="Publish after validation.")
    args = parser.parse_args(argv)
    try:
        if args.batch == "-":
            payload = json.load(sys.stdin)
        else:
            with Path(args.batch).open(encoding="utf-8") as source:
                payload = json.load(source)
        batch = validate_batch(payload)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    status = "Validated"
    if args.apply:
        try:
            from db import db

            status = "Published" if publish_batch(db, batch) else "Skipped existing publication"
        except PyMongoError as error:
            parser.exit(1, f"Wrapped publication failed ({type(error).__name__}).\n")
    print(f"{status} through {batch.data_through.isoformat()} ({len(batch.members)} member rows).")


if __name__ == "__main__":
    main()
