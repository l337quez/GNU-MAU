#!/usr/bin/env python3
"""
GNU Mau Local MCP Server (Stdio JSON-RPC 2.0).

Exposes Projects, TODOs, Notes, Reminders and Mind Maps as native MCP tools,
enforcing explicit project selection (returning `needs_project` with the real
project list whenever `project` is omitted or ambiguous so the agent asks first).
"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys

REPO_DIR = os.path.dirname(os.path.abspath(__file__))
HARNESS_DIR = os.path.join(REPO_DIR, "agent-harness")
CONTAINER_DATA_DIR = "/mnt/ronal_disk/contenedores/gnu_mau_data"
CONTAINER_CONFIG_DIR = "/mnt/ronal_disk/contenedores/gnu_mau_config"
DEFAULT_DESKTOP_DATA_DIR = os.path.join(
    os.path.expanduser("~"), "GNU Mau 0.2.12 beta RONAL WORK", "_internal"
)


def _resolve_data_dir() -> str:
    env_dir = os.environ.get("GNU_MAU_DATA_DIR")
    if env_dir:
        return os.path.abspath(os.path.expanduser(env_dir))
    for cand in (
        os.path.join(REPO_DIR, "_internal"),
        REPO_DIR,
        DEFAULT_DESKTOP_DATA_DIR,
        CONTAINER_DATA_DIR,
    ):
        if os.path.isdir(os.path.join(cand, "mongita_data")):
            return cand
    if os.path.isdir(CONTAINER_DATA_DIR):
        return CONTAINER_DATA_DIR
    return os.getcwd()


def _resolve_config_dir() -> str:
    env_cfg = os.environ.get("GNU_MAU_CONFIG_DIR")
    if env_cfg:
        return os.path.abspath(os.path.expanduser(env_cfg))
    home_dir = os.path.join(os.path.expanduser("~"), ".myapp")
    if os.path.exists(os.path.join(home_dir, "config.json")):
        return home_dir
    if os.path.exists(os.path.join(CONTAINER_CONFIG_DIR, "config.json")):
        return CONTAINER_CONFIG_DIR
    return home_dir


def _ensure_runtime():
    try:
        import mongita  # noqa: F401
    except ImportError:
        if os.environ.get("MAU_AI_IN_CONTAINER") != "1" and shutil.which("podman"):
            data_dir = _resolve_data_dir()
            cfg_dir = _resolve_config_dir()
            cmd = [
                "podman", "run", "--rm", "-i",
                "--security-opt", "label=disable",
                "-e", "MAU_AI_IN_CONTAINER=1",
                "-e", "GNU_MAU_DATA_DIR=/data",
                "-e", "GNU_MAU_CONFIG_DIR=/config",
                "-v", f"{REPO_DIR}:/app:ro",
                "-v", f"{data_dir}:/data",
            ]
            if os.path.isdir(cfg_dir):
                cmd.extend(["-v", f"{cfg_dir}:/config"])
            cmd.extend(["-w", "/app", "localhost/gnu-mau:latest", "python3", "/app/mau_mcp.py"])
            os.execvp("podman", cmd)
        raise

    data_dir = _resolve_data_dir()
    os.environ["GNUMAU_DB_PATH"] = os.path.join(data_dir, "mongita_data")
    os.environ["GNUMAU_STORAGE_PATH"] = os.path.join(data_dir, "storage")
    for p in (REPO_DIR, HARNESS_DIR):
        if p not in sys.path:
            sys.path.insert(0, p)


def _load_mau_ai_module():
    mau_ai_path = os.path.join(REPO_DIR, "mau-ai")
    loader = importlib.machinery.SourceFileLoader("mau_ai_shared", mau_ai_path)
    spec = importlib.util.spec_from_loader("mau_ai_shared", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


PROJECT_PROP = {
    "type": "string",
    "description": (
        "Nombre exacto o ID del proyecto en GNU Mau. REGLA OBLIGATORIA: "
        "NUNCA adivines ni inventes este valor. Si el usuario no especificó "
        "explícitamente el proyecto, déjalo vacío para recibir la lista real "
        "y pregúntale al usuario en qué proyecto desea guardarlo."
    ),
}

TOOLS_SPEC = [
    {
        "name": "mau_status",
        "description": "Verifica si la integración con IA está habilitada en GNU Mau y muestra las rutas activas.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "mau_list_projects",
        "description": "Lista todos los proyectos disponibles en GNU Mau con su ID, nombre y descripción.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "mau_create_project",
        "description": "Crea un proyecto nuevo en GNU Mau (solo cuando el usuario pida crear uno nuevo).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Nombre del nuevo proyecto."},
                "description": {"type": "string", "description": "Descripción opcional.", "default": ""},
            },
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mau_list_todos",
        "description": "Lista las tareas (TODOs) de un proyecto. Si no sabes el proyecto, deja 'project' vacío para preguntar al usuario.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": PROJECT_PROP},
            "additionalProperties": False,
        },
    },
    {
        "name": "mau_add_todo",
        "description": "Crea una lista de tareas (TODOs) en un proyecto de GNU Mau. Si el usuario no indicó el proyecto, deja 'project' vacío y pregúntale antes de crear.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": PROJECT_PROP,
                "title": {"type": "string", "description": "Título de la lista de tareas."},
                "tasks": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Lista de ítems/subtareas.",
                },
            },
            "required": ["title", "tasks"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mau_list_notes",
        "description": "Lista las notas rápidas (tarjetas Mongita en db.notes) de un proyecto. Si no sabes el proyecto, deja 'project' vacío para preguntar al usuario.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": PROJECT_PROP},
            "additionalProperties": False,
        },
    },
    {
        "name": "mau_get_note",
        "description": "Lee el contenido de una nota rápida (tarjeta Mongita) de un proyecto. Si no sabes el proyecto, deja 'project' vacío para preguntar.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": PROJECT_PROP,
                "name": {"type": "string", "description": "Título o ID de la nota rápida."},
            },
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mau_add_note",
        "description": "Crea una nota rápida (tarjeta en Mongita db.notes) en un proyecto. Si el usuario no indicó el proyecto, deja 'project' vacío y pregúntale.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": PROJECT_PROP,
                "title": {"type": "string", "description": "Título de la nota rápida."},
                "content": {"type": "string", "description": "Contenido de la nota rápida."},
                "pinned": {"type": "boolean", "description": "Fijar tarjeta arriba.", "default": False},
                "color": {
                    "type": "string",
                    "enum": ["", "#3b82f6", "#10b981", "#f59e0b", "#ef4444", "#ec4899", "#8b5cf6"],
                    "description": "Color hexadecimal de acento de la tarjeta.",
                    "default": "",
                },
            },
            "required": ["title", "content"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mau_list_vault",
        "description": "Lista los documentos Markdown (.md) del Baúl de un proyecto. Si no sabes el proyecto, deja 'project' vacío para preguntar al usuario.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": PROJECT_PROP},
            "additionalProperties": False,
        },
    },
    {
        "name": "mau_get_vault_md",
        "description": "Lee el contenido de un documento Markdown (.md) del Baúl de un proyecto. Si no sabes el proyecto, deja 'project' vacío para preguntar.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": PROJECT_PROP,
                "filename": {"type": "string", "description": "Nombre del archivo Markdown (ej. 'arquitectura.md')."},
            },
            "required": ["filename"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mau_add_vault_md",
        "description": "Crea o actualiza un documento Markdown (.md) en el Baúl de un proyecto. Si el usuario no indicó el proyecto, deja 'project' vacío y pregúntale.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": PROJECT_PROP,
                "filename": {"type": "string", "description": "Nombre del archivo Markdown (ej. 'arquitectura.md')."},
                "content": {"type": "string", "description": "Contenido Markdown del documento."},
                "overwrite": {"type": "boolean", "default": True},
            },
            "required": ["filename", "content"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mau_list_reminders",
        "description": "Lista los recordatorios de un proyecto. Si no sabes el proyecto, deja 'project' vacío para preguntar al usuario.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": PROJECT_PROP,
                "include_completed": {"type": "boolean", "default": True},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "mau_add_reminder",
        "description": "Crea un recordatorio con fecha/hora en un proyecto de GNU Mau. Si el usuario no indicó el proyecto, deja 'project' vacío y pregúntale antes de crear.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": PROJECT_PROP,
                "title": {"type": "string", "description": "Título del recordatorio."},
                "due_at": {"type": "string", "description": "Fecha y hora local en formato 'YYYY-MM-DD HH:MM' o ISO 'YYYY-MM-DDTHH:MM:SS'."},
                "notes": {"type": "string", "default": ""},
                "recurrence": {"type": "string", "enum": ["none", "daily", "weekly", "monthly"], "default": "none"},
            },
            "required": ["title", "due_at"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mau_complete_reminder",
        "description": "Marca como completado (o pendiente) un recordatorio existente en un proyecto.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": PROJECT_PROP,
                "reminder_id": {"type": "string", "description": "ID del recordatorio."},
                "completed": {"type": "boolean", "default": True},
            },
            "required": ["reminder_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mau_create_mindmap",
        "description": "Genera un mapa mental en Diagramas a partir de un árbol JSON jerárquico. Si el usuario no indicó el proyecto, deja 'project' vacío y pregúntale.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": PROJECT_PROP,
                "name": {"type": "string", "description": "Nombre del diagrama (ej. 'Mapa_Mental.json')."},
                "tree": {
                    "type": "object",
                    "description": "Árbol jerárquico {'text': '...', 'children': [...], 'color': optional}.",
                },
                "layout": {"type": "string", "enum": ["radial", "right"], "default": "radial"},
                "overwrite": {"type": "boolean", "default": False},
            },
            "required": ["name", "tree"],
            "additionalProperties": False,
        },
    },
]


def _call_tool(name: str, args: dict, mau_mod) -> dict:
    if name == "mau_status":
        enabled, cfg_path = mau_mod.is_ai_enabled()
        return {
            "enabled": enabled,
            "config_path": cfg_path,
            "data_dir": mau_mod.resolve_data_dir(),
        }

    if name == "mau_list_projects":
        return {"projects": mau_mod.list_projects_summary()}

    if name == "mau_create_project":
        enabled, cfg_path = mau_mod.is_ai_enabled()
        if not enabled:
            return {"enabled": False, "config_path": cfg_path, "error": "La integración con IA está deshabilitada en Settings."}
        from cli_anything.gnu_mau.core import create_project
        res = create_project(args["name"], description=args.get("description", ""))
        return {"status": "ok", "project": res}

    # Herramientas ligadas a un proyecto: exigir resolución estricta sin adivinar
    proj, err = mau_mod.resolve_project_strict(args.get("project"))
    if err is not None:
        return err

    pid = proj["id"]
    proj_name = proj["name"]

    write_tools = {"mau_add_todo", "mau_add_note", "mau_add_vault_md", "mau_add_reminder", "mau_complete_reminder", "mau_create_mindmap"}
    if name in write_tools:
        enabled, cfg_path = mau_mod.is_ai_enabled()
        if not enabled:
            return {"enabled": False, "config_path": cfg_path, "error": "La integración con IA está deshabilitada en Settings."}

    if name == "mau_list_todos":
        from cli_anything.gnu_mau.core.todo import list_todos
        return {"project": proj, "todos": list_todos(pid)}

    if name == "mau_add_todo":
        from cli_anything.gnu_mau.core.todo import create_todo
        tasks = args.get("tasks") or []
        content = "\n".join(f"☐ {item}" for item in tasks)
        res = create_todo(pid, title=args["title"], content=content)
        res["project_name"] = proj_name
        return {"status": "ok", "todo": res}

    if name == "mau_list_notes":
        from cli_anything.gnu_mau.core.notes import list_notes
        return {"project": proj, "notes": list_notes(pid)}

    if name == "mau_get_note":
        from cli_anything.gnu_mau.core.notes import get_note
        ident = args.get("name") or args.get("title") or ""
        return {"project": proj, "note": get_note(pid, ident)}

    if name == "mau_add_note":
        from cli_anything.gnu_mau.core.notes import create_quick_note
        res = create_quick_note(
            pid,
            title=args.get("title") or args.get("name") or "",
            content=args.get("content", ""),
            pinned=bool(args.get("pinned", False)),
            color=args.get("color", ""),
        )
        res["project_name"] = proj_name
        return {"status": "ok", "note": res}

    if name == "mau_list_vault":
        from cli_anything.gnu_mau.core.vault import list_vault_docs
        return {"project": proj, "documents": list_vault_docs(pid)}

    if name == "mau_get_vault_md":
        from cli_anything.gnu_mau.core.vault import get_vault_doc
        fname = args.get("filename") or args.get("name") or ""
        return {"project": proj, "document": get_vault_doc(pid, fname)}

    if name == "mau_add_vault_md":
        from cli_anything.gnu_mau.core.vault import save_vault_doc
        fname = args.get("filename") or args.get("name") or ""
        res = save_vault_doc(
            pid,
            fname,
            args.get("content", ""),
            overwrite=bool(args.get("overwrite", True)),
        )
        res["project_name"] = proj_name
        return {"status": "ok", "document": res}

    if name == "mau_list_reminders":
        from cli_anything.gnu_mau.core.reminders import list_reminders
        include_completed = bool(args.get("include_completed", True))
        return {"project": proj, "reminders": list_reminders(pid, include_completed=include_completed)}

    if name == "mau_add_reminder":
        from cli_anything.gnu_mau.core.reminders import create_reminder
        res = create_reminder(
            pid,
            args["title"],
            args["due_at"],
            notes=args.get("notes", ""),
            recurrence=args.get("recurrence", "none"),
        )
        res["project_name"] = proj_name
        return {"status": "ok", "reminder": res}

    if name == "mau_complete_reminder":
        from cli_anything.gnu_mau.core.reminders import complete_reminder
        res = complete_reminder(args["reminder_id"], completed=bool(args.get("completed", True)))
        res["project_name"] = proj_name
        return {"status": "ok", "reminder": res}

    if name == "mau_create_mindmap":
        from cli_anything.gnu_mau.core.diagrams import create_mindmap
        res = create_mindmap(
            pid,
            args["name"],
            args["tree"],
            layout=args.get("layout", "radial"),
            overwrite=bool(args.get("overwrite", False)),
        )
        res["project_id"] = pid
        res["project_name"] = proj_name
        return {"status": "ok", "mindmap": res}

    raise ValueError(f"Tool desconocida: {name}")


def _write_rpc(payload: dict):
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def serve_stdio():
    _ensure_runtime()
    mau_mod = _load_mau_ai_module()

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        req_id = None
        try:
            msg = json.loads(line)
            req_id = msg.get("id")
            method = msg.get("method", "")
            params = msg.get("params") or {}

            # Notifications (sin id) no llevan respuesta JSON-RPC
            if req_id is None:
                continue

            if method == "initialize":
                client_proto = params.get("protocolVersion") or "2024-11-05"
                _write_rpc({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": client_proto,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": "gnu-mau-mcp", "version": "0.3.2"},
                    },
                })
            elif method == "ping":
                _write_rpc({"jsonrpc": "2.0", "id": req_id, "result": {}})
            elif method == "tools/list":
                _write_rpc({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"tools": TOOLS_SPEC},
                })
            elif method == "tools/call":
                t_name = params.get("name", "")
                t_args = params.get("arguments") or {}
                try:
                    data = _call_tool(t_name, t_args, mau_mod)
                    _write_rpc({
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}],
                            "isError": False,
                        },
                    })
                except Exception as exc:
                    _write_rpc({
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False)}],
                            "isError": True,
                        },
                    })
            else:
                _write_rpc({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                })
        except Exception as exc:
            if req_id is not None:
                _write_rpc({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32603, "message": str(exc)},
                })


if __name__ == "__main__":
    serve_stdio()
