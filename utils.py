import re
import sys, os, subprocess, webbrowser, shlex
import html
import json
from PySide6.QtCore import Qt, QSize, QRectF
from PySide6.QtGui import QTextCursor, QTextCharFormat, QTextBlockFormat, QPainter, QPainterPath, QPen, QColor, QPalette
from PySide6.QtWidgets import QCheckBox, QWidget, QHBoxLayout, QPushButton, QApplication

SECRET_MASK = "••••••••••••"
OPTIONAL_TAB_KEYS = ("information", "todo", "note", "vault", "diagram", "reminders")
DEFAULT_VISIBLE_TABS = {k: True for k in OPTIONAL_TAB_KEYS}

ACTION_ICON_MAP: dict[str, str] = {
    "pin": "thumbtack",
    "reveal": "eye",
    "copy": "copy",
    "save": "floppy-disk",
    "terminal": "terminal",
    "browser": "globe",
    "complete": "circle-check",
    "snooze": "clock",
    "edit": "pen",
}


def normalize_visible_tabs(raw) -> dict[str, bool]:
    """Normalize optional tab visibility dict, returning a fresh copy."""
    result = dict(DEFAULT_VISIBLE_TABS)
    if isinstance(raw, dict):
        for key in OPTIONAL_TAB_KEYS:
            if key in raw and raw[key] is not None:
                result[key] = bool(raw[key])
    return result

# Optional dotenv import so the app can start even if python-dotenv
# is not yet installed in the active environment.
try:
    from dotenv import load_dotenv  # type: ignore
except ImportError:
    load_dotenv = None  # Handled in main.py


def format_project_header(project_name: str, widget: QWidget | None = None) -> str:
    """Encabezado HTML reutilizable: prefijo i18n + nombre del proyecto."""
    from i18n import tr

    if not project_name:
        return ""
    prefix = html.escape(str(tr("project_prefix")))
    safe_name = html.escape(str(project_name))
    prefix_color = get_theme_tokens(widget)["header_prefix"]
    return (
        f"<span style='color: {prefix_color}; font-size: 13px; font-weight: 600; "
        f"text-transform: uppercase; letter-spacing: 0.5px;'>{prefix}</span> "
        f"<span style='font-size: 16px; font-weight: bold;'>{safe_name}</span>"
    )


def is_windows():
    return sys.platform.startswith('win')


def is_macos():
    return sys.platform == 'darwin'


def is_linux():
    return sys.platform.startswith('linux')


def get_app_dir():
    """
    Writable directory of the application (next to the executable when frozen,
    the source directory otherwise).
    """
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def get_resource_base():
    """
    Directory that holds read-only resources (assets, themes).
    Inside a PyInstaller bundle resources live in sys._MEIPASS; when running
    from source they are next to this file, never relative to the CWD.
    """
    if getattr(sys, 'frozen', False):
        return getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.abspath(__file__))


def get_resource_path(relative_path):
    """
    Get the absolute path of the resources, compatible with PyInstaller and
    independent from the current working directory.
    """
    if not relative_path:
        return ""
    norm_path = relative_path.replace("\\", "/")
    if "assets/" in norm_path:
        relative_path = "assets/" + norm_path.split("assets/", 1)[1]

    # 1. Check resource base (sys._MEIPASS or source directory)
    cand = os.path.join(get_resource_base(), relative_path)
    if os.path.exists(cand):
        return cand

    # 2. Check next to executable or in _internal
    if getattr(sys, 'frozen', False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        direct = os.path.join(exe_dir, relative_path)
        if os.path.exists(direct):
            return direct
        internal = os.path.join(exe_dir, "_internal", relative_path)
        if os.path.exists(internal):
            return internal

    return cand


def get_fa_icon(name, color="#888888", size=20):
    """
    Renders a Font Awesome solid SVG icon to a QIcon with the specified color and size.
    """
    from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor
    from PySide6.QtSvg import QSvgRenderer

    # El azul pálido de acento casi no se ve sobre fondos claros: usar un azul medio
    # en temas con acento azul o gris claro neutro en dark_theme monocromático.
    if str(color).lower() == "#9cdcfe":
        color = get_theme_tokens()["icon_accent"]

    relative_svg = os.path.join("fontawesome-free-6.5.2-desktop", "svgs", "solid", f"{name}.svg")
    svg_path = get_resource_path(relative_svg)

    if not os.path.exists(svg_path):
        return QIcon()

    try:
        with open(svg_path, "r", encoding="utf-8") as f:
            svg_content = f.read()

        # Inyectar fill con el color deseado
        if "<svg " in svg_content:
            svg_content = svg_content.replace("<svg ", f'<svg fill="{color}" ', 1)

        renderer = QSvgRenderer(svg_content.encode("utf-8"))
        pix = QPixmap(size, size)
        pix.fill(QColor("transparent"))
        painter = QPainter(pix)
        renderer.render(painter)
        painter.end()
        return QIcon(pix)
    except Exception as e:
        print(f"Error cargando icono Font Awesome {name}: {e}")
        return QIcon()


def is_widget_dark(widget: QWidget | None = None) -> bool:
    """Detecta si el widget pertenece a un tema oscuro."""
    if widget is not None:
        win = widget.window()
        if isinstance(getattr(widget, "_dark_theme", None), bool):
            return widget._dark_theme
        if win is not None and isinstance(getattr(win, "_dark_theme", None), bool):
            return win._dark_theme
        if win is not None:
            color = win.palette().window().color()
            return (0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()) < 128

    app = QApplication.instance()
    if app is not None:
        color = app.palette().window().color()
        return (0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()) < 128
    return True


def style_table_action_button(
    btn: QPushButton,
    role: str,
    *,
    active: bool = False,
    is_dark: bool | None = None,
) -> QPushButton:
    """Aplica icono Font Awesome, tamaño fijo 24x24 y QSS uniforme al botón de acción."""
    is_active = bool(active)
    btn.setProperty("mau_role", role)
    btn.setProperty("mau_active", is_active)
    btn.setFixedSize(24, 24)
    btn.setIconSize(QSize(14, 14))
    btn.setCursor(Qt.PointingHandCursor)
    btn.setFocusPolicy(Qt.NoFocus)
    btn.setText("")

    if is_dark is None:
        is_dark = is_widget_dark(btn)

    tokens = get_theme_tokens(btn)
    icon_name = "eye-slash" if role == "reveal" and is_active else ACTION_ICON_MAP[role]
    if is_active and role == "complete":
        color = "#4CAF50"
    elif is_active and role in ("pin", "reveal"):
        color = tokens["accent"]
    else:
        color = tokens["icon_muted"]

    btn.setIcon(get_fa_icon(icon_name, color=color, size=14))

    hover_bg = "rgba(255, 255, 255, 0.10)" if is_dark else "rgba(15, 23, 42, 0.08)"
    pressed_bg = "rgba(255, 255, 255, 0.16)" if is_dark else "rgba(15, 23, 42, 0.14)"
    btn.setStyleSheet(
        f"""
        QPushButton {{
            background-color: transparent;
            border: none;
            border-radius: 5px;
            padding: 0px;
            margin: 0px;
            min-width: 24px;
            max-width: 24px;
            min-height: 24px;
            max-height: 24px;
        }}
        QPushButton:hover {{
            background-color: {hover_bg};
            border: none;
        }}
        QPushButton:pressed {{
            background-color: {pressed_bg};
            border: none;
            padding: 0px;
        }}
        """
    )
    return btn


def create_table_action_button(
    role: str,
    tooltip: str = "",
    *,
    active: bool = False,
    is_dark: bool | None = None,
    on_click=None,
) -> QPushButton:
    """Crea un botón de acción de tabla ya estilizado y opcionalmente conectado."""
    btn = QPushButton()
    style_table_action_button(btn, role, active=active, is_dark=is_dark)
    if tooltip:
        btn.setToolTip(tooltip)
    if on_click is not None:
        btn.clicked.connect(on_click)
    return btn


def create_table_actions_container(buttons: list[QPushButton], spacing: int = 4) -> QWidget:
    """Contenedor transparente centrado horizontalmente para los botones de acciones."""
    container = QWidget()
    container.setStyleSheet("background: transparent;")
    container.setAttribute(Qt.WA_TranslucentBackground, True)
    layout = QHBoxLayout(container)
    layout.setContentsMargins(4, 0, 4, 0)
    layout.setSpacing(spacing)
    layout.addStretch(1)
    for btn in buttons:
        layout.addWidget(btn, 0, Qt.AlignVCenter)
    layout.addStretch(1)
    return container


def refresh_table_action_buttons(table, actions_col: int, widget_ref: QWidget | None = None) -> None:
    """Re-estiliza todos los botones de acción en una columna tras un cambio de tema."""
    try:
        row_count = table.rowCount()
    except RuntimeError:
        return

    is_dark = is_widget_dark(widget_ref if widget_ref is not None else table)
    for row in range(row_count):
        actions_widget = table.cellWidget(row, actions_col)
        if not actions_widget:
            continue
        for btn in actions_widget.findChildren(QPushButton):
            role = btn.property("mau_role")
            if role in ACTION_ICON_MAP:
                active = bool(btn.property("mau_active"))
                style_table_action_button(btn, role, active=active, is_dark=is_dark)


def get_data_dir(folder_name=None):
    """
    Base directory for user data (storage + mongita_data).
    GNU_MAU_DATA_DIR allows mounting a persistent volume (Podman/Docker).

    For PyInstaller onedir builds the historical location is ``_internal``
    (next to the executable), so existing installations keep their data.
    """
    custom = os.environ.get("GNU_MAU_DATA_DIR")
    if custom:
        base = os.path.abspath(os.path.expanduser(custom))
    elif getattr(sys, 'frozen', False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        internal_dir = os.path.join(exe_dir, "_internal")
        base = internal_dir if os.path.isdir(internal_dir) else exe_dir
    else:
        base = get_app_dir()
    
    if folder_name:
        target = os.path.join(base, folder_name)
        os.makedirs(target, exist_ok=True)
        return target
    return base


def get_storage_dir():
    target = os.path.join(get_data_dir(), "storage")
    os.makedirs(target, exist_ok=True)
    return target


def get_mongita_dir():
    target = os.path.join(get_data_dir(), "mongita_data")
    os.makedirs(target, exist_ok=True)
    return target


def get_config_dir():
    """
    Directory for the persistent configuration.
    GNU_MAU_CONFIG_DIR allows mounting a persistent volume (Podman/Docker).
    """
    custom = os.environ.get("GNU_MAU_CONFIG_DIR")
    if custom:
        return os.path.abspath(os.path.expanduser(custom))
    return os.path.join(os.path.expanduser("~"), ".myapp")


def get_config_path():
    config_dir = get_config_dir()
    os.makedirs(config_dir, exist_ok=True)
    return os.path.join(config_dir, "config.json")


def ensure_dir(path):
    """Create a directory (and parents) if it does not exist."""
    try:
        os.makedirs(path, exist_ok=True)
        return True
    except OSError as e:
        print(f"Error creating directory {path}: {e}")
        return False


def normalize_theme(theme_name):
    """
    Normalize theme names so legacy configurations ('dark_theme.qss',
    'Dark Theme', 'dark_theme') map to the canonical file basename ('dark_theme').
    """
    if not theme_name:
        return "light_theme"

    name = str(theme_name).strip()
    if name.lower().endswith(".qss"):
        name = name[:-4]

    canonical = {
        "arctic mist": "arctic_mist",
        "arctic_mist": "arctic_mist",
        "amber dusk": "amber_dusk",
        "amber_dusk": "amber_dusk",
        "cobalt dark": "cobalt_dark",
        "cobalt_dark": "cobalt_dark",
        "dark theme": "dark_theme",
        "dark_theme": "dark_theme",
        "light theme": "light_theme",
        "light_theme": "light_theme",
        "solarized light": "solarized_light",
        "solarized_light": "solarized_light",
        "tokyo night": "tokyo_night",
        "tokyo_night": "tokyo_night",
    }
    return canonical.get(name.lower(), name)


def load_config():
    """Load configuration from disk with safe defaults."""
    defaults = {
        "theme": "light_theme",
        "minimize_to_tray": True,
        "enable_ai_integration": True,
        "sidebar_position": 1,
        "sidebar_collapsed": False,
        "db_name": "projects_db",
        "language": "en",
        "visible_tabs": dict(DEFAULT_VISIBLE_TABS),
    }
    path = get_config_path()
    if not os.path.exists(path):
        return defaults

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if not isinstance(data, dict):
                return defaults

            # Migrate legacy boolean flag
            if "dark_mode" in data and "theme" not in data:
                data["theme"] = "dark_theme" if data.get("dark_mode") else "light_theme"

            # Migrate legacy display name
            if "theme_text" in data and "theme" not in data:
                data["theme"] = normalize_theme(data.get("theme_text"))
            elif "theme" in data:
                data["theme"] = normalize_theme(data.get("theme"))

            for k, v in defaults.items():
                data.setdefault(k, dict(v) if isinstance(v, dict) else v)
            data["visible_tabs"] = normalize_visible_tabs(data.get("visible_tabs"))
            return data
    except Exception as e:
        print(f"Error loading config from {path}: {e}")
        return defaults


def save_config(updates):
    """
    Update configuration keys and persist to disk.
    Always normalizes the theme name and visible_tabs if provided.
    """
    current = load_config()
    current.update(updates)
    if "theme" in current:
        current["theme"] = normalize_theme(current["theme"])
    current["visible_tabs"] = normalize_visible_tabs(current.get("visible_tabs"))

    path = get_config_path()
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(current, f, indent=4)
    except Exception as e:
        print(f"Error saving config to {path}: {e}")
    return current


def is_dark_theme(theme_name):
    """
    True when the theme has a dark background. The native 'light_theme'
    (no stylesheet) is always light; for QSS themes the first background
    color of the file (the QWidget rule) decides.
    """
    canonical = normalize_theme(theme_name)
    if canonical == "light_theme":
        return False
    qss_path = get_resource_path(os.path.join("themes", f"{canonical}.qss"))
    try:
        with open(qss_path, "r", encoding="utf-8") as f:
            match = re.search(r"background-color:\s*#([0-9a-fA-F]{6})", f.read())
    except OSError:
        return False
    if not match:
        return False
    r, g, b = (int(match.group(1)[i:i + 2], 16) for i in (0, 2, 4))
    return (0.299 * r + 0.587 * g + 0.114 * b) < 128


def get_active_theme_name(widget: QWidget | None = None) -> str:
    """Devuelve el nombre canónico del tema activo."""
    if widget is not None:
        win = widget.window()
        for obj in (widget, win):
            if obj is not None:
                theme = getattr(obj, "_theme_name", None)
                if theme:
                    return normalize_theme(theme)
    app = QApplication.instance()
    if app is not None:
        prop = app.property("mau_theme")
        if prop:
            return normalize_theme(prop)
    return normalize_theme(load_config().get("theme", "light_theme"))


def is_monochrome_dark_theme(widget: QWidget | None = None) -> bool:
    """True cuando está activo el tema oscuro neutro (blanco y grises, sin azul)."""
    return get_active_theme_name(widget) == "dark_theme"


def get_theme_tokens(widget: QWidget | None = None) -> dict[str, str]:
    """Tokens semánticos de color dependientes del tema activo."""
    if is_monochrome_dark_theme(widget):
        return {
            "accent": "#e5e5e5",
            "accent_hover": "#ffffff",
            "accent_border": "#a3a3a3",
            "accent_fg": "#181818",
            "accent_soft_bg": "rgba(255, 255, 255, 0.12)",
            "accent_soft_fg": "#f0f0f0",
            "accent_tint_bg": "rgba(255, 255, 255, 0.08)",
            "icon_accent": "#d4d4d4",
            "icon_muted": "#9a9a9a",
            "header_prefix": "#a3a3a3",
            "link_fg": "#e5e5e5",
            "back_btn_bg": "#2c2c2c",
            "back_btn_hover": "#3a3a3a",
            "back_btn_fg": "#f2f2f2",
            "code_fg": "#f0f0f0",
        }

    is_dark = is_widget_dark(widget) if widget is not None else is_dark_theme(get_active_theme_name())
    return {
        "accent": "#3b82f6",
        "accent_hover": "#2563eb",
        "accent_border": "#2563eb",
        "accent_fg": "#ffffff",
        "accent_soft_bg": "rgba(59, 130, 246, 0.22)" if is_dark else "rgba(59, 130, 246, 0.12)",
        "accent_soft_fg": "#93c5fd" if is_dark else "#2563eb",
        "accent_tint_bg": "rgba(59, 130, 246, 0.14)" if is_dark else "rgba(59, 130, 246, 0.08)",
        "icon_accent": "#3b82f6",
        "icon_muted": "#94a3b8" if is_dark else "#64748b",
        "header_prefix": "#9cdcfe",
        "link_fg": "#60a5fa" if is_dark else "#2563eb",
        "back_btn_bg": "#34495e",
        "back_btn_hover": "#2c3e50",
        "back_btn_fg": "#ffffff",
        "code_fg": "#93c5fd" if is_dark else "#be123c",
    }


def get_back_button_stylesheet(widget: QWidget | None = None, *, margin_bottom: int = 0) -> str:
    """QSS uniforme para botones de navegación/acción tipo 'Volver a Proyectos'."""
    tokens = get_theme_tokens(widget)
    mb = f"margin-bottom: {margin_bottom}px;" if margin_bottom else ""
    border_rule = "border: 1px solid #484848;" if is_monochrome_dark_theme(widget) else "border: none;"
    return f"""
        QPushButton {{
            background-color: {tokens['back_btn_bg']};
            color: {tokens['back_btn_fg']};
            {border_rule}
            border-radius: 5px;
            padding: 6px 14px;
            font-weight: bold;
            font-size: 13px;
            {mb}
        }}
        QPushButton:hover {{
            background-color: {tokens['back_btn_hover']};
        }}
    """


def get_segmented_button_styles(widget: QWidget | None = None, *, pad_h: int = 12) -> tuple[str, str]:
    """Devuelve (active_qss, inactive_qss) para botones segmentados adaptados al tema."""
    tokens = get_theme_tokens(widget)
    active_style = f"""
        QPushButton {{
            background-color: {tokens['accent']};
            color: {tokens['accent_fg']};
            font-weight: bold;
            border: 1px solid {tokens['accent_border']};
            border-radius: 6px;
            padding: 4px {pad_h}px;
            font-size: 12px;
        }}
    """
    inactive_style = f"""
        QPushButton {{
            background-color: rgba(128, 128, 128, 0.12);
            border: 1px solid rgba(128, 128, 128, 0.25);
            border-radius: 6px;
            padding: 4px {pad_h}px;
            font-size: 12px;
        }}
        QPushButton:hover {{
            background-color: rgba(128, 128, 128, 0.22);
        }}
    """
    return active_style, inactive_style


def get_theme_stylesheet(theme_name):
    """
    Load a QSS stylesheet by canonical theme name.
    Returns the CSS string or empty string on failure.
    """
    canonical = normalize_theme(theme_name)
    if canonical == "light_theme":
        return ""

    qss_path = get_resource_path(os.path.join("themes", f"{canonical}.qss"))
    try:
        with open(qss_path, "r", encoding="utf-8") as f:
            return f.read()
    except OSError as e:
        print(f"Theme '{theme_name}' not found at {qss_path}: {e}")
        return ""


def make_relative_path(absolute_path):
    """
    Converts an absolute path to a relative path if the file is inside
    the program's base directory. Otherwise returns the absolute path unchanged.
    This ensures icon paths stored in the DB are portable when moving the app folder.
    """
    base_path = get_app_dir()

    try:
        relative = os.path.relpath(absolute_path, base_path)
        if not relative.startswith('..'):
            return relative.replace('\\', '/')
    except ValueError:
        pass

    return absolute_path


def open_system_terminal(command):
    """
    Opens the system's default terminal and executes the command.
    Returns True when a terminal was launched, False otherwise.
    """
    try:
        if is_windows():
            subprocess.Popen(f'start "" cmd /k {command}', shell=True)
            return True

        if is_macos():
            escaped = command.replace("\\", "\\\\").replace('"', '\\"')
            subprocess.Popen([
                "osascript", "-e",
                f'tell application "Terminal" to do script "{escaped}" activate'
            ])
            return True

        # Linux: pass bash -lc arguments directly to avoid single-quote breakage
        bash_script = f"{command}; exec bash"
        terminals = [
            ["x-terminal-emulator", "-e", "bash", "-lc", bash_script],
            ["gnome-terminal", "--", "bash", "-lc", bash_script],
            ["konsole", "-e", "bash", "-lc", bash_script],
            ["xfce4-terminal", "--command", f"bash -lc {shlex.quote(bash_script)}"],
            ["alacritty", "-e", "bash", "-lc", bash_script],
            ["kitty", "bash", "-lc", bash_script],
            ["xterm", "-e", "bash", "-lc", bash_script],
        ]
        for term_cmd in terminals:
            try:
                subprocess.Popen(term_cmd)
                return True
            except FileNotFoundError:
                continue
        return False
    except Exception as e:
        print(f"Failed to launch system terminal: {e}")
        return False


def open_browser(url):
    """
    Opens the default web browser with the given URL.
    """
    try:
        if not url.startswith(('http://', 'https://')):
            url = 'https://' + url
        webbrowser.open(url)
    except Exception as e:
        print(f"Error opening browser: {e}")


def clean_text_format(editor_or_cursor, on_after_clean=None):
    """
    Remove rich text formatting (background colors, fonts)
    and leave only plain text.
    Handles both a QTextEdit/QPlainTextEdit widget or a QTextCursor.
    """
    if hasattr(editor_or_cursor, "textCursor"):
        cursor = editor_or_cursor.textCursor()
        editor = editor_or_cursor
    else:
        cursor = editor_or_cursor
        editor = None

    if not cursor.hasSelection():
        cursor.select(QTextCursor.SelectionType.Document)
    
    if cursor.hasSelection():
        text_puro = cursor.selectedText().replace('\u2029', '\n')
        
        clean_char_fmt = QTextCharFormat() 
        clean_block_fmt = QTextBlockFormat()

        cursor.setBlockFormat(clean_block_fmt)
        cursor.setCharFormat(clean_char_fmt)
        cursor.insertText(text_puro, clean_char_fmt)
        
        if editor and hasattr(editor, "setFocus"):
            editor.setFocus()
        
        if on_after_clean and callable(on_after_clean):
            on_after_clean()


def patch_mongita():
    """
    Sincroniza y protege Mongita contra condiciones de carrera multi-proceso
    (p. ej., cuando la IA o scripts externos crean tareas mientras GNU Mau está abierto).
    """
    try:
        import bson
        from mongita.engines import disk_engine
        itrn = sys.intern

        orig_put_metadata = disk_engine.DiskEngine.put_metadata

        def patched_get_file_attrs(self, collection):
            file_attrs_path = self._get_full_path(collection, "$.file_attrs")
            mtime = os.path.getmtime(file_attrs_path) if os.path.exists(file_attrs_path) else 0
            cached_mtime = getattr(self, "_file_attrs_mtime", {}).get(collection, -1)
            if collection not in self._file_attrs or mtime != cached_mtime:
                try:
                    with open(file_attrs_path, "rb") as f:
                        disk_attrs = bson.decode(f.read())
                except FileNotFoundError:
                    disk_attrs = {"loc_idx": {}, "spare_bytes": 0, "total_bytes": 0}
                if collection in self._file_attrs:
                    mem_loc = self._file_attrs[collection].setdefault("loc_idx", {})
                    for k, v in disk_attrs.get("loc_idx", {}).items():
                        if k not in mem_loc:
                            mem_loc[k] = v
                    for k in list(mem_loc.keys()):
                        if k not in disk_attrs.get("loc_idx", {}):
                            mem_loc.pop(k, None)
                    self._file_attrs[collection]["spare_bytes"] = disk_attrs.get("spare_bytes", 0)
                    self._file_attrs[collection]["total_bytes"] = disk_attrs.get("total_bytes", 0)
                else:
                    self._file_attrs[itrn(collection)] = disk_attrs
                if hasattr(self, "_cache") and itrn(collection) in self._cache:
                    self._cache[itrn(collection)].clear()
                if not hasattr(self, "_file_attrs_mtime"):
                    self._file_attrs_mtime = {}
                self._file_attrs_mtime[collection] = mtime
            return self._file_attrs[collection]["loc_idx"]

        def patched_put_metadata(self, collection, metadata):
            file_attrs_path = self._get_full_path(collection, "$.file_attrs")
            mtime = os.path.getmtime(file_attrs_path) if os.path.exists(file_attrs_path) else 0
            cached_mtime = getattr(self, "_file_attrs_mtime", {}).get(collection, -1)
            if os.path.exists(file_attrs_path) and mtime != cached_mtime:
                try:
                    with open(file_attrs_path, "rb") as f:
                        disk_attrs = bson.decode(f.read())
                    mem_loc = self._file_attrs.setdefault(collection, {"total_bytes": 0, "spare_bytes": 0, "loc_idx": {}}).setdefault("loc_idx", {})
                    for k, v in disk_attrs.get("loc_idx", {}).items():
                        if k not in mem_loc:
                            mem_loc[k] = v
                except Exception:
                    pass
            ret = orig_put_metadata(self, collection, metadata)
            if not hasattr(self, "_file_attrs_mtime"):
                self._file_attrs_mtime = {}
            if os.path.exists(file_attrs_path):
                try:
                    self._file_attrs_mtime[collection] = os.path.getmtime(file_attrs_path)
                except Exception:
                    pass
            return ret

        disk_engine.DiskEngine._get_file_attrs = patched_get_file_attrs
        disk_engine.DiskEngine.put_metadata = patched_put_metadata
    except Exception as e:
        print(f"Aviso: No se pudo aplicar el parche multi-proceso de Mongita: {e}")


class VisibleCheckBox(QCheckBox):
    """QCheckBox con indicador de alto contraste uniforme en temas claros y oscuros."""

    BOX_SIZE = 16

    def _effective_icon_size(self):
        if self.icon().isNull():
            return QSize(0, 0)
        size = self.iconSize()
        if not size.isValid() or size.isEmpty():
            return QSize(14, 14)
        return size

    def sizeHint(self):
        fm = self.fontMetrics()
        text = self.text()
        icon_size = self._effective_icon_size()
        has_icon = icon_size.width() > 0

        if not text and not has_icon:
            return QSize(self.BOX_SIZE + 4, self.BOX_SIZE + 4)

        width = self.BOX_SIZE + 4
        if has_icon:
            width += 6 + icon_size.width()
        if text:
            width += (5 if has_icon else 7) + fm.horizontalAdvance(text)
        height = max(self.BOX_SIZE + 4, fm.height() + 4, icon_size.height() + 4)
        return QSize(width + 4, height)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.55)

        box = float(self.BOX_SIZE)
        text = self.text()
        icon = self.icon()
        icon_size = self._effective_icon_size()
        has_icon = not icon.isNull() and icon_size.width() > 0

        x = 2.0 if (text or has_icon) else max(0.0, (self.width() - box) / 2.0)
        y = max(0.0, (self.height() - box) / 2.0)
        rect = QRectF(x, y, box, box)

        tokens = get_theme_tokens(self)
        accent = QColor(tokens["accent"])
        check_fg = QColor(tokens["accent_fg"])
        unchecked_border = QColor("#7a7a7a") if is_monochrome_dark_theme(self) else QColor("#7a828e")
        if self.isChecked():
            painter.setPen(Qt.NoPen)
            painter.setBrush(accent)
            painter.drawRoundedRect(rect, 3.5, 3.5)

            check_pen = QPen(check_fg, 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            painter.setPen(check_pen)
            path = QPainterPath()
            path.moveTo(x + 3.5, y + 8.3)
            path.lineTo(x + 6.7, y + 11.5)
            path.lineTo(x + 12.5, y + 4.7)
            painter.drawPath(path)
        else:
            border_color = accent if self.underMouse() else unchecked_border
            painter.setPen(QPen(border_color, 1.5))
            painter.setBrush(QColor(128, 128, 128, 22))
            painter.drawRoundedRect(rect, 3.5, 3.5)

        cursor_x = int(x + box + 7)
        if has_icon:
            pix = icon.pixmap(icon_size)
            icon_y = max(0, (self.height() - icon_size.height()) // 2)
            painter.drawPixmap(cursor_x, icon_y, pix)
            cursor_x += icon_size.width() + 5

        if text:
            painter.setPen(self.palette().color(QPalette.WindowText))
            painter.drawText(
                cursor_x, 0, max(0, self.width() - cursor_x), self.height(),
                Qt.AlignVCenter | Qt.AlignLeft, text,
            )

        painter.end()


# Aplicar el parche automáticamente al importar utils
patch_mongita()

