"""
Markdown Vault management module for GNU Mau CLI.

Manages Markdown ``.md`` documents stored on disk under
``storage/<project_id>/``. Rich Text ``.txt`` files are rejected.
"""
import os
import re
from cli_anything.gnu_mau.core import get_storage_dir


def _sanitize_vault_filename(name: str) -> str:
    """Validate basename, reject .txt files, and enforce .md extension."""
    raw = (name or "").replace("\\", "/").strip()
    if "/" in raw:
        raw = raw.split("/")[-1].strip()
    raw = re.sub(r"[\x00-\x1f]", "", raw)
    if not raw or raw in (".", ".."):
        raise ValueError("Invalid vault document name.")
    if raw.lower().endswith(".txt"):
        raise ValueError("Rich text (.txt) files are not supported in Vault; use .md.")
    if not raw.lower().endswith(".md"):
        raw = f"{raw}.md"
    if raw in (".md", "..md"):
        raise ValueError("Invalid vault document name.")
    return raw


def list_vault_docs(project_id, storage_path=None):
    """Return a list of Markdown (.md) documents in the project's Vault."""
    vault_dir = get_storage_dir(project_id, storage_path)
    results = []
    for fname in sorted(os.listdir(vault_dir)):
        if fname.lower().endswith(".md"):
            full_path = os.path.join(vault_dir, fname)
            if os.path.isfile(full_path):
                results.append(
                    {
                        "filename": fname,
                        "title": fname,
                        "path": full_path,
                        "size_bytes": os.path.getsize(full_path),
                        "type": "markdown",
                    }
                )
    return results


def get_vault_doc(project_id, filename, storage_path=None):
    """Read and return the UTF-8 content of a Markdown (.md) document."""
    fname = _sanitize_vault_filename(filename)
    vault_dir = get_storage_dir(project_id, storage_path)
    path = os.path.join(vault_dir, fname)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Vault document not found: {fname}")
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        content = fh.read()
    return {
        "filename": fname,
        "title": fname,
        "path": path,
        "content": content,
        "size_bytes": os.path.getsize(path),
        "type": "markdown",
    }


def save_vault_doc(project_id, filename, content="", overwrite=True, storage_path=None):
    """Create or overwrite a Markdown (.md) document in the project's Vault."""
    fname = _sanitize_vault_filename(filename)
    vault_dir = get_storage_dir(project_id, storage_path)
    path = os.path.join(vault_dir, fname)
    existed = os.path.exists(path)
    if existed and not overwrite:
        raise FileExistsError(f"Vault document already exists: {fname}")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content or "")
    return {
        "filename": fname,
        "title": fname,
        "path": path,
        "content": content or "",
        "size_bytes": os.path.getsize(path),
        "type": "markdown",
        "created": not existed,
    }


def delete_vault_doc(project_id, filename, storage_path=None):
    """Delete a Markdown (.md) document from the project's Vault."""
    fname = _sanitize_vault_filename(filename)
    vault_dir = get_storage_dir(project_id, storage_path)
    path = os.path.join(vault_dir, fname)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Vault document not found: {fname}")
    os.remove(path)
    return {"deleted": fname}


def rename_vault_doc(project_id, old_name, new_name, storage_path=None):
    """Rename a Markdown (.md) document in the project's Vault."""
    old_fname = _sanitize_vault_filename(old_name)
    new_fname = _sanitize_vault_filename(new_name)
    vault_dir = get_storage_dir(project_id, storage_path)
    old_path = os.path.join(vault_dir, old_fname)
    new_path = os.path.join(vault_dir, new_fname)
    if not os.path.isfile(old_path):
        raise FileNotFoundError(f"Vault document not found: {old_fname}")
    if old_path != new_path and os.path.exists(new_path):
        raise FileExistsError(f"Target vault document already exists: {new_fname}")
    os.rename(old_path, new_path)
    return {"old_name": old_fname, "new_name": new_fname, "path": new_path}
