"""Unit tests for MongoAppendOnlyStorage and JSONL-to-Mongo migration."""

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from pymongo.errors import DuplicateKeyError

from scripts.migrate_artifacts_to_mongo import migrate_jsonl_to_mongo
from services.append_only_storage import AppendOnlyStorage
from services.mongo_append_only_storage import MongoAppendOnlyStorage


class _InMemoryCursor:
    def __init__(self, docs, projection=None):
        self._docs = list(docs)
        self._projection = projection

    def sort(self, key, direction):
        self._docs.sort(key=lambda d: d.get(key, 0), reverse=(direction < 0))
        return self

    def skip(self, n):
        self._docs = self._docs[n:]
        return self

    def limit(self, n):
        self._docs = self._docs[:n]
        return self

    def __iter__(self):
        for doc in self._docs:
            if self._projection and "artifact" in self._projection and len(self._projection) == 2:
                yield {"artifact": doc["artifact"]}
            else:
                yield dict(doc)


class _InMemoryCollection:
    def __init__(self):
        self.docs = []
        self.indexes = []

    def create_index(self, keys, unique=False, name=None):
        self.indexes.append((keys, unique, name))

    def find_one(self, query, projection=None, session=None):
        for doc in self.docs:
            if all(doc.get(k) == v for k, v in query.items()):
                if projection and "artifact" in projection and len(projection) == 2:
                    return {"artifact": doc["artifact"]}
                return dict(doc)
        return None

    def insert_one(self, doc, session=None):
        for existing in self.docs:
            if "artifact_id" in doc and existing.get("artifact_id") == doc["artifact_id"]:
                raise DuplicateKeyError("duplicate artifact_id")
            if "sequence" in doc and existing.get("sequence") == doc["sequence"]:
                raise DuplicateKeyError("duplicate sequence")
            if "_id" in doc and existing.get("_id") == doc["_id"]:
                raise DuplicateKeyError("duplicate _id")
        self.docs.append(dict(doc))
        return SimpleNamespace(inserted_id=doc.get("_id", len(self.docs)))

    def update_one(self, query, update, upsert=False, session=None):
        for doc in self.docs:
            if all(doc.get(k) == v for k, v in query.items()):
                doc.update(update.get("$set", {}))
                return
        if upsert:
            new_doc = dict(query)
            new_doc.update(update.get("$set", {}))
            self.docs.append(new_doc)

    def find(self, query, projection=None):
        matched = [d for d in self.docs if all(d.get(k) == v for k, v in query.items())]
        return _InMemoryCursor(matched, projection)


class _FakeSession:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def start_transaction(self):
        return self


class _FakeDB:
    def __init__(self):
        self.collections = {"artifacts": _InMemoryCollection(), "chain_state": _InMemoryCollection()}

    def __getitem__(self, name):
        return self.collections.setdefault(name, _InMemoryCollection())

    def command(self, cmd, name):
        if cmd == "collStats":
            return {"size": len(self.collections[name].docs) * 512}
        return {}


class _FakeClient:
    def __init__(self):
        self.dbs = {"workflow_ai": _FakeDB()}

    def __getitem__(self, name):
        return self.dbs.setdefault(name, _FakeDB())

    def start_session(self):
        return _FakeSession()


def _art(aid, parent_hash=None, trace_id="trace-1"):
    return {
        "artifact_id": aid,
        "trace_id": trace_id,
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_version": "1.0.0",
        "source_module_id": "test.module",
        "artifact_type": "truth_event",
        "parent_hash": parent_hash,
        "payload": {"k": aid},
    }


def test_mongo_store_read_list_validate_and_duplicate():
    store = MongoAppendOnlyStorage(client=_FakeClient())
    r1 = store.store_artifact(_art("M1"))
    assert r1["parent_hash"] is None

    r2 = store.store_artifact(_art("M2", parent_hash=r1["hash"]))
    assert r2["parent_hash"] == r1["hash"]

    assert store.get_artifact("M1")["artifact_id"] == "M1"
    assert len(store.get_artifacts_by_trace_id("trace-1")) == 2
    listed = store.list_artifacts(limit=10, offset=0)
    assert listed["total"] == 2
    assert [a["artifact_id"] for a in listed["artifacts"]] == ["M1", "M2"]

    ok, errs = store.validate_chain_integrity()
    assert ok is True and errs == []

    stats = store.get_storage_stats()
    assert stats["storage_path"] == "mongodb"
    assert stats["artifact_count"] == 2

    with pytest.raises(ValueError, match="Duplicate artifact_id"):
        store.store_artifact(_art("M1", parent_hash=r2["hash"]))


def test_migration_script_from_jsonl_to_mongo(tmp_path: Path):
    file_store = AppendOnlyStorage(storage_path=str(tmp_path))
    r1 = file_store.store_artifact(_art("F1"))
    file_store.store_artifact(_art("F2", parent_hash=r1["hash"]))

    mongo_store = MongoAppendOnlyStorage(client=_FakeClient())
    dry = migrate_jsonl_to_mongo(tmp_path, storage=mongo_store, dry_run=True)
    assert dry == {"inserted": 2, "skipped": 0, "failed": 0, "total": 2}
    assert mongo_store.get_chain_state()["artifact_count"] == 0

    res = migrate_jsonl_to_mongo(tmp_path, storage=mongo_store, dry_run=False)
    assert res == {"inserted": 2, "skipped": 0, "failed": 0, "total": 2}
    assert mongo_store.get_chain_state()["artifact_count"] == 2

    # Idempotent re-run skips existing artifacts
    res2 = migrate_jsonl_to_mongo(tmp_path, storage=mongo_store, dry_run=False)
    assert res2 == {"inserted": 0, "skipped": 2, "failed": 0, "total": 2}

    ok, errs = mongo_store.validate_chain_integrity()
    assert ok is True and errs == []
