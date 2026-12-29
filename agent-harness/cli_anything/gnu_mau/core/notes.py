"""
Quick Notes management module for GNU Mau CLI.

Notes are quick-note card documents stored in Mongita ``db.notes``
(``note_type="card"``). Markdown ``.md`` files live in the Vault module
(``core/vault.py``).
"""
from datetime import datetime
from bson.objectid import ObjectId
from cli_anything.gnu_mau.core import get_db

VALID_CARD_COLORS = (
    "",
    "#3b82f6",
    "#10b981",
    "#f59e0b",
    "#ef4444",
    "#ec4899",
    "#8b5cf6",
)


def _normalize_color(color) -> str:
    val = (color or "").strip().lower()
    if val not in VALID_CARD_COLORS:
        raise ValueError(
            f"Invalid card color '{color}'. Allowed: {', '.join(repr(c) for c in VALID_CARD_COLORS)}"
        )
    return val


def _serialize_note(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "project_id": str(doc.get("project_id", "")),
        "title": (doc.get("title") or "").strip() or "Untitled Note",
        "content": doc.get("content", ""),
        "note_type": "card",
        "pinned": bool(doc.get("pinned", False)),
        "color": doc.get("color", ""),
        "created_at": doc.get("created_at", ""),
        "updated_at": doc.get("updated_at", ""),
    }


def _find_note_doc(db, project_id, identifier):
    pid_str = str(project_id)
    ident = str(identifier or "").strip()
    if not ident:
        return None

    if ObjectId.is_valid(ident):
        doc = db.notes.find_one({"_id": ObjectId(ident), "project_id": pid_str})
        if doc is not None:
            return doc

    doc = db.notes.find_one({"_id": ident, "project_id": pid_str})
    if doc is not None:
        return doc

    target = ident.lower()
    for candidate in db.notes.find({"project_id": pid_str}):
        if (candidate.get("title") or "").strip().lower() == target:
            return candidate
    return None


def list_notes(project_id, db_path=None):
    """Return a list of Mongita quick-note card dicts for the given project."""
    db = get_db(db_path)
    docs = list(db.notes.find({"project_id": str(project_id)}))
    docs.sort(
        key=lambda d: (
            bool(d.get("pinned", False)),
            str(d.get("updated_at") or d.get("created_at") or ""),
        ),
        reverse=True,
    )
    return [_serialize_note(d) for d in docs]


def get_note(project_id, identifier, db_path=None):
    """Read and return a single Mongita quick note by ID or title."""
    db = get_db(db_path)
    doc = _find_note_doc(db, project_id, identifier)
    if doc is None:
        raise FileNotFoundError(f"Quick note not found: {identifier}")
    return _serialize_note(doc)


def create_quick_note(
    project_id,
    title,
    content="",
    pinned=False,
    color="",
    db_path=None,
):
    """Create a new quick-note card in Mongita db.notes."""
    clean_title = (title or "").strip() or "Untitled Note"
    clean_color = _normalize_color(color)
    now = datetime.now().isoformat(timespec="seconds")
    doc = {
        "project_id": str(project_id),
        "title": clean_title,
        "content": content or "",
        "note_type": "card",
        "pinned": bool(pinned),
        "color": clean_color,
        "created_at": now,
        "updated_at": now,
    }
    db = get_db(db_path)
    res = db.notes.insert_one(doc)
    doc["_id"] = res.inserted_id
    return _serialize_note(doc)


def update_quick_note(
    project_id,
    identifier,
    title=None,
    content=None,
    pinned=None,
    color=None,
    db_path=None,
):
    """Update fields on an existing Mongita quick note."""
    db = get_db(db_path)
    doc = _find_note_doc(db, project_id, identifier)
    if doc is None:
        raise FileNotFoundError(f"Quick note not found: {identifier}")

    updates = {"updated_at": datetime.now().isoformat(timespec="seconds"), "note_type": "card"}
    if title is not None:
        updates["title"] = (title or "").strip() or "Untitled Note"
    if content is not None:
        updates["content"] = content
    if pinned is not None:
        updates["pinned"] = bool(pinned)
    if color is not None:
        updates["color"] = _normalize_color(color)

    db.notes.update_one({"_id": doc["_id"]}, {"$set": updates})
    updated = db.notes.find_one({"_id": doc["_id"]})
    return _serialize_note(updated)


def delete_quick_note(project_id, identifier, db_path=None):
    """Delete a quick note from Mongita db.notes."""
    db = get_db(db_path)
    doc = _find_note_doc(db, project_id, identifier)
    if doc is None:
        raise FileNotFoundError(f"Quick note not found: {identifier}")
    db.notes.delete_one({"_id": doc["_id"]})
    return {"deleted": str(doc["_id"]), "title": doc.get("title", "")}
