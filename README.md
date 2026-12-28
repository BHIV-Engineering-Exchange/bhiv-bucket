# BHIV Bucket - Remote Access Guide

This document provides the necessary endpoints and instructions for remote integration with the BHIV Bucket.

## Public Access URL

The backend runs on a VM and is available at:

**`http://163.128.209.18:8012`**

All examples below use this base URL.

---

## Critical Endpoints

### 1. Get Latest Hash (Verification)

Used for SVACS bucket verification to retrieve the current head of the hash chain.

- **URL:** `GET /bucket/latest-hash`
- **Example:** `http://163.128.209.18:8012/bucket/latest-hash`
- **Response:**
  ```json
  {
    "last_hash": "...",
    "artifact_count": 123
  }
  ```

### 2. Write Artifact (Contract)

Standard endpoint for maritime signal ingestion and general artifact storage.

- **URL:** `POST /bucket/artifacts/write`
- **Headers:** `Content-Type: application/json`
- **Body Schema:**
  ```json
  {
    "requester_id": "core_service",
    "integration_id": "bhiv_core",
    "artifact": {
      "artifact_id": "unique-id",
      "timestamp_utc": "2026-05-15T12:00:00Z",
      "schema_version": "1.0.0",
      "source_module_id": "module-name",
      "artifact_type": "signal_ingestion",
      "parent_hash": "LAST_HASH_HERE",
      "payload": { ... }
    }
  }
  ```
- **Notes:**
  - `integration_id` must be an approved integration.
  - `parent_hash` must equal the current chain head. If it does not, the write is rejected.
  - Maximum payload size is 16 MB.

### 3. Read Artifact (Contract)

- **URL:** `POST /bucket/artifacts/read`
- **Headers:** `Content-Type: application/json`
- **Body Schema:**
  ```json
  {
    "requester_id": "core_service",
    "integration_id": "bhiv_core",
    "artifact_id": "unique-id"
  }
  ```

### 4. Health Check

Verify system status and connected services (MongoDB, Redis, storage).

- **URL:** `GET /health`
- **Example:** `http://163.128.209.18:8012/health`
- **Response fields:** `status`, `append_only_storage` (artifact count, last hash, log size), `services` (MongoDB, Redis, audit middleware), `guarantees`.

### 5. Storage Stats

- **URL:** `GET /bucket/storage-stats`
- **Example:** `http://163.128.209.18:8012/bucket/storage-stats`
- **Response:** artifact count, last hash, log file size, max payload size.

### 6. Chain State

- **URL:** `GET /bucket/chain-state`
- **Example:** `http://163.128.209.18:8012/bucket/chain-state`
- **Response:** current chain head, artifact count, last update time.

### 7. Validate Replay (Integrity Check)

Re-validates the full hash chain and detects tampering.

- **URL:** `POST /bucket/validate-replay`
- **Example:** `http://163.128.209.18:8012/bucket/validate-replay`
- **Response:** `valid: true` when the chain has no broken hashes or orphan artifacts.

### 8. Interactive API Documentation

Full documentation of all governance and storage endpoints.

- **URL:** `GET /docs`
- **Example:** `http://163.128.209.18:8012/docs`

---

## Governance & Security

- **Append-Only Enforcement:** All writes are immutable and cryptographically chained.
- **CORS:** Currently configured to allow all origins (`*`) for remote testing flexibility.
- **Sovereignty:** All hashes are server-computed; client-provided hashes are ignored for chain integrity.
- **Lineage:** Every artifact must point to the previous chain head through `parent_hash`.

---
*Created by Antigravity on behalf of Soham/Siddhesh.*
