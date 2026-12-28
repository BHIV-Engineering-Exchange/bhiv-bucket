"""Live probe of all FastAPI operations listed in the OpenAPI schema.

Run against a local Bucket instance started with isolated storage:
  python scripts/live_probe_endpoints.py http://127.0.0.1:8099
"""
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8099"
OUT = Path(".tmp_endpoint_check")
OUT.mkdir(parents=True, exist_ok=True)

ADMIN_HEADERS = {}


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve(schema, spec):
    if not isinstance(schema, dict):
        return {}
    if "$ref" in schema:
        name = schema["$ref"].split("/")[-1]
        return spec["components"]["schemas"].get(name, {})
    if "anyOf" in schema:
        opts = [s for s in schema["anyOf"] if s.get("type") != "null"] or schema["anyOf"]
        return resolve(opts[0], spec)
    return schema


def sample_value(name, schema, spec, ctx):
    schema = resolve(schema, spec)
    if "default" in schema:
        return schema["default"]
    if "enum" in schema and schema["enum"]:
        return schema["enum"][0]
    t = schema.get("type")
    if t == "string":
        key = (name or "").lower()
        if "timestamp" in key:
            return now_iso()
        if key == "schema_version":
            return "1.0.0"
        if key == "integration_id":
            return "bhiv_core"
        if key in ("requester_id", "source_module_id"):
            return ctx.get("requester_id", "core_service")
        if key == "artifact_id":
            return ctx.get("artifact_id", "probe-artifact")
        if key == "trace_id":
            return ctx.get("trace_id", "probe-trace")
        if "email" in key:
            return "probe@example.com"
        if "date" in key or "deadline" in key:
            return now_iso()[:10]
        return "probe"
    if t == "integer":
        return schema.get("minimum", 1) if isinstance(schema.get("minimum"), int) else 1
    if t == "number":
        return 1.0
    if t == "boolean":
        return False
    if t == "array":
        item = schema.get("items", {})
        return [sample_value(name, item, spec, ctx)]
    if t == "object" or "properties" in schema:
        return build_object(schema, spec, ctx)
    return "probe"


def build_object(schema, spec, ctx):
    schema = resolve(schema, spec)
    props = schema.get("properties", {})
    required = schema.get("required", [])
    out = {}
    for key in required:
        out[key] = sample_value(key, props.get(key, {}), spec, ctx)
    return out


def make_artifact(ctx, parent_hash=None):
    art = {
        "artifact_id": f"probe-{uuid.uuid4().hex[:12]}",
        "trace_id": f"probe-trace-{uuid.uuid4().hex[:8]}",
        "timestamp_utc": now_iso(),
        "schema_version": "1.0.0",
        "source_module_id": "endpoint_probe",
        "artifact_type": "probe_test",
        "parent_hash": parent_hash,
        "payload": {"probe": True, "ts": now_iso()},
    }
    return art


def latest_hash(session):
    r = session.get(f"{BASE}/bucket/latest-hash", timeout=15)
    r.raise_for_status()
    return r.json().get("last_hash")


def make_body(method, path, spec, ctx):
    op = spec["paths"][path][method.lower()]
    rb = op.get("requestBody")
    if not rb:
        return None
    content = rb["content"]
    if "application/json" not in content:
        return None
    schema = content["application/json"].get("schema", {})

    if path == "/run-agent":
        return {"agent_name": "probe-missing-agent", "input_data": {}}
    if path == "/run-basket":
        return {}
    if path == "/create-basket":
        return {"name": ""}
    if path == "/basic-query":
        return {"user_input": "probe health question"}
    if path in ("/adaptive-query", "/enhanced-query"):
        return {"user_input": "probe health question", "enable_learning": False}
    if path == "/bucket/artifact":
        return make_artifact(ctx, ctx.get("head"))
    if path == "/bucket/artifacts/write":
        parent = ctx.get("head")
        art = make_artifact(ctx, parent)
        return {
            "requester_id": "core_service",
            "integration_id": "bhiv_core",
            "artifact": art,
        }
    if path == "/bucket/artifacts/read":
        return {
            "requester_id": "core_service",
            "integration_id": "bhiv_core",
            "artifact_id": ctx.get("artifact_id", "probe-missing"),
        }
    if path == "/bucket/artifacts/query":
        return {"requester_id": "core_service", "integration_id": "bhiv_core", "limit": 10}
    if path == "/bucket/audit/read":
        return {"requester_id": "core_service", "integration_id": "bhiv_core", "limit": 10}
    if path in ("/bucket/compute-hash", "/bucket/validate-structure"):
        return make_artifact(ctx, ctx.get("head"))
    if path == "/audit/log":
        return {"data_before": None, "data_after": {"probe": True}}
    return sample_value("body", schema, spec, ctx) if schema else {}


PATH_DEFAULTS = {
    "artifact_id": "probe-missing-artifact",
    "basket_name": "probe-non-existent-basket",
    "execution_id": "probe-exec",
    "agent_name": "probe-agent",
    "requester_id": "core_service",
    "artifact_class": "evidence",
    "collection": "artifacts",
    "item_name": "probe",
    "principle_number": "1",
    "limit_name": "max_artifacts",
    "section_name": "integration_scope",
    "integration_id": "bhiv_core",
    "violation_type": "unauthorized_access",
    "severity": "low",
    "channel": "artifact_write",
}


def fill_path(path, ctx):
    out = path
    for key, val in PATH_DEFAULTS.items():
        token = "{" + key + "}"
        if token in out:
            if key == "artifact_id":
                val = ctx.get("artifact_id", val)
            out = out.replace(token, str(val))
    return out


def fill_query(op, ctx):
    params = {}
    for p in op.get("parameters", []) or []:
        if p.get("in") != "query" or not p.get("required"):
            continue
        name = p["name"]
        sch = p.get("schema", {})
        val = sample_value(name, sch, ctx["spec"], ctx)
        if sch.get("type") == "array":
            val = ["evidence"]
        params[name] = val
    return params


def summarize_response(resp):
    try:
        body = resp.json()
    except Exception:
        return resp.text[:300]
    if isinstance(body, dict):
        detail = body.get("detail")
        if isinstance(detail, dict):
            detail = detail.get("message") or json.dumps(detail)[:200]
        if detail:
            return str(detail)[:300]
        if "data" in body and isinstance(body["data"], dict):
            return "success data keys=" + ",".join(body["data"].keys())
        return "keys=" + ",".join(list(body.keys())[:8])
    return str(body)[:300]


def main():
    session = requests.Session()
    spec = json.loads((OUT / "openapi.json").read_text(encoding="utf-8"))
    head = latest_hash(session)
    ctx = {"spec": spec, "head": head, "requester_id": "core_service"}

    # Seed one reference artifact through the strict contract write path.
    seed_art = make_artifact(ctx, head)
    seed_resp = session.post(
        f"{BASE}/bucket/artifacts/write",
        json={"requester_id": "core_service", "integration_id": "bhiv_core", "artifact": seed_art},
        timeout=20,
    )
    seed_data = {}
    try:
        seed_data = seed_resp.json()
    except Exception:
        pass
    artifact_id = (seed_data.get("data") or {}).get("artifact_id") or seed_art["artifact_id"]
    ctx["artifact_id"] = artifact_id
    ctx["trace_id"] = seed_art["trace_id"]
    ctx["head"] = latest_hash(session)

    endpoints = []
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            endpoints.append((method.upper(), path, op))

    results = []
    for method, path, op in endpoints:
        # Refresh chain head for write endpoints so parent_hash is valid.
        if path in ("/bucket/artifact", "/bucket/artifacts/write", "/bucket/compute-hash", "/bucket/validate-structure"):
            ctx["head"] = latest_hash(session)
        url = BASE + fill_path(path, ctx)
        params = fill_query(op, ctx)
        body = make_body(method, path, spec, ctx)
        started = time.time()
        try:
            resp = session.request(method, url, params=params, json=body, timeout=30)
            ms = round((time.time() - started) * 1000, 1)
            status = resp.status_code
            summary = summarize_response(resp)
            error_flag = status >= 500
        except Exception as e:
            ms = round((time.time() - started) * 1000, 1)
            status = -1
            summary = f"EXCEPTION {type(e).__name__}: {e}"[:300]
            error_flag = True
        results.append({
            "method": method,
            "path": path,
            "url": url,
            "query": params,
            "status": status,
            "ms": ms,
            "ok": 200 <= status < 300,
            "server_error": error_flag,
            "summary": summary,
            "auth_security": op.get("security"),
        })
        flag = "ERR" if error_flag else ("OK" if 200 <= status < 300 else "4xx")
        print(f"{flag:3} {status:3} {ms:7.1f}ms {method:6} {path} :: {summary[:120]}")

    counts = {}
    for r in results:
        key = "2xx" if 200 <= r["status"] < 300 else ("5xx" if r["status"] >= 500 else ("4xx" if r["status"] >= 400 else "exception"))
        counts[key] = counts.get(key, 0) + 1

    output = {
        "base": BASE,
        "executed_at": now_iso(),
        "seed_write_status": seed_resp.status_code,
        "seed_artifact_id": artifact_id,
        "total": len(results),
        "counts": counts,
        "no_auth_declared": sum(1 for r in results if not r["auth_security"] and not any(
            p.get("in") in ("header",) and p.get("name", "").lower() in ("authorization", "x-api-key")
            for p in (spec["paths"][r["path"]][r["method"].lower()].get("parameters") or [])
        )),
        "results": results,
    }
    (OUT / "live_probe_results.json").write_text(json.dumps(output, indent=2), encoding="utf-8")
    print("\nSUMMARY:", json.dumps({k: v for k, v in output.items() if k != "results"}))


if __name__ == "__main__":
    main()
