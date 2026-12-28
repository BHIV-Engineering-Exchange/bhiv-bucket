"""
MongoDB Atlas Append-Only Storage Service for BHIV Bucket
=========================================================

Provides an append-only, tamper-evident hash-chained artifact store backed by
MongoDB Atlas, matching the exact public interface of `AppendOnlyStorage`.
"""

import copy
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from pymongo import ASCENDING, MongoClient
from pymongo.errors import DuplicateKeyError, OperationFailure

from utils.logger import get_logger

logger = get_logger(__name__)


class MongoAppendOnlyStorage:
    """
    MongoDB-backed append-only artifact storage with hash chain integrity.

    Matches `AppendOnlyStorage` public constants and methods.
    """

    MAX_PAYLOAD_SIZE = 15 * 1024 * 1024  # 15MB (keeps full BSON doc < 16MB limit)
    REQUIRED_METADATA_FIELDS = [
        "artifact_id",
        "trace_id",
        "timestamp_utc",
        "schema_version",
        "source_module_id",
        "artifact_type",
    ]
    ALLOWED_ENVELOPE_FIELDS = [
        "artifact_id",
        "trace_id",
        "timestamp_utc",
        "schema_version",
        "source_module_id",
        "artifact_type",
        "parent_hash",
        "payload",
        "hash",
    ]
    CURRENT_SCHEMA_VERSION = "1.0.0"

    def __init__(
        self,
        mongo_uri: Optional[str] = None,
        db_name: Optional[str] = None,
        collection_name: Optional[str] = None,
        timeout_ms: Optional[int] = None,
        client: Optional[MongoClient] = None,
    ):
        uri = mongo_uri or os.getenv("MONGODB_URI")
        if client is None and not uri:
            raise ValueError("MONGODB_URI environment variable is required when BUCKET_STORAGE=mongo")

        self.db_name = db_name or os.getenv("MONGODB_DB", "workflow_ai")
        self.collection_name = collection_name or os.getenv("ARTIFACT_COLLECTION", "artifacts")
        self.timeout_ms = timeout_ms or int(os.getenv("MONGODB_TIMEOUT_MS", "5000"))

        self.client = client or MongoClient(uri, serverSelectionTimeoutMS=self.timeout_ms)
        self.db = self.client[self.db_name]
        self.collection = self.db[self.collection_name]
        self.chain_state_collection = self.db["chain_state"]

        self._ensure_indexes_and_chain_state()
        logger.info(
            f"MongoDB append-only storage initialized (db={self.db_name}, collection={self.collection_name})"
        )

    def _ensure_indexes_and_chain_state(self) -> None:
        """Create required indexes and initialize chain_state document if absent."""
        self.collection.create_index([("artifact_id", ASCENDING)], unique=True, name="uniq_artifact_id")
        self.collection.create_index([("sequence", ASCENDING)], unique=True, name="uniq_sequence")
        self.collection.create_index([("trace_id", ASCENDING)], name="idx_trace_id")

        if self.chain_state_collection.find_one({"_id": "artifact_chain"}) is None:
            self.chain_state_collection.insert_one(
                {
                    "_id": "artifact_chain",
                    "last_hash": None,
                    "artifact_count": 0,
                    "updated_at_utc": datetime.now(timezone.utc).isoformat(),
                }
            )

    def compute_hash(self, artifact: Dict) -> str:
        """Compute deterministic SHA256 hash of artifact (identical to AppendOnlyStorage)."""
        import hashlib
        import json

        hash_input = {
            "artifact_id": artifact.get("artifact_id"),
            "trace_id": artifact.get("trace_id"),
            "timestamp_utc": artifact.get("timestamp_utc"),
            "schema_version": artifact.get("schema_version"),
            "source_module_id": artifact.get("source_module_id"),
            "artifact_type": artifact.get("artifact_type"),
            "parent_hash": artifact.get("parent_hash"),
            "payload": artifact.get("payload"),
        }
        serialized = json.dumps(hash_input, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def _validate_basic_structure(self, artifact: Dict) -> Tuple[bool, Optional[str]]:
        import json

        for field in self.REQUIRED_METADATA_FIELDS:
            if field not in artifact:
                return False, f"Missing required field: {field}"

        for field in artifact.keys():
            if field not in self.ALLOWED_ENVELOPE_FIELDS:
                return False, f"Unknown envelope field: {field}. Schema drift detected."

        schema_version = artifact.get("schema_version")
        if schema_version != self.CURRENT_SCHEMA_VERSION:
            return False, f"Invalid schema version: {schema_version}. Expected: {self.CURRENT_SCHEMA_VERSION}"

        payload = artifact.get("payload")
        if payload:
            payload_size = len(json.dumps(payload).encode("utf-8"))
            if payload_size > self.MAX_PAYLOAD_SIZE:
                return False, f"Payload size {payload_size} exceeds limit {self.MAX_PAYLOAD_SIZE}"

        return True, None

    def _validate_parent_against_state(self, artifact: Dict, chain_state: Dict) -> Tuple[bool, Optional[str]]:
        if chain_state.get("artifact_count", 0) > 0:
            if "parent_hash" not in artifact:
                return False, "parent_hash required (not first artifact)"
            parent_hash = artifact.get("parent_hash")
            if parent_hash != chain_state.get("last_hash"):
                return False, f"Invalid parent_hash. Expected: {chain_state.get('last_hash')}, Got: {parent_hash}"
        else:
            if "parent_hash" in artifact and artifact["parent_hash"] is not None:
                return False, "First artifact must not have parent_hash"
        return True, None

    def validate_artifact_structure(self, artifact: Dict) -> Tuple[bool, Optional[str]]:
        """Validate artifact structure and parent_hash against current chain_state."""
        ok, err = self._validate_basic_structure(artifact)
        if not ok:
            return False, err
        chain_state = self.get_chain_state()
        return self._validate_parent_against_state(artifact, chain_state)

    def _build_document(self, artifact_copy: Dict, computed_hash: str, sequence: int) -> Dict[str, Any]:
        return {
            "sequence": sequence,
            "artifact_id": artifact_copy["artifact_id"],
            "trace_id": artifact_copy["trace_id"],
            "artifact_type": artifact_copy["artifact_type"],
            "source_module_id": artifact_copy["source_module_id"],
            "timestamp_utc": artifact_copy["timestamp_utc"],
            "artifact": artifact_copy,
            "hash": computed_hash,
            "stored_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    def _store_with_session(self, artifact_copy: Dict, computed_hash: str) -> None:
        with self.client.start_session() as session:
            with session.start_transaction():
                state = self.chain_state_collection.find_one({"_id": "artifact_chain"}, session=session) or {
                    "last_hash": None,
                    "artifact_count": 0,
                }
                ok, err = self._validate_parent_against_state(artifact_copy, state)
                if not ok:
                    raise ValueError(f"Artifact validation failed: {err}")

                if self.collection.find_one({"artifact_id": artifact_copy["artifact_id"]}, session=session) is not None:
                    raise ValueError(f"Duplicate artifact_id: {artifact_copy['artifact_id']}")

                next_seq = int(state.get("artifact_count", 0)) + 1
                doc = self._build_document(artifact_copy, computed_hash, next_seq)
                self.collection.insert_one(doc, session=session)
                self.chain_state_collection.update_one(
                    {"_id": "artifact_chain"},
                    {
                        "$set": {
                            "last_hash": computed_hash,
                            "artifact_count": next_seq,
                            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
                        }
                    },
                    upsert=True,
                    session=session,
                )

    def _store_without_transaction(self, artifact_copy: Dict, computed_hash: str) -> None:
        """Fallback for standalone MongoDB instances without replica-set transactions."""
        state = self.get_chain_state()
        ok, err = self._validate_parent_against_state(artifact_copy, state)
        if not ok:
            raise ValueError(f"Artifact validation failed: {err}")

        if self.collection.find_one({"artifact_id": artifact_copy["artifact_id"]}) is not None:
            raise ValueError(f"Duplicate artifact_id: {artifact_copy['artifact_id']}")

        next_seq = int(state.get("artifact_count", 0)) + 1
        doc = self._build_document(artifact_copy, computed_hash, next_seq)
        try:
            self.collection.insert_one(doc)
        except DuplicateKeyError as exc:
            raise ValueError(f"Duplicate artifact_id or sequence conflict: {exc}") from exc

        self.chain_state_collection.update_one(
            {"_id": "artifact_chain"},
            {
                "$set": {
                    "last_hash": computed_hash,
                    "artifact_count": next_seq,
                    "updated_at_utc": datetime.now(timezone.utc).isoformat(),
                }
            },
            upsert=True,
        )

    def store_artifact(self, artifact: Dict) -> Dict:
        """Store artifact atomically in MongoDB."""
        ok, err = self._validate_basic_structure(artifact)
        if not ok:
            logger.error(f"Artifact validation failed: {err}")
            raise ValueError(f"Artifact validation failed: {err}")

        artifact_copy = copy.deepcopy(artifact)
        artifact_copy.pop("hash", None)
        computed_hash = self.compute_hash(artifact_copy)

        try:
            self._store_with_session(artifact_copy, computed_hash)
        except OperationFailure as exc:
            # Standalone MongoDB without replica set raises OperationFailure on transactions
            if "Transaction" in str(exc) or exc.code in (20, 263):
                logger.warning("MongoDB transactions unsupported on this server; falling back to sequence-guarded insert")
                self._store_without_transaction(artifact_copy, computed_hash)
            else:
                raise ValueError(f"Failed to append artifact: {exc}") from exc
        except DuplicateKeyError as exc:
            raise ValueError(f"Duplicate artifact_id: {artifact_copy['artifact_id']}") from exc

        logger.info(f"Artifact {artifact_copy['artifact_id']} stored in MongoDB with hash {computed_hash}")
        return {
            "artifact": artifact_copy,
            "hash": computed_hash,
            "artifact_id": artifact_copy["artifact_id"],
            "parent_hash": artifact_copy.get("parent_hash"),
            "timestamp_utc": artifact_copy.get("timestamp_utc"),
        }

    def get_artifact(self, artifact_id: str) -> Optional[Dict]:
        """Retrieve stored artifact payload by artifact_id."""
        doc = self.collection.find_one({"artifact_id": artifact_id}, {"_id": 0, "artifact": 1})
        if not doc:
            logger.warning(f"Artifact not found: {artifact_id}")
            return None
        return doc.get("artifact")

    def get_artifacts_by_trace_id(self, trace_id: str) -> List[Dict]:
        """Return all stored artifacts for a trace_id ordered by sequence."""
        cursor = self.collection.find({"trace_id": trace_id}, {"_id": 0, "artifact": 1}).sort("sequence", ASCENDING)
        return [doc["artifact"] for doc in cursor if "artifact" in doc]

    def list_artifacts(self, limit: int = 100, offset: int = 0) -> Dict:
        """List artifacts in chronological (sequence) order."""
        cursor = (
            self.collection.find({}, {"_id": 0, "artifact": 1})
            .sort("sequence", ASCENDING)
            .skip(offset)
            .limit(limit)
        )
        artifacts = [doc["artifact"] for doc in cursor if "artifact" in doc]
        chain_state = self.get_chain_state()
        return {
            "artifacts": artifacts,
            "count": len(artifacts),
            "total": chain_state.get("artifact_count", 0),
            "offset": offset,
            "limit": limit,
        }

    def validate_chain_integrity(self) -> Tuple[bool, List[str]]:
        """Validate entire artifact chain integrity in sequence order."""
        errors: List[str] = []
        previous_hash = None
        expected_seq = 0

        cursor = self.collection.find({}, {"_id": 0, "sequence": 1, "artifact": 1, "hash": 1}).sort(
            "sequence", ASCENDING
        )
        for doc in cursor:
            expected_seq += 1
            seq = doc.get("sequence")
            artifact = doc.get("artifact") or {}
            stored_hash = doc.get("hash")

            if seq != expected_seq:
                errors.append(f"Sequence gap at {expected_seq}: found {seq}")

            computed_hash = self.compute_hash(artifact)
            if stored_hash != computed_hash:
                errors.append(
                    f"Sequence {seq}: Hash mismatch for {artifact.get('artifact_id')}. "
                    f"Stored: {stored_hash}, Computed: {computed_hash}"
                )

            if expected_seq == 1:
                if artifact.get("parent_hash") is not None:
                    errors.append(f"Sequence {seq}: First artifact has parent_hash")
            else:
                if artifact.get("parent_hash") != previous_hash:
                    errors.append(
                        f"Sequence {seq}: Parent hash mismatch. "
                        f"Expected: {previous_hash}, Got: {artifact.get('parent_hash')}"
                    )

            previous_hash = stored_hash

        return len(errors) == 0, errors

    def get_chain_state(self) -> Dict:
        """Get current chain state from MongoDB."""
        doc = self.chain_state_collection.find_one({"_id": "artifact_chain"}, {"_id": 0})
        if not doc:
            return {"last_hash": None, "artifact_count": 0}
        return {
            "last_hash": doc.get("last_hash"),
            "artifact_count": int(doc.get("artifact_count", 0) or 0),
        }

    def get_storage_stats(self) -> Dict:
        """Get MongoDB storage statistics."""
        chain_state = self.get_chain_state()
        size_bytes = 0
        try:
            stats = self.db.command("collStats", self.collection_name)
            size_bytes = int(stats.get("size", 0) or 0)
        except Exception:
            size_bytes = 0

        return {
            "artifact_count": chain_state["artifact_count"],
            "last_hash": chain_state["last_hash"],
            "log_file_size_bytes": size_bytes,
            "log_file_size_mb": round(size_bytes / (1024 * 1024), 2),
            "storage_path": "mongodb",
            "backend": "mongodb",
            "schema_version": self.CURRENT_SCHEMA_VERSION,
            "max_payload_size_mb": self.MAX_PAYLOAD_SIZE / (1024 * 1024),
        }
