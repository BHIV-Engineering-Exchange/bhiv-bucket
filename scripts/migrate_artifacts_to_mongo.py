"""
Migrate append-only JSONL artifact log into MongoDB Atlas.

Reads `artifact_log.jsonl` line by line, validates each record's hash and
parent_hash chain before inserting, preserves original hashes, and skips
existing `artifact_id` values (idempotent). Never modifies `artifact_log.jsonl`.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from services.mongo_append_only_storage import MongoAppendOnlyStorage


def migrate_jsonl_to_mongo(
    storage_dir: Path,
    storage: Optional[MongoAppendOnlyStorage] = None,
    dry_run: bool = False,
    reset_chain_state: bool = False,
) -> Dict[str, int]:
    log_file = storage_dir / "artifact_log.jsonl"
    if not log_file.exists():
        raise FileNotFoundError(f"Artifact log not found: {log_file}")

    if not dry_run and storage is None:
        storage = MongoAppendOnlyStorage()

    helper = storage or MongoAppendOnlyStorage.__new__(MongoAppendOnlyStorage)

    inserted = 0
    skipped = 0
    failed = 0
    previous_hash: Optional[str] = None
    sequence = 0

    with log_file.open("r", encoding="utf-8") as f:
        for line_num, raw_line in enumerate(f, 1):
            line = raw_line.strip()
            if not line:
                continue

            try:
                entry = json.loads(line)
            except json.JSONDecodeError as exc:
                failed += 1
                raise ValueError(f"Line {line_num}: Invalid JSON - {exc}") from exc

            artifact = entry["artifact"] if isinstance(entry, dict) and isinstance(entry.get("artifact"), dict) else entry
            stored_hash = entry.get("hash") if isinstance(entry, dict) else None
            if not stored_hash:
                failed += 1
                raise ValueError(f"Line {line_num}: Missing stored hash")

            computed_hash = helper.compute_hash(artifact)
            if stored_hash != computed_hash:
                failed += 1
                raise ValueError(
                    f"Line {line_num}: Hash mismatch for {artifact.get('artifact_id')}. "
                    f"Stored: {stored_hash}, Computed: {computed_hash}"
                )

            sequence += 1
            if sequence == 1:
                if artifact.get("parent_hash") is not None:
                    failed += 1
                    raise ValueError(f"Line {line_num}: First artifact must not have parent_hash")
            else:
                if artifact.get("parent_hash") != previous_hash:
                    failed += 1
                    raise ValueError(
                        f"Line {line_num}: Parent hash mismatch. "
                        f"Expected: {previous_hash}, Got: {artifact.get('parent_hash')}"
                    )

            previous_hash = stored_hash

            if dry_run:
                inserted += 1
                continue

            artifact_id = artifact["artifact_id"]
            if storage.collection.find_one({"artifact_id": artifact_id}, {"_id": 1}) is not None:
                skipped += 1
                continue

            doc = storage._build_document(artifact, stored_hash, sequence)
            storage.collection.insert_one(doc)
            inserted += 1

    if not dry_run and storage is not None and sequence > 0:
        existing_state = storage.chain_state_collection.find_one({"_id": "artifact_chain"})
        should_update = (
            reset_chain_state
            or existing_state is None
            or existing_state.get("artifact_count", 0) == 0
        )
        if should_update:
            storage.chain_state_collection.update_one(
                {"_id": "artifact_chain"},
                {
                    "$set": {
                        "last_hash": previous_hash,
                        "artifact_count": sequence,
                        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
                    }
                },
                upsert=True,
            )

    return {"inserted": inserted, "skipped": skipped, "failed": failed, "total": sequence}


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate BHIV Bucket JSONL artifacts to MongoDB Atlas.")
    parser.add_argument(
        "--path",
        default=os.getenv("BHIV_ARTIFACT_PATH", "data/artifacts"),
        help="Directory containing artifact_log.jsonl (defaults to BHIV_ARTIFACT_PATH or data/artifacts)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate log without writing to MongoDB")
    parser.add_argument(
        "--reset-chain-state",
        action="store_true",
        help="Overwrite MongoDB chain_state with the migrated log head and count",
    )
    args = parser.parse_args()

    summary = migrate_jsonl_to_mongo(
        storage_dir=Path(args.path),
        dry_run=args.dry_run,
        reset_chain_state=args.reset_chain_state,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
