"""Static audit of all FastAPI routes defined in main.py."""
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "main.py"
TARGET = ROOT / "docs" / "ENDPOINT_INVENTORY.json"

METHODS = {"get", "post", "put", "delete", "patch"}


def route_info(func, lineno_end, source_lines):
    method = None
    path = None
    for dec in func.decorator_list:
        if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
            if isinstance(dec.func.value, ast.Name) and dec.func.value.id == "app":
                if dec.func.attr in METHODS and dec.args:
                    method = dec.func.attr.upper()
                    arg = dec.args[0]
                    if isinstance(arg, ast.Constant):
                        path = arg.value
    if not path:
        return None

    calls = []
    for node in ast.walk(func):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name):
                calls.append(f.id)
            elif isinstance(f, ast.Attribute):
                parts = []
                cur = f
                while isinstance(cur, ast.Attribute):
                    parts.append(cur.attr)
                    cur = cur.value
                if isinstance(cur, ast.Name):
                    parts.append(cur.id)
                calls.append(".".join(reversed(parts)))

    body_lines = source_lines[func.lineno - 1:lineno_end]
    body_text = "\n".join(body_lines)
    params = [a.arg for a in func.args.args if a.arg not in ("self", "request")]

    known = {
        "store_artifact": any("store_artifact" in c for c in calls),
        "get_artifact": any("get_artifact" in c for c in calls),
        "list_artifacts": any("list_artifacts" in c for c in calls),
        "validate_replay": any("validate_replay" in c for c in calls),
        "validate_artifact_chain": any("validate_artifact_chain" in c for c in calls),
        "append_only_storage": any("append_only_storage" in c for c in calls),
        "mongo": any("mongo" in c.lower() for c in calls) or "mongo" in body_text.lower(),
        "redis": any("redis" in c.lower() for c in calls) or "redis" in body_text.lower(),
        "governance_gate": any("governance_gate" in c for c in calls),
        "audit_middleware": any("audit_middleware" in c for c in calls),
        "agent_runner": any("agent_runner" in c or "runner" in c for c in calls),
        "registry": any("registry" in c for c in calls),
    }

    risks = []
    low = (path or "").lower()
    if method in ("POST", "PUT", "DELETE", "PATCH"):
        if "validate" in low or "check" in low or "calculate" in low or "query" in low or "read" in low or "compute" in low:
            risks.append("compute/validation (read-only expected)")
        else:
            risks.append("may change state")
    return {
        "line": func.lineno,
        "end_line": lineno_end,
        "method": method,
        "path": path,
        "handler": func.name,
        "async": isinstance(func, ast.AsyncFunctionDef),
        "params": params,
        "calls": sorted(set(calls)),
        "uses": {k: v for k, v in known.items() if v},
        "risk": risks,
        "lines": lineno_end - func.lineno + 1,
    }


def main():
    text = SOURCE.read_text(encoding="utf-8")
    tree = ast.parse(text)
    source_lines = text.splitlines()
    routes = []
    seen = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            info = route_info(node, node.end_lineno, source_lines)
            if info:
                info["source"] = "main.py"
                routes.append(info)
                key = (info["method"], info["path"])
                seen.setdefault(key, []).append(info["line"])

    dups = {f"{m} {p}": lines for (m, p), lines in seen.items() if len(lines) > 1}
    prefixes = {}
    for r in routes:
        first = r["path"].split("/")[1] if "/" in r["path"] else r["path"]
        prefixes[first] = prefixes.get(first, 0) + 1

    result = {
        "file": str(SOURCE.relative_to(ROOT)),
        "total_routes": len(routes),
        "methods": {
            m: sum(1 for r in routes if r["method"] == m)
            for m in ("GET", "POST", "PUT", "DELETE", "PATCH")
        },
        "prefixes": dict(sorted(prefixes.items(), key=lambda kv: -kv[1])),
        "duplicates": dups,
        "routes": routes,
    }
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"routes={len(routes)} methods={result['methods']}")
    print("prefixes:", json.dumps(result["prefixes"]))
    print("duplicates:", json.dumps(dups))
    stubs = [r for r in routes if r["lines"] <= 4]
    print("very short handlers:", len(stubs))
    for r in stubs:
        print(f"  {r['line']} {r['method']} {r['path']} ({r['lines']} lines)")


if __name__ == "__main__":
    sys.exit(main())
