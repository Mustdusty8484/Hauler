#!/usr/bin/env python3
"""Hauler - move Roblox assets you own to a new user or group via Open Cloud.

Downloads each asset, re-uploads it under the target creator, and writes an
old ID -> new ID table to mapping.json. Re-running skips anything already done.
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import NamedTuple, Optional

import requests
from dotenv import load_dotenv

BASE = "https://apis.roblox.com"
__version__ = "1.2.0"
REPO = "Mustdusty8484/Hauler"


class HaulError(Exception):
    pass


class SkipAsset(Exception):
    pass


class FileInfo(NamedTuple):
    asset_type: str
    ext: str
    content_type: str


def sniff(data: bytes) -> Optional[FileInfo]:
    """Work out what kind of file we downloaded from its first bytes."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return FileInfo("Decal", "png", "image/png")
    if data.startswith(b"\xff\xd8\xff"):
        return FileInfo("Decal", "jpeg", "image/jpeg")
    if data.startswith(b"BM"):
        return FileInfo("Decal", "bmp", "image/bmp")
    if data.startswith(b"OggS"):
        return FileInfo("Audio", "ogg", "audio/ogg")
    if data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        return FileInfo("Audio", "mp3", "audio/mpeg")
    if data.startswith(b"Kaydara FBX Binary"):
        return FileInfo("Model", "fbx", "model/fbx")
    if data.startswith(b"glTF"):
        return FileInfo("Model", "glb", "model/gltf-binary")
    return None


def api(method: str, url: str, retries: int = 5, **kwargs) -> requests.Response:
    """requests wrapper that backs off when we hit rate limits."""
    r = None
    for attempt in range(retries):
        r = requests.request(method, url, timeout=60, **kwargs)
        if r.status_code == 429:
            time.sleep(min(2 ** attempt, 30))
            continue
        return r
    return r


def download(asset_id: str, key: str) -> bytes:
    r = api("GET", f"{BASE}/asset-delivery-api/v1/assetId/{asset_id}", headers={"x-api-key": key})
    if r.status_code != 200:
        raise HaulError(f"download failed ({r.status_code}): {r.text[:200]}")
    locations = r.json().get("locations") or []
    if not locations:
        raise HaulError("no download location returned (no access to this asset?)")
    f = requests.get(locations[0]["location"], timeout=120)
    if f.status_code != 200:
        raise HaulError(f"file fetch failed ({f.status_code})")
    return f.content


def upload(data: bytes, info: FileInfo, name: str, creator: dict, key: str, timeout: int = 180) -> str:
    meta = {
        "assetType": info.asset_type,
        "displayName": name[:50],
        "description": "Moved with Hauler",
        "creationContext": {"creator": creator},
    }
    files = {
        "request": (None, json.dumps(meta), "application/json"),
        "fileContent": (f"asset.{info.ext}", data, info.content_type),
    }
    r = api("POST", f"{BASE}/assets/v1/assets", headers={"x-api-key": key}, files=files)
    if r.status_code != 200:
        raise HaulError(f"upload rejected ({r.status_code}): {r.text[:300]}")
    op = r.json()
    path = op["path"]
    deadline = time.time() + timeout
    while not op.get("done"):
        if time.time() > deadline:
            raise HaulError("timed out waiting for upload to finish")
        time.sleep(2)
        r = api("GET", f"{BASE}/assets/v1/{path}", headers={"x-api-key": key})
        if r.status_code != 200:
            raise HaulError(f"polling failed ({r.status_code}): {r.text[:200]}")
        op = r.json()
    if "error" in op:
        raise HaulError(f"upload failed: {op['error'].get('message', op['error'])}")
    return str(op["response"]["assetId"])


def parse_assets(text: str) -> list:
    """Parse JSON (a list, or the plugin's export) or any text with numbers.

    Returns [(id, kind_or_None), ...] with duplicates removed.
    """
    text = text.strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("assets", [])
        if not isinstance(data, list):
            raise ValueError
        pairs = [((i["id"], i.get("kind")) if isinstance(i, dict) else (i, None)) for i in data]
    except (ValueError, KeyError, TypeError):
        pairs = [(x, None) for x in re.findall(r"\d+", text)]
    seen, out = set(), []
    for raw, kind in pairs:
        raw = str(raw).strip()
        if raw.isdigit() and raw not in seen:
            seen.add(raw)
            out.append((raw, kind))
    return out


def parse_ids(text: str) -> list:
    return [i for i, _ in parse_assets(text)]


def haul(ids, key, creator, mapping_path="mapping.json", failed_path="failed.json",
         delay=1.0, dry_run=False, log=print, should_stop=lambda: False,
         progress=lambda done, total: None,
         on_result=lambda old, status, detail, asset_type: None,
         allowed_types=None):
    """Core loop, shared by the CLI and the GUI. Returns (mapping, failed)."""
    mp = Path(mapping_path)
    mapping = json.loads(mp.read_text()) if mp.exists() else {}
    failed = {}

    todo = [i for i in ids if i not in mapping]
    log(f"{len(ids)} assets, {len(ids) - len(todo)} already done, {len(todo)} to go.")
    for i in ids:
        if i in mapping:
            on_result(i, "cached", mapping[i], "")

    for n, old in enumerate(todo, 1):
        if should_stop():
            log("Stopped.")
            break
        tag = f"[{n}/{len(todo)}] {old}"
        try:
            data = download(old, key)
            info = sniff(data)
            if info is None:
                raise HaulError("unsupported file type (animations and Roblox-format meshes can't be uploaded via Open Cloud)")
            if allowed_types is not None and info.asset_type not in allowed_types:
                raise SkipAsset("not in the selected sections")
            if dry_run:
                log(f"{tag}: OK ({info.asset_type}, {len(data)} bytes)")
                on_result(old, "checked", "", info.asset_type)
            else:
                new = upload(data, info, f"Hauler {old}", creator, key)
                mapping[old] = new
                mp.write_text(json.dumps(mapping, indent=2))
                log(f"{tag}: -> {new}")
                on_result(old, "ok", new, info.asset_type)
        except SkipAsset as e:
            log(f"{tag}: skipped - {e}")
            on_result(old, "skipped", str(e), info.asset_type)
        except HaulError as e:
            failed[old] = str(e)
            log(f"{tag}: FAILED - {e}")
            on_result(old, "failed", str(e), "")
        except requests.RequestException as e:
            failed[old] = f"network error: {e}"
            log(f"{tag}: FAILED - network error: {e}")
            on_result(old, "failed", f"network error: {e}", "")
        progress(n, len(todo))
        time.sleep(delay)

    if failed:
        Path(failed_path).write_text(json.dumps(failed, indent=2))
        log(f"{len(failed)} failed, details in {failed_path}")
    log(f"Done. Mapping saved to {mapping_path}")
    return mapping, failed


def main() -> int:
    load_dotenv()
    p = argparse.ArgumentParser(description="Move Roblox assets you own to another user or group.")
    p.add_argument("--ids", help="file with asset IDs: JSON list, plugin export, or plain text")
    p.add_argument("--id", action="append", help="single asset ID (repeatable)")
    p.add_argument("--user", default=os.getenv("ROBLOX_USER_ID"), help="target user ID")
    p.add_argument("--group", default=os.getenv("ROBLOX_GROUP_ID"), help="target group ID")
    p.add_argument("--mapping", default="mapping.json", help="old->new ID table (default: mapping.json)")
    p.add_argument("--failed", default="failed.json", help="where to log failures")
    p.add_argument("--delay", type=float, default=1.0, help="seconds between assets")
    p.add_argument("--dry-run", action="store_true", help="download and check files, don't upload")
    args = p.parse_args()

    key = os.getenv("ROBLOX_API_KEY")
    if not key:
        sys.exit("Set ROBLOX_API_KEY (see .env.example).")
    if bool(args.user) == bool(args.group) and not args.dry_run:
        sys.exit("Give exactly one target: --user or --group (or the matching env var).")
    creator = {"groupId": args.group} if args.group else {"userId": args.user}

    text = " ".join(args.id or [])
    if args.ids:
        text += "\n" + Path(args.ids).read_text(encoding="utf-8")
    ids = parse_ids(text) if args.ids else parse_ids(" ".join(args.id or []))
    if not ids:
        sys.exit("No asset IDs given. Use --ids file.json or --id 123.")

    _, failed = haul(ids, key, creator, args.mapping, args.failed, args.delay, args.dry_run)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
