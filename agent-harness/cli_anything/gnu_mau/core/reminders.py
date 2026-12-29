"""
Reminder management module for GNU Mau CLI and MCP server.

Provides CRUD operations for reminders stored in the Mongita database,
matching the schema used by ``project_reminder_tab.py``.
"""
from datetime import datetime
from bson.objectid import ObjectId
from cli_anything.gnu_mau.core import get_db

VALID_RECURRENCES = ("none", "daily", "weekly", "monthly")


def _normalize_due_iso(due_at: str) -> str:
    raw = str(due_at or "").strip()
    if not raw:
        raise ValueError("La fecha/hora 'due_at' es obligatoria (formato ISO YYYY-MM-DD HH:MM o YYYY-MM-DDTHH:MM:SS).")
    cleaned = raw.replace(" ", "T")
    if len(cleaned) == 16:
        cleaned += ":00"
    dt = datetime.fromisoformat(cleaned.rstrip("Z"))
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def list_reminders(project_id, include_completed=True, db_path=None):
    """Return all reminders for *project_id* sorted by due_at."""
    db = get_db(db_path)
    query = {"project_id": str(project_id)}
    if not include_completed:
        query["completed"] = False
    results = []
    for doc in db.reminders.find(query):
        doc["_id"] = str(doc["_id"])
        results.append(doc)
    results.sort(key=lambda d: (bool(d.get("completed", False)), str(d.get("due_at", ""))))
    return results


def create_reminder(
    project_id,
    title,
    due_at,
    notes="",
    recurrence="none",
    db_path=None,
):
    """Create a reminder document in ``db.reminders`` linked to *project_id*."""
    clean_title = str(title or "").strip()
    if not clean_title:
        raise ValueError("El título del recordatorio es obligatorio.")

    rec = str(recurrence or "none").strip().lower()
    if rec not in VALID_RECURRENCES:
        raise ValueError(f"Recurrencia inválida '{recurrence}'. Usa: {', '.join(VALID_RECURRENCES)}")

    due_iso = _normalize_due_iso(due_at)
    now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    db = get_db(db_path)
    doc = {
        "project_id": str(project_id),
        "title": clean_title,
        "notes": str(notes or "").strip(),
        "due_at": due_iso,
        "recurrence": rec,
        "completed": False,
        "completed_at": None,
        "last_notified_due_at": None,
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    res = db.reminders.insert_one(doc)
    doc["_id"] = str(res.inserted_id)
    return doc


def complete_reminder(reminder_id, completed=True, db_path=None):
    """Mark a reminder as completed or pending."""
    db = get_db(db_path)
    oid = ObjectId(reminder_id) if ObjectId.is_valid(str(reminder_id)) else reminder_id
    doc = db.reminders.find_one({"_id": oid})
    if not doc:
        raise ValueError(f"Recordatorio no encontrado: {reminder_id}")
    now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    updates = {
        "completed": bool(completed),
        "completed_at": now_iso if completed else None,
        "updated_at": now_iso,
    }
    if not completed:
        updates["last_notified_due_at"] = None
    db.reminders.update_one({"_id": oid}, {"$set": updates})
    updated = db.reminders.find_one({"_id": oid})
    updated["_id"] = str(updated["_id"])
    return updated
