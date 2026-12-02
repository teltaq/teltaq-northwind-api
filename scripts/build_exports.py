"""Build the importable files in exports/ from readable sources. Standard library only.

    python scripts/build_exports.py           write exports/*.teltaq.json
    python scripts/build_exports.py --check   fail if exports/ is out of date (CI)
    python scripts/build_exports.py --base-url https://your-host   personal copies in my-exports/ (git-ignored)

Sources:
* every tools/<name>/ becomes ``exports/tool-<name>.teltaq.json`` (one code tool);
* every bundles/<name>.json is ``{"kind": ..., "requires": {...}, "blueprint": {...}}``, where an entry
  ``{"$tool": "<name>"}`` in ``blueprint.tools`` is replaced by that tool folder's definition, and
  ``{{BASE_URL}}`` / ``{{HOST}}`` by the server's address (``DEFAULT_BASE_URL`` unless ``--base-url``).

The output is Teltaq's export format, version 1: canonical JSON (sorted keys, no spaces) with a SHA-256
of the blueprint, exactly as Teltaq writes it. Import a file in Teltaq with Import on the Build with AI page.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import urllib.parse
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "exports")
EXPORTED_AT = "2026-12-02T00:00:00Z"  # fixed, so rebuilding changes nothing unless a source does
APP_VERSION = "samples"
DEFAULT_BASE_URL = "https://northwind.example.com"


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def file_name(kind: str, title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or kind
    return f"{kind}-{slug}.teltaq.json"


def code_tool(name: str) -> Dict[str, Any]:
    folder = os.path.join(ROOT, "tools", name)
    with open(os.path.join(folder, "tool.json"), encoding="utf-8") as fh:
        spec = json.load(fh)
    with open(os.path.join(folder, spec["source"]), encoding="utf-8") as fh:
        source = fh.read()
    tool = {"key": name[:24], "source": "code", "name": spec["name"], "description": spec["description"],
            "language": spec["language"], "source_code": source, "input_schema": spec["input_schema"],
            "output_schema": spec["output_schema"]}
    if spec.get("manifest"):
        tool["manifest"] = spec["manifest"]
    return tool


def features_for(tools: List[Dict[str, Any]]) -> List[str]:
    return ["code_tools"] if any(t.get("source") == "code" for t in tools) else []


def envelope(kind: str, blueprint: Dict[str, Any], requires: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "format": "teltaq.export",
        "format_version": 1,
        "exported_at": EXPORTED_AT,
        "app_version": APP_VERSION,
        "kind": kind,
        "title": blueprint["title"],
        "requires": {"features": sorted(requires.get("features", [])), "listings": sorted(requires.get("listings", []))},
        "blueprint": blueprint,
        "sha256": hashlib.sha256(canonical(blueprint).encode("utf-8")).hexdigest(),
    }


def fill(value: Any, base_url: str) -> Any:
    """Replace {{BASE_URL}} and {{HOST}} everywhere in a bundle."""
    host = urllib.parse.urlsplit(base_url).hostname or ""
    text = json.dumps(value).replace("{{BASE_URL}}", base_url.rstrip("/")).replace("{{HOST}}", host)
    return json.loads(text)


def build(base_url: str = DEFAULT_BASE_URL) -> Dict[str, bytes]:
    files: Dict[str, bytes] = {}
    tools_dir = os.path.join(ROOT, "tools")
    for name in sorted(os.listdir(tools_dir)) if os.path.isdir(tools_dir) else []:
        if not os.path.isfile(os.path.join(tools_dir, name, "tool.json")):
            continue
        tool = code_tool(name)
        bp = {"title": name.replace("_", " ").capitalize(), "summary": tool["description"], "tools": [tool]}
        env = envelope("tool", bp, {"features": features_for([tool])})
        files[f"tool-{name.replace('_', '-')}.teltaq.json"] = (canonical(env) + "\n").encode("utf-8")
    bundles_dir = os.path.join(ROOT, "bundles")
    for name in sorted(os.listdir(bundles_dir)) if os.path.isdir(bundles_dir) else []:
        if not name.endswith(".json"):
            continue
        with open(os.path.join(bundles_dir, name), encoding="utf-8") as fh:
            source = fill(json.load(fh), base_url)
        bp = source["blueprint"]
        bp["tools"] = [code_tool(t["$tool"]) if "$tool" in t else t for t in bp.get("tools", [])]
        env = envelope(source["kind"], bp, source.get("requires", {}))
        files[file_name(source["kind"], bp["title"])] = (canonical(env) + "\n").encode("utf-8")
    return files


def main() -> int:
    if "--base-url" in sys.argv:
        base_url = sys.argv[sys.argv.index("--base-url") + 1]
        if not base_url.startswith("https://"):
            print("--base-url must be an https:// address Teltaq can reach")
            return 2
        mine = os.path.join(ROOT, "my-exports")
        os.makedirs(mine, exist_ok=True)
        for f, data in build(base_url).items():
            if not f.startswith("tool-"):
                with open(os.path.join(mine, f), "wb") as fh:
                    fh.write(data)
                print(f"wrote my-exports/{f}")
        return 0
    files = build()
    os.makedirs(OUT, exist_ok=True)
    existing = {f for f in os.listdir(OUT) if f.endswith(".teltaq.json")}
    if "--check" in sys.argv:
        stale = sorted(f for f, data in files.items()
                       if not os.path.exists(os.path.join(OUT, f)) or open(os.path.join(OUT, f), "rb").read() != data)
        extra = sorted(existing - set(files))
        for f in stale:
            print(f"out of date: exports/{f}")
        for f in extra:
            print(f"no source for: exports/{f}")
        if stale or extra:
            print("Run: python scripts/build_exports.py")
            return 1
        print(f"{len(files)} export file(s) up to date")
        return 0
    for f in existing - set(files):
        os.remove(os.path.join(OUT, f))
    for f, data in files.items():
        with open(os.path.join(OUT, f), "wb") as fh:
            fh.write(data)
    print(f"wrote {len(files)} file(s) to exports/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
