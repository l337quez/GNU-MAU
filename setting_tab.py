# pyside imports
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QPushButton, QHBoxLayout,
                               QGridLayout, QFileDialog, QTextEdit, QGroupBox, QCheckBox, QComboBox,
                               QApplication, QDialog, QRadioButton, QButtonGroup, QDialogButtonBox)
from PySide6.QtCore import Slot, QTimer, Qt, QProcess, QSize, QEvent
from pacmanprogress import Pacman
from PySide6.QtWidgets import QMessageBox
from PySide6.QtCore import QThread, Signal
from reusable_progress import CustomProgressBar
# Other imports
import os, json, sys, shutil, subprocess
from datetime import datetime
import urllib.request
import zipfile, tarfile, tempfile
from data_transfer import export_data_zip, import_data_zip
from utils import (OPTIONAL_TAB_KEYS, VisibleCheckBox, get_app_dir, get_back_button_stylesheet,
                   get_config_path, get_fa_icon, get_mongita_dir, get_resource_path,
                   get_storage_dir, get_theme_tokens, is_macos, is_windows,
                   load_config as load_app_config, normalize_theme, normalize_visible_tabs,
                   save_config as save_app_config)
from i18n import tr, set_language, get_language, get_supported_languages

TAB_I18N_KEYS = {
    "project": "tab_project",
    "information": "tab_information",
    "todo": "tab_todo",
    "note": "tab_note",
    "vault": "tab_vault",
    "diagram": "tab_diagram",
    "reminders": "tab_reminders",
}

REPO_VERSION_URL = "https://raw.githubusercontent.com/l337quez/GNU-MAU/main/version.txt"
REPO_RELEASES_URL = "https://api.github.com/repos/l337quez/GNU-MAU/releases/latest"


def _detect_platform_tag():
    if is_windows():
        return "windows"
    if is_macos():
        return "macos"
    return "linux"


def select_release_asset(release_payload, target_os=None, v_nums=""):
    """Select the matching OS asset from a GitHub Release JSON (or file list fallback)."""
    target_os = (target_os or _detect_platform_tag()).lower()
    assets = release_payload.get("assets", []) if isinstance(release_payload, dict) else release_payload
    if not isinstance(assets, list):
        return None

    def _norm(entry):
        return {
            "name": entry.get("name", ""),
            "download_url": entry.get("browser_download_url") or entry.get("download_url") or "",
        }

    candidates = [_norm(a) for a in assets if isinstance(a, dict) and (a.get("browser_download_url") or a.get("download_url"))]
    if not candidates:
        return None

    if target_os == "windows":
        for c in candidates:
            n = c["name"].lower()
            if n.endswith(".zip") and ("win" in n or "gnu mau" in n):
                return c
        for c in candidates:
            if c["name"].lower().endswith(".zip"):
                return c
    elif target_os == "linux":
        for c in candidates:
            n = c["name"].lower()
            if n.endswith((".tar.gz", ".tgz")) and "linux" in n:
                return c
        for c in candidates:
            n = c["name"].lower()
            if n.endswith((".tar.gz", ".tgz")) or n == "gnu-mau":
                return c
    else:
        for c in candidates:
            n = c["name"].lower()
            if ("mac" in n or "darwin" in n) and n.endswith((".tar.gz", ".zip")):
                return c

    if v_nums:
        for c in candidates:
            if v_nums in c["name"] and c["name"].lower().endswith((".zip", ".tar.gz", ".tgz")):
                return c
    return None

class UpdateCheckThread(QThread):
    update_available = Signal(bool, str, str) 
    error_occurred = Signal(str)

    def __init__(self, local_version_path):
        super().__init__()
        self.local_path = local_version_path

    def run(self):
        local_ver = "0.0.0"
        if os.path.exists(self.local_path):
            try:
                with open(self.local_path, 'r') as f:
                    local_ver = f.read().strip()
            except: pass
        
        try:
            with urllib.request.urlopen(REPO_VERSION_URL, timeout=5) as response:
                remote_ver = response.read().decode('utf-8').strip()
        except Exception as e:
            self.error_occurred.emit(f"Error de conexión: {e}")
            return

        def parse(v):
            import re
            parts = re.findall(r'\d+', v)
            return tuple(map(int, parts)) if parts else (0,)

        if parse(remote_ver) > parse(local_ver):
            self.update_available.emit(True, local_ver, remote_ver)
        else:
            self.update_available.emit(False, local_ver, remote_ver)

class DownloadThread(QThread):
    progress = Signal(int)
    finished = Signal(str) # Path to downloaded file
    error = Signal(str)

    def __init__(self, url, dest_path):
        super().__init__()
        self.url = url
        self.dest_path = dest_path

    def run(self):
        try:
            self._last_progress = -1
            def report_hook(count, block_size, total_size):
                if total_size > 0:
                    progress = int(count * block_size * 100 / total_size)
                    if progress != self._last_progress:
                        self.progress.emit(min(progress, 100))
                        self._last_progress = progress

            urllib.request.urlretrieve(self.url, self.dest_path, reporthook=report_hook)
            self.finished.emit(self.dest_path)

        except Exception as e:
            self.error.emit(str(e))

class DiscoveryThread(QThread):
    finished = Signal(dict)
    error = Signal(str)

    def __init__(self, api_url, v_nums, target_os=None):
        super().__init__()
        self.api_url = api_url
        self.v_nums = v_nums
        self.target_os = target_os or _detect_platform_tag()

    def run(self):
        try:
            req = urllib.request.Request(
                self.api_url,
                headers={
                    "User-Agent": "GNU-Mau-Updater",
                    "Accept": "application/vnd.github+json",
                },
            )
            with urllib.request.urlopen(req, timeout=8) as response:
                payload = json.loads(response.read().decode('utf-8'))

            target_file = select_release_asset(payload, self.target_os, self.v_nums)
            if target_file:
                self.finished.emit(target_file)
            else:
                self.error.emit(
                    f"No compatible update package found for {self.target_os} (version {self.v_nums})."
                )
        except Exception as e:
            self.error.emit(str(e))

class ExtractionThread(QThread):
    finished = Signal(object)  # {"mode": "onedir"|"onefile", "path": ..., "root": ...}
    error = Signal(str)

    def __init__(self, archive_path, temp_dir):
        super().__init__()
        self.archive_path = archive_path
        self.temp_dir = temp_dir

    def run(self):
        try:
            extract_path = os.path.join(self.temp_dir, "extracted")
            if os.path.exists(extract_path):
                shutil.rmtree(extract_path, ignore_errors=True)
            os.makedirs(extract_path, exist_ok=True)

            lower = self.archive_path.lower()
            if lower.endswith(".zip"):
                with zipfile.ZipFile(self.archive_path, 'r') as zip_ref:
                    zip_ref.extractall(extract_path)
            elif lower.endswith((".tar.gz", ".tgz")):
                with tarfile.open(self.archive_path, 'r:gz') as tar_ref:
                    base_abs = os.path.abspath(extract_path)
                    for member in tar_ref.getmembers():
                        dest_abs = os.path.abspath(os.path.join(base_abs, member.name))
                        if not (dest_abs == base_abs or dest_abs.startswith(base_abs + os.sep)):
                            raise ValueError(f"Unsafe archive entry: {member.name}")
                    tar_ref.extractall(extract_path)
            elif lower.endswith(".rar"):
                raise Exception("RAR format is not supported natively by Python. Please use .ZIP or .tar.gz for updates.")
            else:
                shutil.unpack_archive(self.archive_path, extract_path)

            for root, dirs, _files in os.walk(extract_path):
                if "_internal" in dirs:
                    new_internal = os.path.join(root, "_internal")
                    self.finished.emit({"mode": "onedir", "path": new_internal, "root": root})
                    return

            for root, _dirs, files in os.walk(extract_path):
                if "gnu-mau" in files:
                    bin_path = os.path.join(root, "gnu-mau")
                    self.finished.emit({"mode": "onefile", "path": bin_path, "root": root})
                    return

            self.error.emit("Could not find '_internal' folder or 'gnu-mau' binary in the update package.")
        except Exception as e:
            self.error.emit(str(e))

class SettingTab(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.info_layout = QVBoxLayout()

        # Barra superior con botón volver a proyectos
        top_nav_layout = QHBoxLayout()
        self.back_button = QPushButton(tr("back_to_projects"))
        self.back_button.setIcon(get_fa_icon("arrow-left", color="#ffffff", size=14))
        self.back_button.setIconSize(QSize(14, 14))
        self.back_button.setCursor(Qt.PointingHandCursor)
        self.back_button.setStyleSheet(get_back_button_stylesheet(self))
        self.back_button.clicked.connect(self.main_window.show_project_tabs_view)
        top_nav_layout.addWidget(self.back_button)
        
        self.title_label = QLabel(tr("settings_title"))
        self.title_label.setStyleSheet("font-size: 16px; font-weight: bold; margin-left: 10px;")
        top_nav_layout.addWidget(self.title_label)
        top_nav_layout.addStretch()
        self.info_layout.addLayout(top_nav_layout)

        # Fila de selectores: Theme y Language
        selectors_layout = QHBoxLayout()
        selectors_layout.setSpacing(25)

        self.theme_layout = QHBoxLayout()
        self.theme_label = QLabel(tr("theme_label"))
        self.theme_combo = QComboBox()
        self.theme_layout.addWidget(self.theme_label)
        self.theme_layout.addWidget(self.theme_combo)
        self.theme_combo.currentIndexChanged.connect(self.change_theme)
        selectors_layout.addLayout(self.theme_layout)

        self.lang_layout = QHBoxLayout()
        self.lang_label = QLabel(tr("language_label"))
        self.lang_combo = QComboBox()
        self.lang_layout.addWidget(self.lang_label)
        self.lang_layout.addWidget(self.lang_combo)
        self.lang_combo.currentIndexChanged.connect(self.change_language)
        selectors_layout.addLayout(self.lang_layout)

        selectors_layout.addStretch()
        self.info_layout.addLayout(selectors_layout)

        # Mapas dinámicos display_name <-> internal_name (se llenan al leer themes/)
        self.theme_map = {"Light Theme": "Light Theme"}
        self.reverse_theme_map = {"Light Theme": "Light Theme"}

        self.sidebar_group = QGroupBox(tr("sidebar_position"))
        sidebar_layout = QHBoxLayout()

        positions = [
            ("pos_left", "Left", Qt.LeftDockWidgetArea),
            ("pos_right", "Right", Qt.RightDockWidgetArea),
            ("pos_top", "Top", Qt.TopDockWidgetArea),
            ("pos_bottom", "Bottom", Qt.BottomDockWidgetArea)
        ]

        self.pos_buttons = []
        for key, text, pos_enum in positions:
            btn = QPushButton(tr(key, text))
            btn.clicked.connect(lambda checked=False, p=pos_enum: self.change_sidebar_pos(p))
            sidebar_layout.addWidget(btn)
            self.pos_buttons.append((btn, key, text))

        self.sidebar_group.setLayout(sidebar_layout)
        self.info_layout.addWidget(self.sidebar_group)

        # Visible Tabs Section (2x4 grid: strictly 2 rows for 7 checkboxes)
        initial_config = self.load_config()
        initial_visible_tabs = normalize_visible_tabs(initial_config.get("visible_tabs"))
        self.visible_tabs_group = QGroupBox(tr("visible_tabs_section"))
        self.visible_tabs_layout = QGridLayout()
        self.visible_tabs_layout.setHorizontalSpacing(18)
        self.visible_tabs_layout.setVerticalSpacing(8)

        self.tab_visibility_checkboxes = {}
        ordered_tab_keys = ("project",) + OPTIONAL_TAB_KEYS
        for idx, tab_key in enumerate(ordered_tab_keys):
            cb = VisibleCheckBox(tr(TAB_I18N_KEYS[tab_key]))
            cb.setCursor(Qt.PointingHandCursor)
            if tab_key == "project":
                cb.setChecked(True)
                cb.setEnabled(False)
                cb.setToolTip(tr("tab_project_always_visible"))
            else:
                cb.setChecked(bool(initial_visible_tabs.get(tab_key, True)))
                cb.toggled.connect(self.on_tab_visibility_toggled)
            self.tab_visibility_checkboxes[tab_key] = cb
            self.visible_tabs_layout.addWidget(cb, idx // 4, idx % 4)

        self.visible_tabs_group.setLayout(self.visible_tabs_layout)
        self.info_layout.addWidget(self.visible_tabs_group)

        # Restoration Section
        db_group = QGroupBox("Database and storage restoration")
        db_group_v_layout = QVBoxLayout()
        
        buttons_layout = QHBoxLayout()
        
        self.manual_restore_btn = QPushButton("Manual restoration")
        self.manual_restore_btn.setFixedWidth(160)
        self.manual_restore_btn.clicked.connect(self.copy_files)
        
        self.auto_restore_btn = QPushButton("Automatic restoration")
        self.auto_restore_btn.setFixedWidth(160)
        # Placeholder for automatic restoration logic
        self.auto_restore_btn.clicked.connect(self.check_updates)

        self.export_zip_btn = QPushButton("Export Data (.zip)")
        self.export_zip_btn.setFixedWidth(160)
        self.export_zip_btn.clicked.connect(self.export_data_zip_ui)

        self.import_zip_btn = QPushButton("Import Data (.zip)")
        self.import_zip_btn.setFixedWidth(160)
        self.import_zip_btn.clicked.connect(self.import_data_zip_ui)
        
        buttons_layout.addWidget(self.manual_restore_btn)
        buttons_layout.addWidget(self.auto_restore_btn)
        buttons_layout.addWidget(self.export_zip_btn)
        buttons_layout.addWidget(self.import_zip_btn)
        buttons_layout.addStretch()
        
        db_group_v_layout.addLayout(buttons_layout)
        
        # Instructional Note
        self.restoration_note = QLabel("<i>Note: for manual restoration you must select the folder where you have the data and then select the _internal folder</i>")
        self.restoration_note.setStyleSheet("""
            QLabel {
                color: #95a5a6;
                font-size: 11px;
                padding: 10px;
                border: 1px solid rgba(149, 165, 166, 0.2);
                border-radius: 5px;
                background-color: rgba(149, 165, 166, 0.05);
                margin-top: 5px;
            }
        """)
        self.restoration_note.setWordWrap(True)
        db_group_v_layout.addWidget(self.restoration_note)

        db_group.setLayout(db_group_v_layout)
        self.info_layout.addWidget(db_group)

        self.check_update_btn = QPushButton("Find Updates")
        self.check_update_btn.setFixedWidth(140) 
        self.check_update_btn.clicked.connect(self.check_updates)
        self.info_layout.addWidget(self.check_update_btn)

        # Tray checkbox
        self.tray_checkbox = QCheckBox("Minimize to tray when closing")
        self.tray_checkbox.toggled.connect(self.toggle_tray_behavior)
        self.info_layout.addWidget(self.tray_checkbox)

        # AI Integration checkbox
        self.ai_checkbox = QCheckBox("Allow AI to create and manage tasks (AI Integration)")
        self.ai_checkbox.setToolTip("Enables AI assistants to create and manage tasks and notes in GNU Mau.")
        self.ai_checkbox.setIcon(get_fa_icon('sparkles', color='#9cdcfe', size=18))
        self.ai_checkbox.setIconSize(QSize(18, 18))
        self.ai_checkbox.toggled.connect(self.toggle_ai_integration)
        self.info_layout.addWidget(self.ai_checkbox)

        # Reusable progress bar
        self.progress_bar = CustomProgressBar()
        self.info_layout.addWidget(self.progress_bar)

        # Área de texto para mostrar mensajes de error o estado
        self.status_text = QTextEdit()
        self.status_text.setReadOnly(True)
        self.info_layout.addWidget(self.status_text)

        self.setLayout(self.info_layout)

        # Load config from JSON file
        config = self.load_config()
        self.current_theme = normalize_theme(config.get("theme", "Light Theme"))

        tray_setting = config.get("minimize_to_tray", True)
        self.tray_checkbox.blockSignals(True)
        self.tray_checkbox.setChecked(bool(tray_setting))
        self.tray_checkbox.blockSignals(False)

        ai_setting = config.get("enable_ai_integration", True)
        self.ai_checkbox.blockSignals(True)
        self.ai_checkbox.setChecked(bool(ai_setting))
        self.ai_checkbox.blockSignals(False)
        
        self.load_available_themes()
        self.load_available_languages()
        
        # Set selection in combo box without triggering change_theme twice
        display_name = self.reverse_theme_map.get(self.current_theme)
        if not display_name:
            display_name = self.current_theme.replace('_', ' ').title()
            self.theme_map[display_name] = self.current_theme
            self.reverse_theme_map[self.current_theme] = display_name
        index = self.theme_combo.findText(display_name)
        if index >= 0:
            self.theme_combo.blockSignals(True)
            self.theme_combo.setCurrentIndex(index)
            self.theme_combo.blockSignals(False)
        
        self.apply_theme(self.current_theme)

    def get_config_path(self):
        """Shared configuration path (same file used by main.py)."""
        return get_config_path()

    def save_config(self, updated_data):
        """Persist configuration through the shared helper (normalized theme)."""
        config = save_app_config(updated_data)
        if hasattr(self.main_window, "config"):
            self.main_window.config = config
        return config

    def load_config(self):
        return load_app_config()

    def get_qss_path(self, theme_name):
        return get_resource_path(os.path.join("themes", f"{normalize_theme(theme_name)}.qss"))

    def load_available_themes(self):
        """Carga los temas y construye el mapeo dinámico display <-> interno."""
        self.theme_combo.blockSignals(True)
        self.theme_combo.clear()
        self.theme_map = {"Light Theme": "Light Theme"}
        self.reverse_theme_map = {"Light Theme": "Light Theme"}
        self.theme_combo.addItem("Light Theme")

        themes_dir = get_resource_path("themes")
        if os.path.exists(themes_dir):
            for file in sorted(os.listdir(themes_dir)):
                if not file.endswith(".qss"):
                    continue
                internal_name = normalize_theme(file[:-4])
                if internal_name == "Light Theme":
                    # light_theme.qss ya está representado por "Light Theme"
                    continue
                display_name = internal_name.replace("_", " ").title()
                self.theme_map[display_name] = internal_name
                self.reverse_theme_map[internal_name] = display_name
                if self.theme_combo.findText(display_name) == -1:
                    self.theme_combo.addItem(display_name)
        self.theme_combo.blockSignals(False)

    def load_available_languages(self):
        self.lang_combo.blockSignals(True)
        self.lang_combo.clear()
        supported = get_supported_languages()
        current = get_language()
        current_idx = 0
        for i, (code, name) in enumerate(supported.items()):
            self.lang_combo.addItem(name, code)
            if code == current:
                current_idx = i
        self.lang_combo.setCurrentIndex(current_idx)
        self.lang_combo.blockSignals(False)

    def change_language(self, index):
        code = self.lang_combo.itemData(index) if index >= 0 else self.lang_combo.currentData()
        if code:
            set_language(code)
            self.save_config({"language": code})
            self.retranslate_ui()
            if hasattr(self.main_window, "retranslate_ui"):
                self.main_window.retranslate_ui()

    def _apply_theme_styles(self):
        if hasattr(self, "back_button"):
            self.back_button.setStyleSheet(get_back_button_stylesheet(self))
            self.back_button.setIcon(
                get_fa_icon("arrow-left", color=get_theme_tokens(self)["back_btn_fg"], size=14)
            )
        if hasattr(self, "ai_checkbox"):
            self.ai_checkbox.setIcon(get_fa_icon('sparkles', color='#9cdcfe', size=18))
            self.ai_checkbox.setIconSize(QSize(18, 18))

    def changeEvent(self, event):
        if event.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange, QEvent.StyleChange):
            self._apply_theme_styles()
        super().changeEvent(event)

    def retranslate_ui(self):
        self.back_button.setText(tr("back_to_projects"))
        self.back_button.setIcon(get_fa_icon("arrow-left", color=get_theme_tokens(self)["back_btn_fg"], size=14))
        self.back_button.setIconSize(QSize(14, 14))
        self.title_label.setText(tr("settings_title"))
        self.theme_label.setText(tr("theme_label"))
        self.lang_label.setText(tr("language_label"))
        if hasattr(self, "sidebar_group"):
            self.sidebar_group.setTitle(tr("sidebar_position"))
        if hasattr(self, "pos_buttons"):
            for btn, key, default in self.pos_buttons:
                btn.setText(tr(key, default))
        if hasattr(self, "visible_tabs_group"):
            self.visible_tabs_group.setTitle(tr("visible_tabs_section"))
        if hasattr(self, "tab_visibility_checkboxes"):
            for tab_key, cb in self.tab_visibility_checkboxes.items():
                cb.setText(tr(TAB_I18N_KEYS[tab_key]))
                if tab_key == "project":
                    cb.setToolTip(tr("tab_project_always_visible"))
        self.tray_checkbox.setText(tr("minimize_to_tray"))
        self.ai_checkbox.setText(tr("allow_ai"))
        self.ai_checkbox.setToolTip(tr("allow_ai_tooltip"))
        self.ai_checkbox.setIcon(get_fa_icon('sparkles', color='#9cdcfe', size=18))
        self.ai_checkbox.setIconSize(QSize(18, 18))
        self.check_update_btn.setText(tr("check_updates"))

    @Slot(bool)
    def on_tab_visibility_toggled(self, _checked=False):
        visible_tabs = {
            tab_key: self.tab_visibility_checkboxes[tab_key].isChecked()
            for tab_key in OPTIONAL_TAB_KEYS
            if tab_key in self.tab_visibility_checkboxes
        }
        self.save_config({"visible_tabs": visible_tabs})
        if hasattr(self.main_window, "apply_visible_tabs"):
            self.main_window.apply_visible_tabs()

    def sync_visible_tabs_ui(self):
        cfg = getattr(self.main_window, "config", None) or self.load_config()
        visible_tabs = normalize_visible_tabs(cfg.get("visible_tabs"))
        for tab_key in OPTIONAL_TAB_KEYS:
            cb = self.tab_visibility_checkboxes.get(tab_key)
            if cb is not None:
                cb.blockSignals(True)
                cb.setChecked(bool(visible_tabs.get(tab_key, True)))
                cb.blockSignals(False)

    def apply_theme(self, theme_name):
        """Apply a theme through MainWindow so both stay consistent."""
        if hasattr(self.main_window, "apply_theme"):
            if not self.main_window.apply_theme(theme_name):
                self.status_text.append(f"Error: No se encontró {normalize_theme(theme_name)}.qss")
            return

        # Fallback for standalone usage of the widget
        from utils import get_theme_stylesheet
        stylesheet = get_theme_stylesheet(theme_name)
        if stylesheet is None:
            self.status_text.append(f"Error: No se encontró {normalize_theme(theme_name)}.qss")
        else:
            self.main_window.setStyleSheet(stylesheet)

    @Slot(int)
    def change_theme(self, index):
        display_name = self.theme_combo.itemText(index)
        internal_name = self.theme_map.get(display_name)
        if not internal_name:
            internal_name = normalize_theme(display_name)
            self.theme_map[display_name] = internal_name
            self.reverse_theme_map[internal_name] = display_name
        self.apply_theme(internal_name)
        self.save_config({"theme": internal_name})
        self.current_theme = internal_name

    @Slot(int)
    def change_sidebar_pos(self, pos_enum):
        """Call the function in Main to move the sidebar"""
        if hasattr(self.main_window, 'move_sidebar'):
            self.main_window.move_sidebar(pos_enum)
            self.status_text.append("Sidebar position updated.")



    @Slot()
    def copy_files(self):
        """
        Restore storage and mongita_data from a selected `_internal` folder
        using native Python file operations (Windows, Linux and macOS).
        """
        source_dir = QFileDialog.getExistingDirectory(self, "Seleccionar carpeta _internal de origen")

        if not source_dir:
            return

        if os.path.basename(os.path.normpath(source_dir)) != "_internal":
            QMessageBox.warning(self, "Incorrect folder",
                                "You must specifically select the folder named '_internal'.")
            return

        storage_src = os.path.join(source_dir, "storage")
        mongita_src = os.path.join(source_dir, "mongita_data")
        version_src = os.path.join(source_dir, "version.txt")

        if not any((os.path.isdir(storage_src),
                    os.path.isdir(mongita_src),
                    os.path.exists(version_src))):
            QMessageBox.warning(
                self, "Nothing to restore",
                "The selected _internal folder does not contain storage, mongita_data or version.txt.")
            return

        reply = QMessageBox.question(
            self, "Confirm restoration",
            "The current database and files will be replaced by the selected data.\n\nContinue?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            return

        self.status_text.append("Restoring data...")
        try:
            # Release the database files before they are replaced
            self._close_database()

            restored = []
            if os.path.isdir(storage_src):
                self._replace_tree(storage_src, get_storage_dir())
                restored.append("storage")
            if os.path.isdir(mongita_src):
                self._replace_tree(mongita_src, get_mongita_dir())
                restored.append("mongita_data")
            if os.path.exists(version_src):
                shutil.copy2(version_src, os.path.join(get_app_dir(), "version.txt"))
                restored.append("version.txt")

            self.status_text.append(f"Restored: {', '.join(restored)}")
            QMessageBox.information(
                self, "Restoration completed",
                f"Restored: {', '.join(restored)}.\n\nThe application will restart to load the restored data.")
            self._restart_application()

        except Exception as e:
            error_msg = f"Error in copy_files: {e}"
            self.status_text.append(error_msg)
            QMessageBox.critical(self, "Error", f"Failed to restore data: {e}")

    def _backup_current_data(self):
        """Create a timestamped backup of mongita_data and storage in backup_before_update/."""
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_root = os.path.join(get_app_dir(), "backup_before_update", f"import_{stamp}")
        os.makedirs(backup_root, exist_ok=True)
        mongita_dir = get_mongita_dir()
        storage_dir = get_storage_dir()
        if os.path.isdir(mongita_dir):
            shutil.copytree(mongita_dir, os.path.join(backup_root, "mongita_data"), dirs_exist_ok=True)
        if os.path.isdir(storage_dir):
            shutil.copytree(storage_dir, os.path.join(backup_root, "storage"), dirs_exist_ok=True)
        return backup_root

    @Slot()
    def export_data_zip_ui(self):
        """Export all projects, DB collections, and storage files into a single ZIP."""
        db = getattr(self.main_window, "db", None)
        if db is None:
            QMessageBox.warning(self, "Export Data", "No active database connection found.")
            return

        default_name = f"gnu-mau-export-{datetime.now().strftime('%Y%m%d-%H%M')}.zip"
        zip_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export GNU Mau Data",
            default_name,
            "ZIP Archives (*.zip)",
        )
        if not zip_path:
            return
        if not zip_path.lower().endswith(".zip"):
            zip_path += ".zip"

        version_str = ""
        v_path = get_resource_path("version.txt")
        if os.path.exists(v_path):
            try:
                with open(v_path, "r", encoding="utf-8") as fh:
                    version_str = fh.read().strip()
            except Exception:
                pass

        try:
            summary = export_data_zip(
                db,
                get_storage_dir(),
                zip_path,
                include_storage=True,
                app_version=version_str,
            )
            colls = ", ".join(f"{k}: {v}" for k, v in summary["collections"].items())
            msg = (
                f"Exported to: {zip_path}\n"
                f"Collections: {colls}\n"
                f"Storage files: {summary['files_exported']}"
            )
            self.status_text.append(msg)
            QMessageBox.information(self, "Export Completed", msg)
        except Exception as e:
            self.status_text.append(f"Export error: {e}")
            QMessageBox.critical(self, "Export Error", f"Failed to export data: {e}")

    @Slot()
    def import_data_zip_ui(self):
        """Import a GNU Mau ZIP archive in Merge (add without deleting) or Replace mode."""
        db = getattr(self.main_window, "db", None)
        if db is None:
            QMessageBox.warning(self, "Import Data", "No active database connection found.")
            return

        zip_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select GNU Mau Export ZIP",
            "",
            "ZIP Archives (*.zip)",
        )
        if not zip_path:
            return

        dlg = ImportDataDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return

        mode = dlg.selected_mode()
        include_storage = dlg.include_storage_cb.isChecked()
        keep_conflict_copy = dlg.keep_conflict_cb.isChecked()
        create_backup = dlg.backup_cb.isChecked()

        if mode == "replace":
            confirm = QMessageBox.warning(
                self,
                "Confirm Replace All",
                "This will DELETE all existing projects, notes, TODOs, reminders, and storage files before importing.\n\nContinue?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if confirm != QMessageBox.Yes:
                return

        try:
            if create_backup:
                bkp = self._backup_current_data()
                self.status_text.append(f"Automatic backup created: {bkp}")

            stats = import_data_zip(
                db,
                get_storage_dir(),
                zip_path,
                mode=mode,
                include_storage=include_storage,
                keep_conflict_copy=keep_conflict_copy,
            )

            if hasattr(self.main_window, "load_projects"):
                self.main_window.load_projects()
            if hasattr(self.main_window, "show_create_project_form"):
                self.main_window.show_create_project_form()

            summary_lines = [
                f"Import completed ({stats['mode']}):",
                f"  Projects added: {stats['projects_added']} | merged: {stats['projects_merged']}",
                f"  Items added: {stats['items_added']} | skipped (already existed): {stats['items_skipped']}",
                f"  Files added: {stats['files_added']} | skipped: {stats['files_skipped']} | renamed conflicts: {stats['files_renamed']}",
            ]
            if stats["conflicts"]:
                summary_lines.append("  Conflicts:")
                summary_lines.extend(f"    - {c}" for c in stats["conflicts"][:10])
                if len(stats["conflicts"]) > 10:
                    summary_lines.append(f"    ... and {len(stats['conflicts']) - 10} more.")

            summary_text = "\n".join(summary_lines)
            self.status_text.append(summary_text)
            QMessageBox.information(self, "Import Completed", summary_text)
        except Exception as e:
            self.status_text.append(f"Import error: {e}")
            QMessageBox.critical(self, "Import Error", f"Failed to import data: {e}")

    def _close_database(self):
        """Close the Mongita client so its files can be moved/replaced."""
        client = getattr(self.main_window, "client", None)
        if client is not None:
            try:
                client.close()
            except Exception as e:
                print(f"Could not close the database: {e}")

    @staticmethod
    def _merge_tree(source, destination):
        """Copy the contents of `source` into `destination`, keeping extras."""
        os.makedirs(destination, exist_ok=True)
        shutil.copytree(source, destination, dirs_exist_ok=True)

    @staticmethod
    def _replace_tree(source, destination):
        """
        Replace `destination` with a copy of `source` using a staging folder,
        so a failed copy does not destroy the current data.
        """
        source = os.path.abspath(source)
        destination = os.path.abspath(destination)
        parent = os.path.dirname(destination) or "."
        os.makedirs(parent, exist_ok=True)

        staging_root = tempfile.mkdtemp(prefix=".mau_restore_", dir=parent)
        staged = os.path.join(staging_root, os.path.basename(destination))
        old = None
        try:
            shutil.copytree(source, staged)
            if os.path.exists(destination):
                old = os.path.join(staging_root, ".old")
                shutil.move(destination, old)
            shutil.move(staged, destination)
        except Exception:
            if old and os.path.exists(old) and not os.path.exists(destination):
                shutil.move(old, destination)
            raise
        finally:
            shutil.rmtree(staging_root, ignore_errors=True)

    def _restart_application(self):
        """Restart the app with the interpreter/executable that is running it."""
        app_dir = get_app_dir()
        if getattr(sys, "frozen", False):
            program, arguments = sys.executable, []
        else:
            program, arguments = sys.executable, [os.path.join(app_dir, "main.py")]

        started = False
        try:
            result = QProcess.startDetached(program, arguments, app_dir)
            started = result[0] if isinstance(result, tuple) else bool(result)
        except Exception as e:
            print(f"QProcess restart failed: {e}")

        if not started:
            try:
                subprocess.Popen([program, *arguments], cwd=app_dir, start_new_session=True)
            except Exception as e:
                QMessageBox.critical(self, "Restart failed",
                                     f"Restored successfully, but the application could not restart: {e}")
                return

        QApplication.quit()

    @Slot()
    def on_backup_finished(self):
        self.status_text.append("Respaldo completado.")
        self.timer.stop()

    @Slot()
    def on_load_finished(self):
        self.status_text.append("Carga completada.")
        self.timer.stop()

    @Slot(bool)
    def toggle_tray_behavior(self, checked):
        self.save_config({"minimize_to_tray": checked})
        
        if hasattr(self.main_window, 'config'):
            self.main_window.config["minimize_to_tray"] = checked
        self.status_text.append(f"Minimize to tray: {'Enabled' if checked else 'Disabled'}")

    @Slot(bool)
    def toggle_ai_integration(self, checked):
        self.save_config({"enable_ai_integration": checked})
        if hasattr(self.main_window, 'config'):
            self.main_window.config["enable_ai_integration"] = checked
        self.status_text.append(f"AI Integration: {'Enabled' if checked else 'Disabled'}")


    def check_updates(self):
        """
        Start finding updates
        """
        self.status_text.append("Searching for updates...")
        self.check_update_btn.setEnabled(False)

        # Search for version.txt in the same folder as the executable/script
        base_path = get_app_dir()
        if not os.path.exists(os.path.join(base_path, "version.txt")):
             base_path = os.path.dirname(os.path.abspath(__file__))
        
        version_path = os.path.join(base_path, "version.txt")

        self.update_thread = UpdateCheckThread(version_path)
        self.update_thread.update_available.connect(self.on_update_result)
        self.update_thread.error_occurred.connect(self.on_update_error)
        self.update_thread.finished.connect(lambda: self.check_update_btn.setEnabled(True))
        self.update_thread.start()

    @Slot(bool, str, str)
    def on_update_result(self, is_available, local, remote):
        if is_available:
            msg = f"¡Versión {remote} disponible! (Actual: {local})\n\n¿Desea actualizar automáticamente?"
            reply = QMessageBox.question(self, "Update Available", msg, 
                                         QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            
            if reply == QMessageBox.Yes:
                self.start_auto_update(remote)
            elif reply == QMessageBox.No:
                import webbrowser
                webbrowser.open("https://github.com/l337quez/GNU-MAU")
        else:
            QMessageBox.information(self, "Update", f"You're up to date ({local}).")
            self.status_text.append("System is up to date.")

    def start_auto_update(self, version):
        self.status_text.append(f"Searching GitHub Releases for version {version}...")
        self.progress_bar.start(text="Finding Update")

        import re
        parts = re.findall(r'\d+', version)
        v_nums = ".".join(parts)

        self.discovery_thread = DiscoveryThread(REPO_RELEASES_URL, v_nums)
        self.discovery_thread.finished.connect(lambda info: self.download_target(info, version))
        self.discovery_thread.error.connect(self.on_download_error)
        self.discovery_thread.start()

    def download_target(self, file_info, version):
        file_name = file_info['name']
        download_url = file_info['download_url']
        
        self.status_text.append(f"Found: {file_name}. Downloading...")
        self.progress_bar.start(text="Downloading Update")
        
        if not hasattr(self, 'temp_dir'):
            self.temp_dir = tempfile.mkdtemp()
            
        lower = file_name.lower()
        if lower.endswith(".tar.gz"):
            extension = ".tar.gz"
        elif lower.endswith(".tgz"):
            extension = ".tgz"
        elif lower.endswith(".rar"):
            extension = ".rar"
        else:
            extension = ".zip"
        self.download_path = os.path.join(self.temp_dir, f"update_{version}{extension}")
        
        self.download_thread = DownloadThread(download_url, self.download_path)
        self.download_thread.progress.connect(self.progress_bar.update_progress)
        self.download_thread.finished.connect(lambda path: self.start_extraction(path, version))
        self.download_thread.error.connect(self.on_download_error)
        self.download_thread.start()

    def on_download_error(self, error):
        self.status_text.append(f"Update Error: {error}")
        self.progress_bar.reset()
        QMessageBox.critical(self, "Update Error", f"Failed to process update: {error}")



    def start_extraction(self, archive_path, version):
        self.status_text.append("Extracting update...")
        self.progress_bar.set_text("Extracting Update")
        
        self.extraction_thread = ExtractionThread(archive_path, self.temp_dir)
        self.extraction_thread.finished.connect(lambda path: self.on_extraction_finished(path, version))
        self.extraction_thread.error.connect(lambda err: self.on_extraction_error(err, archive_path))
        self.extraction_thread.start()

    def on_extraction_finished(self, new_internal, version):
        self.status_text.append("Update extracted. Preparing installation...")
        self.install_update(new_internal, version)

    def on_extraction_error(self, error, archive_path):
        self.status_text.append(f"Extraction Error: {error}")
        self.progress_bar.reset()
        QMessageBox.critical(self, "Update Error", f"Failed to extract update: {error}")

    def _backup_data(self, backup_dir):
        """
        Copy the current storage/mongita_data into <backup_dir>/data.
        Returns the backup directory, or None when there was nothing to back up.
        """
        data_backup = os.path.join(backup_dir, "data")
        os.makedirs(data_backup, exist_ok=True)

        copied = False
        for source, name in ((get_storage_dir(), "storage"),
                             (get_mongita_dir(), "mongita_data")):
            if not os.path.isdir(source):
                continue
            target = os.path.join(data_backup, name)
            if os.path.exists(target):
                shutil.rmtree(target)
            shutil.copytree(source, target)
            copied = True

        return data_backup if copied else None

    def install_update(self, update_info, version):
        """
        Install an extracted update supporting both Windows (onedir `_internal`)
        and Linux (onefile `gnu-mau`) using native Python file operations.
        """
        if isinstance(update_info, dict):
            mode = update_info.get("mode", "onedir")
            src_path = update_info.get("path", "")
            src_root = update_info.get("root") or os.path.dirname(src_path)
        else:
            mode = "onedir"
            src_path = update_info
            src_root = os.path.dirname(src_path)

        base_path = get_app_dir()
        storage_dest = get_storage_dir()
        mongita_dest = get_mongita_dir()
        backup_dir = os.path.join(base_path, "backup_before_update")

        if not getattr(sys, "frozen", False):
            try:
                self._backup_data(backup_dir)
                self.status_text.append(f"Data backup created in {backup_dir}")
                QMessageBox.information(
                    self, "Development mode",
                    "GNU Mau is running from source, so only the data backup was created.\n\n"
                    "To apply core changes, update the checkout or rebuild the Podman image.")
            except Exception as e:
                QMessageBox.critical(self, "Update Error", f"Failed to back up data: {e}")
            return

        reply = QMessageBox.question(
            self, "Install update",
            "GNU Mau will close, install the update and restart.\n"
            "Your data will be backed up in 'backup_before_update'.\n\nContinue?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            return

        dest_internal = os.path.join(base_path, "_internal")

        def find_src_path(name):
            for folder in (src_path, src_root):
                if not folder:
                    continue
                candidate = os.path.join(folder, name)
                if os.path.exists(candidate):
                    return candidate
            return None

        version_src = find_src_path("version.txt")
        version_dest = os.path.join(base_path, "version.txt")

        try:
            self.progress_bar.set_text("Installing Update")
            self.status_text.append("Closing database...")
            self._close_database()

            # 1. Back up the current data (the originals stay in place for now)
            self.status_text.append("Backing up user data...")
            backup_data = self._backup_data(backup_dir)

            # 2. Update application files
            if mode == "onefile" and os.path.isfile(src_path):
                self.status_text.append("Updating Linux binary...")
                exe_target = sys.executable
                staged_bin = os.path.join(os.path.dirname(exe_target), ".gnu-mau.update")
                shutil.copy2(src_path, staged_bin)
                os.chmod(staged_bin, 0o755)
                os.replace(staged_bin, exe_target)
            elif os.path.isdir(src_path):
                self.status_text.append("Updating application files...")
                self._merge_tree(src_path, dest_internal)
                exe_src = find_src_path("GNU Mau.exe")
                if exe_src and is_windows():
                    shutil.copy2(exe_src, os.path.join(base_path, "GNU Mau.exe.new"))

            # 3. Restore user data: the backup always wins over the update's
            #    bundled data. If there was no previous data, use the update's.
            self.status_text.append("Restoring user data...")
            for name, destination in (("storage", storage_dest),
                                      ("mongita_data", mongita_dest)):
                backup_src = os.path.join(backup_data, name) if backup_data else None
                fresh_src = find_src_path(name)
                if backup_src and os.path.isdir(backup_src):
                    self._replace_tree(backup_src, destination)
                elif fresh_src and os.path.isdir(fresh_src):
                    self._replace_tree(fresh_src, destination)

            # 4. Update the version file
            if version_src:
                shutil.copy2(version_src, version_dest)

            self.progress_bar.reset()
            self.status_text.append(f"Update {version} installed. Restarting...")
            QMessageBox.information(
                self, "Update installed",
                f"Version {version} was installed.\n"
                f"A backup of your data is available in:\n{backup_dir}\n\n"
                "The application will restart now.")
            self._restart_application()

        except Exception as e:
            self.progress_bar.reset()
            self.status_text.append(f"Installation Error: {e}")
            QMessageBox.critical(
                self, "Update Error",
                f"Failed to install the update: {e}\n\n"
                f"Your data backup is in: {backup_dir}")

    @Slot(str)
    def on_update_error(self, error_msg):
        self.status_text.append(error_msg)
        QMessageBox.warning(self, "Error", error_msg)


class ImportDataDialog(QDialog):
    """Dialog to choose between Merge (add without deleting) and Replace All import modes."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import GNU Mau Data")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        mode_group = QGroupBox("Import Mode")
        mode_layout = QVBoxLayout(mode_group)

        self.merge_radio = QRadioButton("Agregar sin borrar (Fusionar con lo existente)")
        self.merge_radio.setChecked(True)
        self.replace_radio = QRadioButton("Agregar borrando todo lo que existe (Reemplazar todo)")

        self.mode_btn_group = QButtonGroup(self)
        self.mode_btn_group.addButton(self.merge_radio)
        self.mode_btn_group.addButton(self.replace_radio)

        mode_layout.addWidget(self.merge_radio)
        mode_layout.addWidget(self.replace_radio)

        self.warning_label = QLabel(
            "Warning: Replace mode deletes all current projects, notes, TODOs, reminders, and storage files."
        )
        self.warning_label.setStyleSheet("color: #e74c3c; font-size: 11px;")
        self.warning_label.setWordWrap(True)
        self.warning_label.setVisible(False)
        mode_layout.addWidget(self.warning_label)
        layout.addWidget(mode_group)

        opts_group = QGroupBox("Options")
        opts_layout = QVBoxLayout(opts_group)

        self.include_storage_cb = QCheckBox("Incluir archivos del Baúl (.md) y Diagramas (.json)")
        self.include_storage_cb.setChecked(True)

        self.keep_conflict_cb = QCheckBox("Si un archivo ya existe con cambios, guardar copia (_imported)")
        self.keep_conflict_cb.setChecked(True)

        self.backup_cb = QCheckBox("Crear respaldo automático antes de importar")
        self.backup_cb.setChecked(True)

        opts_layout.addWidget(self.include_storage_cb)
        opts_layout.addWidget(self.keep_conflict_cb)
        opts_layout.addWidget(self.backup_cb)
        layout.addWidget(opts_group)

        self.replace_radio.toggled.connect(self._on_mode_toggled)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_mode_toggled(self, replace_checked: bool):
        self.warning_label.setVisible(replace_checked)
        self.keep_conflict_cb.setEnabled(not replace_checked)

    def selected_mode(self) -> str:
        return "replace" if self.replace_radio.isChecked() else "merge"
