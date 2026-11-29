"""One-way, repeatable migration for an explicitly supplied legacy users.json.

This utility never prints names, emails, password hashes, or search contents.
It imports only pre-hashed credentials and valid user-owned records; it never
reads Git history or recreates account records from old commits.
"""

import argparse
import json
import math
import re
import uuid
from pathlib import Path

from sqlalchemy import func, select

from database import SavedPlace, SearchHistory, User, session_scope

HASH_RE = re.compile(r"^(?:scrypt:\d+:\d+:\d+\$[^$]+\$[^$]+|pbkdf2:[^:]+:\d+\$[^$]+\$[^$]+|[a-fA-F0-9]{64})$")


def migrate(path: Path, database_url: str) -> dict:
    if not path.exists():
        return {"source_found": False, "users_imported": 0, "users_skipped": 0,
                "places_imported": 0, "searches_imported": 0, "routes_skipped": 0}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Legacy store must contain a JSON object.")
    counts = {"source_found": True, "users_imported": 0, "users_skipped": 0,
              "places_imported": 0, "searches_imported": 0, "routes_skipped": 0}
    with session_scope(database_url) as dbs:
        for email_key, record in payload.items():
            if not isinstance(record, dict):
                counts["users_skipped"] += 1
                continue
            email = str(record.get("email") or email_key).strip().casefold()
            password_hash = record.get("pw_hash")
            if not email or not isinstance(password_hash, str) or not HASH_RE.fullmatch(password_hash):
                counts["users_skipped"] += 1
                continue
            existing = dbs.scalar(select(User).where(func.lower(User.email) == email))
            if existing:
                counts["users_skipped"] += 1
                continue
            user = User(id=uuid.uuid4(), full_name=str(record.get("name") or "SafeYatra user")[:120],
                        email=email, password_hash=password_hash)
            dbs.add(user)
            dbs.flush()
            counts["users_imported"] += 1
            seen_places = set()
            for place in record.get("saved_places", []) if isinstance(record.get("saved_places", []), list) else []:
                if not isinstance(place, dict):
                    continue
                try:
                    name = str(place.get("name") or "").strip()[:160]
                    lat, lon = float(place.get("lat")), float(place.get("lon"))
                except (TypeError, ValueError):
                    continue
                key = (name.casefold(), lat, lon)
                if not name or not math.isfinite(lat) or not math.isfinite(lon) or not (-90 <= lat <= 90 and -180 <= lon <= 180) or key in seen_places:
                    continue
                seen_places.add(key)
                dbs.add(SavedPlace(id=uuid.uuid4(), user_id=user.id, name=name, latitude=lat, longitude=lon))
                counts["places_imported"] += 1
            seen_searches = set()
            searches = record.get("recent_searches", [])
            for query in searches if isinstance(searches, list) else []:
                if not isinstance(query, str):
                    continue
                query = query.strip()[:240]
                if query and query.casefold() not in seen_searches:
                    seen_searches.add(query.casefold())
                    dbs.add(SearchHistory(id=uuid.uuid4(), user_id=user.id, query=query))
                    counts["searches_imported"] += 1
            legacy_routes = record.get("saved_routes", [])
            counts["routes_skipped"] += len(legacy_routes) if isinstance(legacy_routes, list) else 0
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("legacy_file", type=Path, help="Path to the existing users.json file")
    args = parser.parse_args()
    from app import app
    import os
    database_url = os.environ.get("MIGRATION_DATABASE_URL") or app.config.get("DATABASE_URL")
    if not database_url:
        parser.error("Set MIGRATION_DATABASE_URL (recommended) or DATABASE_URL in the environment.")
    result = migrate(args.legacy_file, database_url)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
