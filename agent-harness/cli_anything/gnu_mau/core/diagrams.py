"""
Diagram management module for GNU Mau CLI.

Diagrams are stored as JSON files in ``storage/<project_id>/diagrams/``.
This module handles pure file-based CRUD for the diagram JSON files.
It does NOT require qtpynodeeditor to be installed — it reads/writes
the serialized JSON representation directly.
"""
import os
import sys
import json
from cli_anything.gnu_mau.core import get_storage_dir


def _get_diagrams_dir(project_id, storage_path=None):
    """Return (and create if missing) the project's diagrams directory."""
    d = os.path.join(get_storage_dir(project_id, storage_path), "diagrams")
    os.makedirs(d, exist_ok=True)
    return d


def _import_build_mindmap_scene():
    """Import ``build_mindmap_scene`` from repo root ``mindmap_builder.py``."""
    try:
        from mindmap_builder import build_mindmap_scene
        return build_mindmap_scene
    except ImportError:
        repo_root = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")
        )
        if repo_root not in sys.path:
            sys.path.insert(0, repo_root)
        from mindmap_builder import build_mindmap_scene
        return build_mindmap_scene


def list_diagrams(project_id, storage_path=None):
    """Return metadata for all diagram JSON files of a project."""
    d = _get_diagrams_dir(project_id, storage_path)
    results = []
    for f in sorted(os.listdir(d)):
        if f.endswith(".json"):
            full = os.path.join(d, f)
            diagram_type = "Advanced Architecture"
            try:
                with open(full, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                diagram_type = data.get("type", diagram_type)
                nodes_count = len(data.get("nodes", []))
                conns_count = len(data.get("connections", []))
            except (json.JSONDecodeError, KeyError):
                nodes_count = 0
                conns_count = 0
            results.append({
                "filename": f,
                "path": full,
                "type": diagram_type,
                "size_bytes": os.path.getsize(full),
                "nodes": nodes_count,
                "connections": conns_count,
            })
    return results


def get_diagram(project_id, filename, storage_path=None):
    """Load and return a diagram's full JSON content."""
    d = _get_diagrams_dir(project_id, storage_path)
    path = os.path.join(d, filename)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Diagram not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {
        "filename": filename,
        "path": path,
        "data": data,
    }


def create_diagram(project_id, name, diagram_type="Advanced Architecture", storage_path=None):
    """Create an empty diagram JSON file."""
    if not name.endswith(".json"):
        name += ".json"
    d = _get_diagrams_dir(project_id, storage_path)
    path = os.path.join(d, name)
    if os.path.exists(path):
        raise FileExistsError(f"Diagram already exists: {path}")
    data = {"type": diagram_type, "nodes": [], "connections": []}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return {
        "filename": name,
        "path": path,
        "data": data,
    }


def add_node(project_id, diagram_filename, node_type="TextNode",
             name="New Node", x=0.0, y=0.0, model_data=None,
             storage_path=None):
    """Add a node to an existing diagram file."""
    diag = get_diagram(project_id, diagram_filename, storage_path)
    data = diag["data"]

    # Generate a simple unique id
    existing_ids = {n.get("id", "") for n in data.get("nodes", [])}
    idx = len(existing_ids)
    while str(idx) in existing_ids:
        idx += 1
    node_id = str(idx)

    node = {
        "id": node_id,
        "name": node_type,
        "position": {"x": x, "y": y},
        "model_data": model_data or {"text": name},
    }
    data["nodes"].append(node)

    path = diag["path"]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    return node


def add_connection(project_id, diagram_filename, out_id, in_id,
                   out_index=0, in_index=0, storage_path=None):
    """Add a connection between two existing nodes in a diagram JSON file."""
    diag = get_diagram(project_id, diagram_filename, storage_path)
    data = diag["data"]
    conn = {
        "out_id": str(out_id),
        "out_index": int(out_index),
        "in_id": str(in_id),
        "in_index": int(in_index),
    }
    data.setdefault("connections", []).append(conn)
    with open(diag["path"], "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return conn


def create_mindmap(project_id, name, tree, layout="radial",
                   overwrite=False, storage_path=None):
    """Generate and persist a Mind Map diagram JSON from a nested idea tree."""
    if not name.lower().endswith(".json"):
        name += ".json"
    d = _get_diagrams_dir(project_id, storage_path)
    path = os.path.join(d, name)
    if os.path.exists(path) and not overwrite:
        raise FileExistsError(f"Diagram already exists: {path}")

    build_mindmap_scene = _import_build_mindmap_scene()
    data = build_mindmap_scene(tree, layout=layout)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    return {
        "filename": name,
        "path": path,
        "type": data.get("type", "Mind Map"),
        "nodes": len(data.get("nodes", [])),
        "connections": len(data.get("connections", [])),
    }


def delete_diagram(project_id, filename, storage_path=None):
    """Delete a diagram JSON file."""
    d = _get_diagrams_dir(project_id, storage_path)
    path = os.path.join(d, filename)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Diagram not found: {path}")
    os.remove(path)
    return {"deleted": filename}
