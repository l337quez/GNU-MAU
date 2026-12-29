"""Portable ZIP export and import (merge or replace) for GNU Mau data."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import zipfile
from datetime import datetime, timezone
from typing import Any

from bson.objectid import ObjectId

SCHEMA_VERSION = 1


def _encode_value(val: Any) -> Any:
    """Convert BSON ObjectId and datetime values into JSON-safe structures."""
    if isinstance(val, ObjectId):
        return {"$oid": str(val)}
    if isinstance(val, datetime):
        return {"$date": val.isoformat()}
    if isinstance(val, dict):
        return {k: _encode_value(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_encode_value(v) for v in val]
    return val


def _decode_value(val: Any) -> Any:
    """Restore JSON-encoded ObjectId and datetime structures."""
    if isinstance(val, dict):
        if set(val.keys()) == {"$oid"} and isinstance(val["$oid"], str):
            raw = val["$oid"]
            return ObjectId(raw) if ObjectId.is_valid(raw) else raw
        if set(val.keys()) == {"$date"} and isinstance(val["$date"], str):
            try:
                return datetime.fromisoformat(val["$date"])
            except ValueError:
                return val["$date"]
        return {k: _decode_value(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_decode_value(v) for v in val]
    return val


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _unique_conflict_path(dest_path: str) -> str:
    """Return a non-colliding '<stem>_imported[<n>]<ext>' path."""
    directory = os.path.dirname(dest_path)
    filename = os.path.basename(dest_path)
    stem, ext = os.path.splitext(filename)
    candidate = os.path.join(directory, f"{stem}_imported{ext}")
    counter = 2
    while os.path.exists(candidate):
        candidate = os.path.join(directory, f"{stem}_imported_{counter}{ext}")
        counter += 1
    return candidate


def _safe_zip_members(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """Validate ZIP entries against path traversal."""
    safe_members: list[zipfile.ZipInfo] = []
    for info in zf.infolist():
        if info.is_dir():
            continue
        norm = os.path.normpath(info.filename).replace("\\", "/")
        if norm.startswith("../") or norm == ".." or os.path.isabs(norm):
            raise ValueError(f"Unsafe ZIP entry path: {info.filename}")
        safe_members.append(info)
    return safe_members


def export_data_zip(
    db: Any,
    storage_dir: str,
    zip_path: str,
    *,
    include_storage: bool = True,
    app_version: str = "",
) -> dict[str, Any]:
    """Export all Mongita collections and storage files into a portable ZIP archive."""
    collections_data: dict[str, list[dict[str, Any]]] = {}
    collection_counts: dict[str, int] = {}

    for coll_name in sorted(db.list_collection_names()):
        docs = [_encode_value(doc) for doc in db[coll_name].find()]
        collections_data[coll_name] = docs
        collection_counts[coll_name] = len(docs)

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "app_version": app_version,
        "include_storage": bool(include_storage),
        "collections": collection_counts,
    }

    os.makedirs(os.path.dirname(os.path.abspath(zip_path)) or ".", exist_ok=True)
    files_exported = 0

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        zf.writestr("data.json", json.dumps(collections_data, indent=2, ensure_ascii=False))

        if include_storage and storage_dir and os.path.isdir(storage_dir):
            base_abs = os.path.abspath(storage_dir)
            for root, _dirs, files in os.walk(base_abs):
                for fname in sorted(files):
                    full_path = os.path.join(root, fname)
                    rel_path = os.path.relpath(full_path, base_abs).replace(os.sep, "/")
                    zf.write(full_path, arcname=f"storage/{rel_path}")
                    files_exported += 1

    return {
        "zip_path": zip_path,
        "collections": collection_counts,
        "files_exported": files_exported,
    }


def _remap_project_id(raw_pid: Any, pid_map: dict[str, ObjectId]) -> Any:
    """Remap project_id preserving whether it was stored as ObjectId or str."""
    if raw_pid is None:
        return None
    target_oid = pid_map.get(str(raw_pid))
    if target_oid is None:
        return raw_pid
    return target_oid if isinstance(raw_pid, ObjectId) else str(target_oid)


def _doc_signature(coll_name: str, doc: dict[str, Any]) -> tuple | None:
    """Build a deduplication signature for known project-scoped collections."""
    pid_str = str(doc.get("project_id", ""))
    if coll_name == "notes":
        return (
            pid_str,
            (doc.get("title") or "").strip(),
            doc.get("content") or "",
        )
    if coll_name == "todos":
        return (
            pid_str,
            (doc.get("title") or "").strip(),
            doc.get("content") or "",
            json.dumps(_encode_value(doc.get("tasks", [])), sort_keys=True),
        )
    if coll_name == "reminders":
        return (
            pid_str,
            (doc.get("title") or "").strip(),
            str(doc.get("due_at", "")),
            str(doc.get("recurrence", "none")),
        )
    if coll_name == "categories":
        return (pid_str, (doc.get("name") or "").strip().lower())
    return None


def _ensure_free_oid(coll: Any, candidate_oid: Any) -> Any:
    """Keep candidate_oid if unused in `coll`, otherwise generate a new ObjectId."""
    if candidate_oid is not None and coll.find_one({"_id": candidate_oid}) is None:
        return candidate_oid
    return ObjectId()


def import_data_zip(
    db: Any,
    storage_dir: str,
    zip_path: str,
    *,
    mode: str = "merge",
    include_storage: bool = True,
    keep_conflict_copy: bool = True,
) -> dict[str, Any]:
    """
    Import GNU Mau data from a ZIP archive created by `export_data_zip`.

    `mode="merge"`: checks what exists and adds only missing projects, items, and files.
    `mode="replace"`: clears existing collections (and storage if `include_storage`) first.
    """
    if mode not in ("merge", "replace"):
        raise ValueError(f"Unsupported import mode: {mode}")

    stats: dict[str, Any] = {
        "mode": mode,
        "projects_added": 0,
        "projects_merged": 0,
        "items_added": 0,
        "items_skipped": 0,
        "files_added": 0,
        "files_skipped": 0,
        "files_renamed": 0,
        "conflicts": [],
    }

    with zipfile.ZipFile(zip_path, "r") as zf:
        members = _safe_zip_members(zf)
        names = {m.filename for m in members}
        if "data.json" not in names:
            raise ValueError("Invalid export ZIP: missing 'data.json'.")

        raw_collections = json.loads(zf.read("data.json").decode("utf-8"))
        if not isinstance(raw_collections, dict):
            raise ValueError("Invalid 'data.json' format.")

        collections_data: dict[str, list[dict[str, Any]]] = {
            coll: [_decode_value(doc) for doc in docs]
            for coll, docs in raw_collections.items()
            if isinstance(docs, list)
        }

        storage_entries = [m for m in members if m.filename.startswith("storage/")]

        if mode == "replace":
            for coll_name in list(db.list_collection_names()):
                db[coll_name].delete_many({})
            for coll_name, docs in collections_data.items():
                if docs:
                    db[coll_name].insert_many(docs)
                if coll_name == "projects":
                    stats["projects_added"] += len(docs)
                else:
                    stats["items_added"] += len(docs)

            if include_storage:
                os.makedirs(storage_dir, exist_ok=True)
                for entry in os.listdir(storage_dir):
                    entry_path = os.path.join(storage_dir, entry)
                    if os.path.isdir(entry_path):
                        shutil.rmtree(entry_path)
                    else:
                        os.remove(entry_path)
                for info in storage_entries:
                    rel = info.filename[len("storage/"):]
                    dest = os.path.join(storage_dir, rel)
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with zf.open(info) as src, open(dest, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    stats["files_added"] += 1
            return stats

        # --- mode == "merge" ---
        pid_map: dict[str, ObjectId] = {}
        existing_projects = list(db.projects.find())
        by_name: dict[str, dict[str, Any]] = {
            (p.get("name") or "").strip().lower(): p
            for p in existing_projects
            if (p.get("name") or "").strip()
        }

        for inc_proj in collections_data.get("projects", []):
            old_oid = inc_proj.get("_id")
            old_pid_str = str(old_oid)
            norm_name = (inc_proj.get("name") or "").strip().lower()

            existing = by_name.get(norm_name) if norm_name else None
            if existing is not None:
                target_oid = existing["_id"]
                pid_map[old_pid_str] = target_oid

                updates: dict[str, Any] = {}
                if not (existing.get("description") or "").strip() and (inc_proj.get("description") or "").strip():
                    updates["description"] = inc_proj["description"]

                existing_info = dict(existing.get("info") or {})
                inc_info = inc_proj.get("info") or {}
                info_changed = False
                for k, v in inc_info.items():
                    if k not in existing_info:
                        existing_info[k] = v
                        info_changed = True
                    elif existing_info[k] != v:
                        stats["conflicts"].append(
                            f"Project '{existing.get('name', '')}' info key '{k}' kept local value."
                        )
                if info_changed:
                    updates["info"] = existing_info

                if updates:
                    db.projects.update_one({"_id": target_oid}, {"$set": updates})
                stats["projects_merged"] += 1
            else:
                new_doc = dict(inc_proj)
                new_oid = _ensure_free_oid(db.projects, old_oid)
                new_doc["_id"] = new_oid
                db.projects.insert_one(new_doc)
                pid_map[old_pid_str] = new_oid
                if norm_name:
                    by_name[norm_name] = new_doc
                stats["projects_added"] += 1

        # Merge non-project collections
        for coll_name, docs in collections_data.items():
            if coll_name == "projects" or not docs:
                continue
            coll = db[coll_name]
            existing_docs = list(coll.find())
            existing_sigs = {
                sig
                for sig in (_doc_signature(coll_name, d) for d in existing_docs)
                if sig is not None
            }
            existing_ids = {str(d.get("_id")) for d in existing_docs}

            to_insert: list[dict[str, Any]] = []
            for inc_doc in docs:
                doc = dict(inc_doc)
                if "project_id" in doc:
                    doc["project_id"] = _remap_project_id(doc["project_id"], pid_map)

                sig = _doc_signature(coll_name, doc)
                if sig is not None and sig in existing_sigs:
                    stats["items_skipped"] += 1
                    continue
                if sig is None and str(doc.get("_id")) in existing_ids:
                    stats["items_skipped"] += 1
                    continue

                doc["_id"] = _ensure_free_oid(coll, doc.get("_id"))
                to_insert.append(doc)
                if sig is not None:
                    existing_sigs.add(sig)
                existing_ids.add(str(doc["_id"]))

            if to_insert:
                coll.insert_many(to_insert)
                stats["items_added"] += len(to_insert)

        # Merge storage files
        if include_storage and storage_entries:
            os.makedirs(storage_dir, exist_ok=True)
            for info in storage_entries:
                rel = info.filename[len("storage/"):]
                parts = rel.split("/", 1)
                if len(parts) == 2 and parts[0] in pid_map:
                    rel = f"{pid_map[parts[0]]}/{parts[1]}"
                dest = os.path.join(storage_dir, rel)
                os.makedirs(os.path.dirname(dest), exist_ok=True)

                payload = zf.read(info)
                if not os.path.exists(dest):
                    with open(dest, "wb") as dst:
                        dst.write(payload)
                    stats["files_added"] += 1
                elif _sha256_file(dest) == _sha256_bytes(payload):
                    stats["files_skipped"] += 1
                elif keep_conflict_copy:
                    conflict_dest = _unique_conflict_path(dest)
                    with open(conflict_dest, "wb") as dst:
                        dst.write(payload)
                    stats["files_renamed"] += 1
                    stats["conflicts"].append(
                        f"File '{rel}' differed; saved as '{os.path.relpath(conflict_dest, storage_dir)}'."
                    )
                else:
                    stats["files_skipped"] += 1

    return stats
