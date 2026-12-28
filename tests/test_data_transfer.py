"""Unit tests for data_transfer ZIP export and merge/replace import."""

import sys
from pathlib import Path

from mongita import MongitaClientDisk

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from data_transfer import export_data_zip, import_data_zip


def _seed_db(db_dir: Path):
    client = MongitaClientDisk(str(db_dir))
    db = client["projects_db"]
    return client, db


def test_export_and_merge_import_preserves_and_deduplicates(tmp_path):
    client_b, db_b = _seed_db(tmp_path / "db_b")
    storage_b = tmp_path / "storage_b"

    proj_shared_b = db_b.projects.insert_one({
        "name": "SharedApp",
        "description": "From B",
        "info": {"KEY_B": "val_b", "CONFLICT": "from_b"},
    }).inserted_id
    proj_only_b = db_b.projects.insert_one({
        "name": "OnlyInB",
        "description": "Exclusive B",
        "info": {},
    }).inserted_id

    db_b.notes.insert_one({"project_id": str(proj_shared_b), "title": "Note B", "content": "Hello B"})
    db_b.notes.insert_one({"project_id": str(proj_shared_b), "title": "Same Note", "content": "Identical"})
    db_b.todos.insert_one({"project_id": proj_only_b, "title": "Todo B", "content": "Task 1"})

    (storage_b / str(proj_shared_b)).mkdir(parents=True)
    (storage_b / str(proj_shared_b) / "readme.md").write_text("# From B\n", encoding="utf-8")
    (storage_b / str(proj_shared_b) / "only_b.md").write_text("# Only B\n", encoding="utf-8")

    zip_path = tmp_path / "export_b.zip"
    exp = export_data_zip(db_b, str(storage_b), str(zip_path))
    assert exp["files_exported"] == 2
    assert exp["collections"]["projects"] == 2

    client_a, db_a = _seed_db(tmp_path / "db_a")
    storage_a = tmp_path / "storage_a"

    proj_shared_a = db_a.projects.insert_one({
        "name": "SharedApp",
        "description": "From A",
        "info": {"KEY_A": "val_a", "CONFLICT": "from_a"},
    }).inserted_id
    db_a.notes.insert_one({"project_id": str(proj_shared_a), "title": "Note A", "content": "Hello A"})
    db_a.notes.insert_one({"project_id": str(proj_shared_a), "title": "Same Note", "content": "Identical"})

    (storage_a / str(proj_shared_a)).mkdir(parents=True)
    (storage_a / str(proj_shared_a) / "readme.md").write_text("# From A\n", encoding="utf-8")

    stats = import_data_zip(db_a, str(storage_a), str(zip_path), mode="merge")
    assert stats["projects_added"] == 1
    assert stats["projects_merged"] == 1
    assert stats["items_added"] == 2
    assert stats["items_skipped"] == 1
    assert stats["files_added"] == 1
    assert stats["files_renamed"] == 1

    shared = db_a.projects.find_one({"_id": proj_shared_a})
    assert shared["info"]["KEY_A"] == "val_a"
    assert shared["info"]["KEY_B"] == "val_b"
    assert shared["info"]["CONFLICT"] == "from_a"

    assert (storage_a / str(proj_shared_a) / "readme.md").read_text(encoding="utf-8") == "# From A\n"
    assert (storage_a / str(proj_shared_a) / "readme_imported.md").read_text(encoding="utf-8") == "# From B\n"
    assert (storage_a / str(proj_shared_a) / "only_b.md").read_text(encoding="utf-8") == "# Only B\n"

    stats2 = import_data_zip(db_a, str(storage_a), str(zip_path), mode="merge", keep_conflict_copy=False)
    assert stats2["projects_added"] == 0
    assert stats2["items_added"] == 0

    client_a.close()
    client_b.close()


def test_replace_import_clears_existing_data(tmp_path):
    client_src, db_src = _seed_db(tmp_path / "db_src")
    storage_src = tmp_path / "storage_src"
    pid = db_src.projects.insert_one({"name": "FreshProj", "description": "", "info": {}}).inserted_id
    (storage_src / str(pid)).mkdir(parents=True)
    (storage_src / str(pid) / "doc.md").write_text("# Fresh", encoding="utf-8")

    zip_path = tmp_path / "fresh.zip"
    export_data_zip(db_src, str(storage_src), str(zip_path))

    client_dst, db_dst = _seed_db(tmp_path / "db_dst")
    storage_dst = tmp_path / "storage_dst"
    old_pid = db_dst.projects.insert_one({"name": "OldProj", "description": "", "info": {}}).inserted_id
    (storage_dst / str(old_pid)).mkdir(parents=True)
    (storage_dst / str(old_pid) / "old.md").write_text("# Old", encoding="utf-8")

    stats = import_data_zip(db_dst, str(storage_dst), str(zip_path), mode="replace")
    assert stats["projects_added"] == 1
    assert db_dst.projects.count_documents({}) == 1
    assert db_dst.projects.find_one({"name": "OldProj"}) is None
    assert not (storage_dst / str(old_pid)).exists()
    assert (storage_dst / str(pid) / "doc.md").read_text(encoding="utf-8") == "# Fresh"

    client_src.close()
    client_dst.close()
