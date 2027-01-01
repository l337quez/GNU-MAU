from mongita import MongitaClientDisk
try:
    from mongita.engines.disk_engine import DiskEngine
    _orig_get_doc = DiskEngine.get_doc

    def _safe_get_doc(self, collection, doc_id):
        try:
            return _orig_get_doc(self, collection, doc_id)
        except AssertionError:
            try:
                loc_idx = self._get_file_attrs(collection)
                loc_idx.pop(str(doc_id), None)
                if hasattr(self, "_cache") and collection in self._cache:
                    self._cache[collection].pop(str(doc_id), None)
            except Exception:
                pass
            return None

    DiskEngine.get_doc = _safe_get_doc
except Exception as e:
    print(f"Mongita safe patch notice: {e}")
from PySide6.QtWidgets import (QApplication, QMainWindow, QTabWidget, QBoxLayout,
                               QWidget, QVBoxLayout, QHBoxLayout, QSystemTrayIcon,
                               QMenu, QListWidget, QScrollArea, QLabel,
                               QDockWidget, QListWidgetItem, QPushButton, QFrame,
                               QDialog, QLineEdit, QAbstractItemView)
from PySide6.QtGui import (QIcon, QAction, QPixmap, QMovie, QFontDatabase,
                           QPainter, QColor, QPen, QShortcut, QKeySequence)
from PySide6.QtCore import Slot, Qt, QEvent, QTimer, QSize, Signal
from PySide6.QtWidgets import QSizePolicy, QStackedWidget
import sys, os, shutil
from bson.objectid import ObjectId
try:
    from dotenv import load_dotenv
except ImportError:  # python-dotenv is optional at runtime
    load_dotenv = None
# Mau resources
from about_tab import AboutTab
from setting_tab import SettingTab
from icon import icon
from project_tab import ProjectTab
from project_info_tab import ProjectInfoTab
from project_todo_tab import ProjectTodoTab
from project_note_tab import ProjectNoteTab
from project_vault_tab import ProjectVaultTab, read_vault_md_text
from project_diagram_tab import ProjectDiagramTab
from project_reminder_tab import (
    ProjectReminderTab, ReminderMonitor, compute_reminder_status, format_due_display
)
from tools import CurlWrapperTab
from utils import (get_resource_path, clean_text_format, is_windows,
                   get_storage_dir, get_mongita_dir, get_config_path,
                   load_config, save_config, get_theme_stylesheet, get_data_dir, get_fa_icon,
                   get_back_button_stylesheet, get_theme_tokens,
                   is_dark_theme, is_monochrome_dark_theme, normalize_theme, normalize_visible_tabs)
from i18n import tr, set_language


if load_dotenv is not None:
    load_dotenv()

# Tamaño cuadrado uniforme para los controles del rail y sus iconos.
SQUARE_SIZE = 48
ICON_SIZE = 40
ICON_MARGIN = 2


def make_square_pixmap(source, canvas=ICON_SIZE, margin=ICON_MARGIN):
    """
    Centra un pixmap dentro de un lienzo cuadrado transparente sin recortarlo
    ni deformarlo (Qt.KeepAspectRatio + margen interno de respiración).
    """
    if source is None or source.isNull():
        return QPixmap()

    target = QPixmap(canvas, canvas)
    target.fill(Qt.transparent)

    inner = max(1, canvas - margin * 2)
    scaled = source.scaled(inner, inner, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    painter = QPainter(target)
    painter.drawPixmap(
        (canvas - scaled.width()) // 2,
        (canvas - scaled.height()) // 2,
        scaled,
    )
    painter.end()
    return target


def square_icon(source):
    """QIcon cuadrado (36x36) para listas y previews."""
    return QIcon(make_square_pixmap(source, ICON_SIZE, ICON_MARGIN))


if is_windows():
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(u'CompanyName.ProductName.SubProduct.VersionInformation')

class GIFLabel(QLabel):
    def __init__(self, gif_path):
        super().__init__()
        self.movie_obj = None 
        resolved_path = get_resource_path(gif_path)
        if os.path.exists(resolved_path):
            self.movie_obj = QMovie(resolved_path)
            self.setMovie(self.movie_obj)
            self.movie_obj.start()
        else:
            fallback = get_resource_path("assets/project_images/default_icon.png")
            if os.path.exists(fallback):
                self.setPixmap(QPixmap(fallback).scaled(32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation))

        # if os.path.exists(gif_path):
        #     self.movie_obj = QMovie(gif_path)
        #     self.setMovie(self.movie_obj)
        #     self.movie_obj.start()

    def currentPixmap(self):
        if isinstance(self.movie_obj, QMovie) and self.movie_obj.isValid():
            return self.movie_obj.currentPixmap()
        return QPixmap()


class ProjectDockWidget(QDockWidget):
    """
    Sidebar dock widget for Projects.
    Prevents closing or disappearing when detached as a floating window.
    If the close event is triggered, it re-docks itself back to the main window.
    """
    def __init__(self, title, parent=None):
        super().__init__(title, parent)
        self.topLevelChanged.connect(self._on_top_level_changed)

    def _on_top_level_changed(self, floating):
        if floating:
            # Strip close button hint from the floating window decorations
            self.setWindowFlags((self.windowFlags() | Qt.CustomizeWindowHint) & ~Qt.WindowCloseButtonHint)
            self.show()

    def closeEvent(self, event):
        event.ignore()
        if self.isFloating():
            self.setFloating(False)


class ProjectSidebarListWidget(QListWidget):
    """QListWidget reordenable directamente con el ratón en modo lista, rail colapsado y horizontal."""

    reordered = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._drag_start_pos = None
        self._drag_src_row = -1
        self._is_dragging = False
        self._drop_row = -1
        self._ensure_drag_drop_config()

    def _ensure_drag_drop_config(self):
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setDragEnabled(False)
        self.setAcceptDrops(False)
        self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.NoDragDrop)

    def _compute_drop_row(self, pos) -> int:
        count = self.count()
        if count == 0:
            return 0
        horizontal = self.flow() == QListWidget.LeftToRight
        for i in range(count):
            rect = self.visualItemRect(self.item(i))
            if not rect.isValid():
                continue
            center = rect.center()
            if (pos.x() < center.x()) if horizontal else (pos.y() < center.y()):
                return i
        return count

    def move_row_to_point(self, src_row: int, pos) -> bool:
        """Reordena el ítem de `src_row` según la coordenada `pos` sin destruir el QListWidgetItem."""
        count = self.count()
        if src_row < 0 or src_row >= count:
            return False

        dst_row = self._compute_drop_row(pos)
        if dst_row == src_row or dst_row == src_row + 1:
            return False

        item = self.takeItem(src_row)
        if item is None:
            return False
        if src_row < dst_row:
            dst_row -= 1
        self.insertItem(dst_row, item)
        self.setCurrentItem(item)
        if self.viewMode() == QListWidget.IconMode:
            self.doItemsLayout()
        self.reordered.emit()
        self.itemClicked.emit(item)
        return True

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.count() > 1:
            pos = event.position().toPoint()
            item = self.itemAt(pos)
            if item is not None:
                self._drag_start_pos = pos
                self._drag_src_row = self.row(item)
                self._is_dragging = False
                self._drop_row = -1
            else:
                self._drag_start_pos = None
                self._drag_src_row = -1
        else:
            self._drag_start_pos = None
            self._drag_src_row = -1
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (event.buttons() & Qt.LeftButton) and self._drag_src_row >= 0 and self._drag_start_pos is not None:
            pos = event.position().toPoint()
            if not self._is_dragging:
                threshold = max(6, QApplication.startDragDistance() // 2)
                if (pos - self._drag_start_pos).manhattanLength() >= threshold:
                    self._is_dragging = True
                    self.viewport().setCursor(Qt.ClosedHandCursor)
            if self._is_dragging:
                self._drop_row = self._compute_drop_row(pos)
                self.viewport().update()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._is_dragging:
            src_row = self._drag_src_row
            pos = event.position().toPoint()
            self._drag_start_pos = None
            self._drag_src_row = -1
            self._is_dragging = False
            self._drop_row = -1
            self.viewport().unsetCursor()
            self.viewport().update()
            self.move_row_to_point(src_row, pos)
            event.accept()
            return
        self._drag_start_pos = None
        self._drag_src_row = -1
        self._is_dragging = False
        self._drop_row = -1
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._is_dragging or self._drop_row < 0:
            return
        count = self.count()
        if count == 0 or self._drop_row in (self._drag_src_row, self._drag_src_row + 1):
            return

        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.Antialiasing)
        accent = QColor(get_theme_tokens(self)["accent"])
        painter.setPen(QPen(accent, 2.0))
        painter.setBrush(accent)

        horizontal = self.flow() == QListWidget.LeftToRight
        if self._drop_row < count:
            rect = self.visualItemRect(self.item(self._drop_row))
            coord = rect.left() if horizontal else rect.top()
        else:
            rect = self.visualItemRect(self.item(count - 1))
            coord = rect.right() if horizontal else rect.bottom()

        vw = self.viewport().width()
        vh = self.viewport().height()
        if horizontal:
            x = max(2, min(vw - 3, coord))
            y1, y2 = max(4, rect.top() + 4), min(vh - 4, rect.bottom() - 4)
            painter.drawLine(x, y1, x, y2)
            painter.drawEllipse(x - 3, y1 - 3, 6, 6)
        else:
            y = max(2, min(vh - 3, coord))
            x1, x2 = 6, max(12, vw - 8)
            painter.drawLine(x1, y, x2, y)
            painter.drawEllipse(x1 - 3, y - 3, 6, 6)
        painter.end()


class Snackbar(QFrame):
    """
    Modern floating snackbar notification displayed centered at the bottom of the window.
    Auto-hides after duration_ms milliseconds.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFrameShape(QFrame.NoFrame)
        self.setObjectName("mauSnackbar")
        self.setStyleSheet("""
            #mauSnackbar {
                background-color: rgba(30, 41, 59, 0.94);
                color: #ffffff;
                border: 1px solid rgba(255, 255, 255, 0.18);
                border-radius: 18px;
            }
            #mauSnackbar QLabel {
                background: transparent;
                color: #ffffff;
                font-size: 13px;
                font-weight: 500;
                padding: 6px 18px;
            }
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(0)
        self.label = QLabel(self)
        self.label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.label)

        self.hide()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

    def paintEvent(self, event):
        """Dibuja la píldora redondeada; evita el fondo rectangular del QFrame."""
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor(30, 41, 59, 240))
        painter.setPen(QPen(QColor(255, 255, 255, 46), 1))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 18, 18)

    def show_message(self, message: str, duration_ms: int = 2500):
        self.label.setText(message)
        self.adjustSize()
        self.reposition()
        self.raise_()
        self.show()
        self.timer.start(duration_ms)

    def reposition(self):
        if self.parent():
            parent_rect = self.parent().rect()
            x = max(10, (parent_rect.width() - self.width()) // 2)
            y = max(10, parent_rect.height() - self.height() - 25)
            self.move(x, y)


class GlobalSearchDialog(QDialog):
    """Command-palette quick search across projects, info keys, TODOs, notes and diagrams (Ctrl+K)."""

    def __init__(self, main_window):
        super().__init__(main_window)
        self.main_window = main_window
        self.setWindowTitle(tr("global_search_title", "Quick Search (Ctrl+K)"))
        self.resize(640, 420)
        self._entries = self._build_index()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            tr("global_search_placeholder", "Search projects, keys, TODOs, notes or diagrams...")
        )
        self.search_input.addAction(
            get_fa_icon("magnifying-glass", color="#9cdcfe", size=14),
            QLineEdit.LeadingPosition,
        )
        self.search_input.textChanged.connect(self._apply_filter)
        self.search_input.returnPressed.connect(self._activate_current)
        self.search_input.installEventFilter(self)
        layout.addWidget(self.search_input)

        self.results_list = QListWidget()
        self.results_list.itemActivated.connect(self._on_item_activated)
        self.results_list.itemDoubleClicked.connect(self._on_item_activated)
        layout.addWidget(self.results_list, stretch=1)

        self._apply_filter("")
        self.search_input.setFocus()

    def _build_index(self) -> list[dict]:
        entries: list[dict] = []
        db = self.main_window.db
        projects = list(db.projects.find())
        projects.sort(key=lambda doc: (doc.get("sort_order") is None, doc.get("sort_order", 0)))
        proj_names = {str(p["_id"]): p.get("name", "") for p in projects}

        for p in projects:
            pid = str(p["_id"])
            pname = p.get("name", "")
            desc = (p.get("description") or "").strip()
            entries.append({
                "kind": "project",
                "badge": tr("global_kind_project", "Project"),
                "icon": "folder",
                "project_id": pid,
                "title": pname,
                "subtitle": desc[:80],
                "search_blob": f"{pname} {desc}".lower(),
            })

            info_dict = p.get("info")
            if isinstance(info_dict, dict):
                for k, v in info_dict.items():
                    if isinstance(v, dict):
                        is_sec = bool(v.get("is_secret", False))
                        val = "" if is_sec else str(v.get("value", ""))
                        cat = str(v.get("category", ""))
                    else:
                        is_sec = False
                        val = str(v)
                        cat = ""
                    sub_parts = [pname]
                    if cat:
                        sub_parts.append(cat)
                    if val:
                        sub_parts.append(val[:60])
                    entries.append({
                        "kind": "info",
                        "badge": tr("global_kind_info", "Info"),
                        "icon": "key" if is_sec else "circle-info",
                        "project_id": pid,
                        "key": k,
                        "title": k,
                        "subtitle": " · ".join(sub_parts),
                        "search_blob": f"{k} {cat} {val} {pname}".lower(),
                    })

        for todo in db.todos.find():
            pid = str(todo.get("project_id", ""))
            if pid not in proj_names:
                continue
            title = (todo.get("title") or "").strip() or tr("default_new_todo_title", "New List")
            content = todo.get("content", "")
            entries.append({
                "kind": "todo",
                "badge": tr("global_kind_todo", "TODO"),
                "icon": "list-check",
                "project_id": pid,
                "item_id": str(todo["_id"]),
                "title": title,
                "subtitle": proj_names[pid],
                "search_blob": f"{title} {content} {proj_names[pid]}".lower(),
            })

        for doc in db.notes.find():
            pid = str(doc.get("project_id", ""))
            if pid not in proj_names:
                continue
            title = (doc.get("title") or "").strip() or tr("note_untitled", "Untitled Note")
            content = doc.get("content", "")
            entries.append({
                "kind": "note",
                "badge": tr("global_kind_note", "Note"),
                "icon": "note-sticky",
                "project_id": pid,
                "note_id": str(doc["_id"]),
                "title": title,
                "subtitle": proj_names[pid],
                "search_blob": f"{title} {content} {proj_names[pid]}".lower(),
            })

        storage_base = get_storage_dir()
        for pid, pname in proj_names.items():
            pdir = os.path.join(storage_base, pid)
            if os.path.isdir(pdir):
                for fname in sorted(os.listdir(pdir)):
                    if fname.lower().endswith(".md"):
                        fpath = os.path.join(pdir, fname)
                        body = read_vault_md_text(fpath)
                        entries.append({
                            "kind": "vault",
                            "badge": tr("global_kind_vault", "Vault"),
                            "icon": "vault",
                            "project_id": pid,
                            "target": fpath,
                            "title": fname,
                            "subtitle": pname,
                            "search_blob": f"{fname} {body} {pname}".lower(),
                        })

                diag_dir = os.path.join(pdir, "diagrams")
                if os.path.isdir(diag_dir):
                    for fname in sorted(os.listdir(diag_dir)):
                        if fname.endswith(".json"):
                            dpath = os.path.join(diag_dir, fname)
                            entries.append({
                                "kind": "diagram",
                                "badge": tr("global_kind_diagram", "Diagram"),
                                "icon": "diagram-project",
                                "project_id": pid,
                                "target": dpath,
                                "title": fname,
                                "subtitle": pname,
                                "search_blob": f"{fname} {pname}".lower(),
                            })

        for rem in db.reminders.find():
            pid = str(rem.get("project_id", ""))
            if pid not in proj_names:
                continue
            title = (rem.get("title") or "").strip()
            notes = (rem.get("notes") or "").strip()
            due_disp = format_due_display(rem.get("due_at", ""))
            status = compute_reminder_status(rem)
            sub_parts = [proj_names[pid]]
            if due_disp:
                sub_parts.append(due_disp)
            sub_parts.append(tr(f"reminder_status_{status}"))
            entries.append({
                "kind": "reminder",
                "badge": tr("global_kind_reminder", "Reminder"),
                "icon": "bell",
                "project_id": pid,
                "reminder_id": str(rem["_id"]),
                "title": title,
                "subtitle": " · ".join(sub_parts),
                "search_blob": f"{title} {notes} {due_disp} {proj_names[pid]}".lower(),
            })

        return entries

    def _apply_filter(self, text: str):
        query = (text or "").strip().lower()
        self.results_list.clear()
        matched = [
            e for e in self._entries if not query or query in e["search_blob"]
        ][:120]

        if not matched:
            empty_item = QListWidgetItem(tr("global_search_empty", "No matching results."))
            empty_item.setFlags(Qt.NoItemFlags)
            self.results_list.addItem(empty_item)
            return

        for entry in matched:
            label = f"[{entry['badge']}] {entry['title']}"
            if entry["subtitle"]:
                label += f" — {entry['subtitle']}"
            item = QListWidgetItem(get_fa_icon(entry["icon"], color="#9cdcfe", size=14), label)
            item.setData(Qt.UserRole, entry)
            self.results_list.addItem(item)

        if self.results_list.count() > 0:
            self.results_list.setCurrentRow(0)

    def eventFilter(self, source, event):
        if source is self.search_input and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Down and self.results_list.count() > 0:
                nxt = min(self.results_list.count() - 1, self.results_list.currentRow() + 1)
                self.results_list.setCurrentRow(nxt)
                return True
            if event.key() == Qt.Key_Up and self.results_list.count() > 0:
                prv = max(0, self.results_list.currentRow() - 1)
                self.results_list.setCurrentRow(prv)
                return True
        return super().eventFilter(source, event)

    def _activate_current(self):
        item = self.results_list.currentItem()
        if item is not None:
            self._on_item_activated(item)

    def _on_item_activated(self, item):
        entry = item.data(Qt.UserRole)
        if isinstance(entry, dict):
            self.accept()
            self.main_window._navigate_to_search_result(entry)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GNU Mau")
        self.setGeometry(300, 300, 800, 600)

        self.storage_dir = get_storage_dir()
        print(f"Directorio principal 'storage' usando: {self.storage_dir}")

        self.config_path = get_config_path()
        self.config = load_config()
        set_language(self.config.get("language", "en"))

        self.setWindowTitle(self.config.get("window_title") or "GNU Mau")
        geometry = self.config.get("window_geometry")
        if isinstance(geometry, (list, tuple)) and len(geometry) == 4:
            try:
                self.setGeometry(*(int(value) for value in geometry))
            except (TypeError, ValueError):
                print(f"window_geometry inválida en la configuración: {geometry}")

        self.apply_theme(self.config.get("theme", "Light Theme"))

        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.setApplicationName("GNU Mau")
            app_inst.setApplicationDisplayName("GNU Mau")
            if hasattr(app_inst, "setDesktopFileName"):
                app_inst.setDesktopFileName("gnu-mau")

        qp = QPixmap()
        qp.loadFromData(icon)
        appIcon = QIcon(qp)
        self.setWindowIcon(appIcon)

        # System tray support depends on the desktop environment. In headless
        # containers or sessions without a StatusNotifier host it is not
        # available: in that case closing the window must quit the app.
        self.tray_available = QSystemTrayIcon.isSystemTrayAvailable()
        self.tray_icon = None
        if self.tray_available:
            self.tray_icon = QSystemTrayIcon(appIcon, parent=self)
            self.tray_icon.setToolTip("GNU Mau")
            tray_menu = QMenu()
            show_action = QAction("Show", self)
            quit_action = QAction("Quit", self)
            tray_menu.addAction(show_action)
            tray_menu.addAction(quit_action)
            self.tray_icon.setContextMenu(tray_menu)

            show_action.triggered.connect(self.show)
            quit_action.triggered.connect(QApplication.quit)
            self.tray_icon.messageClicked.connect(self._on_tray_message_clicked)

            self.tray_icon.show()
        else:
            print("System tray not available: the app will close instead of minimizing.")

        self.current_project_name = ""
        self.current_project_description = ""
        self.current_project_item = None
        self.current_project_info = {}
        self.current_project_id = "default_project_id" 
        self.db_name = self.config.get("db_name", "projects_db")

        print("Connecting to Mongita...")
        mongita_db_dir = get_mongita_dir()
        print(f"Mongita data dir: {mongita_db_dir}")
        os.environ["MONGITA_DIR"] = mongita_db_dir
        self.client = MongitaClientDisk(mongita_db_dir)
        self.db = self.client[self.db_name]
        self.create_collections()

        if self.db.projects.count_documents({}) == 0:
            print("Inserting a test project into Mongita...")
            self.db.projects.insert_one({
                "name": "Demo project",
                "description": "This is a test project.",
                "icon_path": "assets/project_images/default_icon.png"
            })

        self.tabs = QTabWidget()

        # Stacked Widget for clean switching
        self.stacked_widget = QStackedWidget()
        self.stacked_widget.addWidget(self.tabs)
        
        self.tools_tab = CurlWrapperTab(self)
        self.stacked_widget.addWidget(self.tools_tab)
        
        self.setCentralWidget(self.stacked_widget)
        
        self.project_tab = ProjectTab(self)
        self.project_info_tab = ProjectInfoTab(self)
        self.project_todo_tab = ProjectTodoTab(self, project_id=self.current_project_id)
        self.project_note_tab = ProjectNoteTab(self)
        self.project_vault_tab = ProjectVaultTab(self)
        self.project_diagram_tab = ProjectDiagramTab(self)
        self.project_reminder_tab = ProjectReminderTab(self)
        self.setting_tab = SettingTab(self)
        self.about_tab = AboutTab(self)
        
        self.stacked_widget.addWidget(self.setting_tab)
        self.stacked_widget.addWidget(self.about_tab)

        self._tab_registry = [
            ("project", self.project_tab, "tab_project"),
            ("information", self.project_info_tab, "tab_information"),
            ("todo", self.project_todo_tab, "tab_todo"),
            ("note", self.project_note_tab, "tab_note"),
            ("vault", self.project_vault_tab, "tab_vault"),
            ("diagram", self.project_diagram_tab, "tab_diagram"),
            ("reminders", self.project_reminder_tab, "tab_reminders"),
        ]
        self._tab_key_map = {
            key: (idx, widget, i18n_key)
            for idx, (key, widget, i18n_key) in enumerate(self._tab_registry)
        }
        for _key, widget, i18n_key in self._tab_registry:
            self.tabs.addTab(widget, tr(i18n_key))
        self.tabs.currentChanged.connect(self.on_tab_changed)
        self.apply_visible_tabs()

        self._setup_shortcuts()

        self.project_list_widget = ProjectSidebarListWidget()
        self.project_list_widget.setIconSize(QSize(28, 28))
        self.project_list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.project_list_widget.setFrameShape(QFrame.NoFrame)
        self.project_list_widget.reordered.connect(self._on_projects_reordered)
        self.project_list_widget.setContextMenuPolicy(Qt.CustomContextMenu)
        self.project_list_widget.customContextMenuRequested.connect(self._show_project_list_context_menu)
        self.project_list_widget.itemClicked.connect(self.display_project_info)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setWidget(self.project_list_widget)

        self.sidebar_layout = QVBoxLayout()
        self.sidebar_layout.setContentsMargins(6, 6, 6, 6)
        self.sidebar_layout.setSpacing(6)
        
        # Header con título del sidebar y botón de colapso
        self.sidebar_header_widget = QWidget()
        self.sidebar_header_layout = QHBoxLayout()
        self.sidebar_header_layout.setContentsMargins(4, 2, 4, 2)
        self.sidebar_header_layout.setSpacing(4)

        self.sidebar_title_label = QLabel(tr("projects_dock"))
        self.sidebar_title_label.setStyleSheet("font-weight: bold; font-size: 13px; color: #888888;")

        self.sidebar_toggle_button = QPushButton()
        self.sidebar_toggle_button.setFixedSize(32, 32)
        self.sidebar_toggle_button.setIconSize(QSize(16, 16))
        self.sidebar_toggle_button.setCursor(Qt.PointingHandCursor)
        self.sidebar_toggle_button.setToolTip(tr("collapse_sidebar"))
        self.sidebar_toggle_button.setStyleSheet(self._circle_utility_btn_qss(32, subtle_bg=False))
        self.sidebar_toggle_button.setIcon(get_fa_icon("chevron-left", color=self._sidebar_muted_fg(), size=16))
        self.sidebar_toggle_button.clicked.connect(self.toggle_sidebar_collapsed)

        self._layout_sidebar_header(collapsed=False)
        self.sidebar_header_widget.setLayout(self.sidebar_header_layout)
        self.sidebar_layout.addWidget(self.sidebar_header_widget)

        # Tools Button
        self.tools_button = QPushButton(tr("tools_btn"))
        self.tools_button.setIcon(get_fa_icon("rocket", color="#ffffff", size=16))
        self.tools_button.setIconSize(QSize(16, 16))
        self.tools_button.setFixedHeight(35)
        self.tools_button.setCursor(Qt.PointingHandCursor)
        self.tools_button.setStyleSheet(get_back_button_stylesheet(self, margin_bottom=10))
        self.tools_button.clicked.connect(self.toggle_tools_view)
        self.tools_button.hide()
        
        self.create_project_button = QPushButton(tr("create_project"))
        self.create_project_button.setIcon(get_fa_icon("plus", color=self._icon_fg(), size=16))
        self.create_project_button.setIconSize(QSize(16, 16))
        self.create_project_button.setFixedHeight(35)
        self.create_project_button.setCursor(Qt.PointingHandCursor)
        self.create_project_button.setToolTip(tr("create_project"))
        self.create_project_button.setStyleSheet(self._create_btn_text_qss())
        self.create_project_button.clicked.connect(self.show_create_project_form)
        self.sidebar_layout.addWidget(self.create_project_button)

        self.sidebar_layout.addWidget(self.scroll_area, 1)

        self.sidebar_divider = QFrame()
        self.sidebar_divider.setFrameShape(QFrame.HLine)
        self.sidebar_divider.setFrameShadow(QFrame.Plain)
        self.sidebar_divider.setFixedHeight(1)
        self.sidebar_divider.setStyleSheet("background-color: rgba(128, 128, 128, 0.22); border: none;")
        self.sidebar_layout.addWidget(self.sidebar_divider)

        # Footer con botones globales de Settings y About
        self.footer_widget = QWidget()
        self.footer_layout = QHBoxLayout()
        self.footer_layout.setContentsMargins(0, 2, 0, 2)
        self.footer_layout.setSpacing(8)
        
        self.settings_btn = QPushButton()
        self.settings_btn.setFixedSize(32, 32)
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.setToolTip(tr("settings_tooltip"))
        self.settings_btn.setIcon(get_fa_icon("gear", color=self._sidebar_muted_fg(), size=16))
        self.settings_btn.setIconSize(QSize(16, 16))
        self.settings_btn.setStyleSheet(self._circle_utility_btn_qss(32, subtle_bg=False))
        self.settings_btn.clicked.connect(self.show_settings_view)

        self.about_btn = QPushButton()
        self.about_btn.setFixedSize(32, 32)
        self.about_btn.setCursor(Qt.PointingHandCursor)
        self.about_btn.setToolTip(tr("about_tooltip"))
        self.about_btn.setIcon(get_fa_icon("circle-info", color=self._sidebar_muted_fg(), size=16))
        self.about_btn.setIconSize(QSize(16, 16))
        self.about_btn.setStyleSheet(self._circle_utility_btn_qss(32, subtle_bg=False))
        self.about_btn.clicked.connect(self.show_about_view)

        self.footer_layout.addStretch()
        self.footer_layout.addWidget(self.settings_btn)
        self.footer_layout.addWidget(self.about_btn)
        self.footer_layout.addStretch()
        self.footer_widget.setLayout(self.footer_layout)
        self.sidebar_layout.addWidget(self.footer_widget)

        self.sidebar_widget = QWidget()
        self.sidebar_widget.setLayout(self.sidebar_layout)

        self.dock_widget = ProjectDockWidget(tr("projects_dock"), self)
        self.dock_empty_title_bar = QWidget()
        self.dock_widget.setTitleBarWidget(self.dock_empty_title_bar)
        self.dock_widget.setWidget(self.sidebar_widget)
        self.dock_widget.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.dock_widget)

        # Estado del colapso del sidebar
        self.is_sidebar_collapsed = self.config.get("sidebar_collapsed", False)
        self.saved_expanded_width = 250

        self.load_projects()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_gif_icons)
        self.timer.start(100)

        dock_position_int = self.config.get("sidebar_position", Qt.LeftDockWidgetArea.value)
        dock_position = Qt.DockWidgetArea(dock_position_int)
        self.addDockWidget(dock_position, self.dock_widget)

        self.dock_widget.dockLocationChanged.connect(self.on_dock_location_changed)

        # Aplicar estado inicial de colapso si estaba guardado
        if self.is_sidebar_collapsed:
            self._apply_collapsed_ui(True)
        # Adaptar el sidebar según el área del dock guardada (Left/Right/Top/Bottom)
        self._apply_sidebar_orientation()

        # Snackbar flotante centralizado para mensajes de acción
        self.snackbar = Snackbar(self)
        if hasattr(self, "statusBar") and self.statusBar():
            self.statusBar().messageChanged.connect(self._on_status_bar_message)
            self.statusBar().hide()

        # Monitor en segundo plano para recordatorios vencidos
        self.reminder_monitor = ReminderMonitor(self)
        self.reminder_monitor.start()

    def _on_status_bar_message(self, message):
        if message:
            self.show_snackbar(message)

    def show_snackbar(self, message: str, duration_ms: int = 2500):
        if hasattr(self, "snackbar"):
            self.snackbar.show_message(message, duration_ms)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "snackbar") and self.snackbar.isVisible():
            self.snackbar.reposition()

    def toggle_sidebar_collapsed(self):
        """Alternar entre sidebar expandido y colapsado (compact rail)."""
        self.is_sidebar_collapsed = not self.is_sidebar_collapsed
        self.config = save_config({"sidebar_collapsed": self.is_sidebar_collapsed})
        self._apply_collapsed_ui(self.is_sidebar_collapsed)
        self._apply_sidebar_orientation()

    def _apply_collapsed_ui(self, collapsed):
        """Actualiza la apariencia y el ancho del sidebar según el estado."""
        # Disposición vertical (Left/Right) antes de aplicar el modo compacto.
        self.sidebar_layout.setDirection(QBoxLayout.TopToBottom)
        self.sidebar_layout.setSpacing(6)
        self.project_list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.project_list_widget.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.dock_widget.setMinimumHeight(0)
        self.dock_widget.setMaximumHeight(524287)

        if collapsed:
            current_w = self.dock_widget.width()
            if current_w > 70:
                self.saved_expanded_width = current_w

            self.sidebar_title_label.hide()
            self._apply_utility_buttons_style(collapsed=True, horizontal=False)

            # Footer vertical compacto con los iconos centrados
            self._clear_layout_items(self.footer_layout)
            self.footer_layout.setContentsMargins(0, 2, 0, 2)
            self.footer_layout.setSpacing(6)
            self.footer_layout.setDirection(QBoxLayout.TopToBottom)
            self.footer_layout.setAlignment(Qt.AlignHCenter)
            self.footer_layout.addWidget(self.settings_btn, 0, Qt.AlignHCenter)
            self.footer_layout.addWidget(self.about_btn, 0, Qt.AlignHCenter)

            # Ocultar texto en items de lista
            for i in range(self.project_list_widget.count()):
                item = self.project_list_widget.item(i)
                full_text = item.data(Qt.UserRole + 2)
                if not full_text:
                    full_text = item.text()
                    item.setData(Qt.UserRole + 2, full_text)
                item.setText("")
                item.setToolTip(full_text)

            # Modo icono en una sola columna para centrar los iconos del rail
            self.project_list_widget.setViewMode(QListWidget.IconMode)
            self.project_list_widget.setFlow(QListWidget.TopToBottom)
            self.project_list_widget.setWrapping(False)
            self.project_list_widget.setMovement(QListWidget.Static)
            self.project_list_widget._ensure_drag_drop_config()
            self.project_list_widget.setResizeMode(QListWidget.Adjust)
            self.project_list_widget.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
            self.project_list_widget.setGridSize(QSize(SQUARE_SIZE, SQUARE_SIZE))
            self.project_list_widget.setStyleSheet("""
                QListWidget {
                    background: transparent;
                    border: none;
                }
                QListWidget::item {
                    width: 48px;
                    height: 48px;
                    margin: 2px 0px;
                    padding: 0px;
                    border: none;
                    border-bottom: none;
                    border-radius: 6px;
                    color: transparent;
                }
                QListWidget::item:selected {
                    background: rgba(128, 128, 128, 0.35);
                    border-radius: 6px;
                    border: none;
                    border-bottom: none;
                    color: transparent;
                }
                QListWidget::item:hover {
                    background: rgba(128, 128, 128, 0.2);
                    border-radius: 6px;
                    border: none;
                    border-bottom: none;
                    color: transparent;
                }
                QListWidget QScrollBar:vertical {
                    width: 4px;
                    background: transparent;
                }
                QListWidget QScrollBar::handle:vertical {
                    background: rgba(128, 128, 128, 0.5);
                    border-radius: 2px;
                    min-height: 20px;
                }
                QListWidget QScrollBar::add-line:vertical,
                QListWidget QScrollBar::sub-line:vertical {
                    height: 0px;
                }
            """)

            # Ancho simétrico y sin scroll horizontal
            self.project_list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.sidebar_layout.setContentsMargins(2, 4, 2, 4)
            self.sidebar_layout.setSpacing(6)
            self.dock_widget.setMinimumWidth(52)
            self.dock_widget.setMaximumWidth(52)
            self.resizeDocks([self.dock_widget], [52], Qt.Horizontal)
        else:
            self.sidebar_title_label.show()
            self._apply_utility_buttons_style(collapsed=False, horizontal=False)

            self._clear_layout_items(self.footer_layout)
            self.footer_layout.setContentsMargins(0, 2, 0, 2)
            self.footer_layout.setSpacing(8)
            self.footer_layout.setDirection(QBoxLayout.LeftToRight)
            self.footer_layout.setAlignment(Qt.AlignCenter)
            self.footer_layout.addStretch()
            self.footer_layout.addWidget(self.settings_btn)
            self.footer_layout.addWidget(self.about_btn)
            self.footer_layout.addStretch()

            # Restaurar texto de items
            for i in range(self.project_list_widget.count()):
                item = self.project_list_widget.item(i)
                full_text = item.data(Qt.UserRole + 2)
                if full_text:
                    item.setText(full_text)

            # Volver a la lista normal
            self.project_list_widget.setViewMode(QListWidget.ListMode)
            self.project_list_widget.setFlow(QListWidget.TopToBottom)
            self.project_list_widget.setWrapping(False)
            self.project_list_widget.setMovement(QListWidget.Static)
            self.project_list_widget._ensure_drag_drop_config()
            self.project_list_widget.setResizeMode(QListWidget.Fixed)
            self.project_list_widget.setGridSize(QSize())
            self.project_list_widget.setIconSize(QSize(28, 28))
            self.project_list_widget.setStyleSheet("")

            self.sidebar_layout.setContentsMargins(6, 6, 6, 6)
            self.sidebar_layout.setSpacing(6)
            self.dock_widget.setMinimumWidth(160)
            self.dock_widget.setMaximumWidth(524287)
            expanded_w = max(self.saved_expanded_width, 220)
            self.resizeDocks([self.dock_widget], [expanded_w], Qt.Horizontal)

    def save_sidebar_position(self):
        position = self.dockWidgetArea(self.dock_widget)
        self.config = save_config({"sidebar_position": position.value})

    def move_sidebar(self, area):
        """
        Move the dock widget to the specified position.
        area: A Qt.DockWidgetArea value (Left, Right, Top, Bottom)
        """
        self.addDockWidget(area, self.dock_widget)
        self._apply_sidebar_orientation(area)

    def on_dock_location_changed(self, area):
        """Persiste la posición y reconfigura el sidebar (vertical u horizontal)."""
        self.save_sidebar_position()
        self._apply_sidebar_orientation(area)

    def _is_horizontal_dock(self, area=None):
        area = self.dockWidgetArea(self.dock_widget) if area is None else area
        return area in (Qt.TopDockWidgetArea, Qt.BottomDockWidgetArea)

    def _apply_sidebar_orientation(self, area=None):
        """
        Adapta el sidebar al área del dock:
        - Left/Right: disposición vertical existente (rail o expandido).
        - Top/Bottom: flujo horizontal compacto para no dejar una columna de 52px.
        """
        horizontal = self._is_horizontal_dock(area)
        self.sidebar_is_horizontal = horizontal

        if not horizontal:
            # Restaura el layout vertical normal (colapsado o expandido)
            self._apply_collapsed_ui(self.is_sidebar_collapsed)
            return

        collapsed = self.is_sidebar_collapsed

        # Flujo horizontal del sidebar
        self.sidebar_layout.setDirection(QBoxLayout.LeftToRight)
        self.sidebar_layout.setContentsMargins(6, 4, 6, 4)
        self.sidebar_layout.setSpacing(8)
        self.sidebar_title_label.setVisible(not collapsed)
        self.sidebar_layout.setAlignment(self.sidebar_header_widget, Qt.AlignVCenter)
        self._apply_utility_buttons_style(collapsed=collapsed, horizontal=True)

        # Footer horizontal
        self._clear_layout_items(self.footer_layout)
        self.footer_layout.setDirection(QBoxLayout.LeftToRight)
        self.footer_layout.setContentsMargins(0, 0, 0, 0)
        self.footer_layout.setSpacing(6)
        self.footer_layout.setAlignment(Qt.AlignVCenter)
        self.footer_layout.addWidget(self.settings_btn)
        self.footer_layout.addWidget(self.about_btn)

        # Lista de proyectos en flujo horizontal
        self._configure_horizontal_project_list()

        # Altura compacta y ancho libre (sin el límite de 52px del rail)
        self.dock_widget.setMinimumWidth(0)
        self.dock_widget.setMaximumWidth(524287)
        self.dock_widget.setMinimumHeight(64)
        self.dock_widget.setMaximumHeight(88)
        self.resizeDocks([self.dock_widget], [72], Qt.Vertical)

    def _configure_horizontal_project_list(self):
        """Configura la lista de proyectos en una fila horizontal compacta."""
        list_widget = self.project_list_widget

        for i in range(list_widget.count()):
            item = list_widget.item(i)
            full_text = item.data(Qt.UserRole + 2)
            if not full_text:
                full_text = item.text()
                item.setData(Qt.UserRole + 2, full_text)
            item.setText("")
            item.setToolTip(full_text)

        list_widget.setViewMode(QListWidget.IconMode)
        list_widget.setFlow(QListWidget.LeftToRight)
        list_widget.setWrapping(False)
        list_widget.setMovement(QListWidget.Static)
        list_widget._ensure_drag_drop_config()
        list_widget.setResizeMode(QListWidget.Adjust)
        list_widget.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        list_widget.setGridSize(QSize(SQUARE_SIZE, SQUARE_SIZE))
        list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        list_widget.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        list_widget.setStyleSheet("""
            QListWidget {
                background: transparent;
                border: none;
            }
            QListWidget::item {
                width: 48px;
                height: 48px;
                margin: 0px 2px;
                padding: 0px;
                border: none;
                border-bottom: none;
                border-radius: 6px;
                color: transparent;
            }
            QListWidget::item:selected {
                background: rgba(128, 128, 128, 0.35);
                border-radius: 6px;
                border: none;
                border-bottom: none;
                color: transparent;
            }
            QListWidget::item:hover {
                background: rgba(128, 128, 128, 0.2);
                border-radius: 6px;
                border: none;
                border-bottom: none;
                color: transparent;
            }
            QListWidget QScrollBar:horizontal {
                height: 4px;
                background: transparent;
            }
            QListWidget QScrollBar::handle:horizontal {
                background: rgba(128, 128, 128, 0.5);
                border-radius: 2px;
                min-width: 20px;
            }
            QListWidget QScrollBar::add-line:horizontal,
            QListWidget QScrollBar::sub-line:horizontal {
                width: 0px;
            }
        """)

    def _refresh_tools_button_style(self):
        if not hasattr(self, "tools_button") or not hasattr(self, "stacked_widget"):
            return
        if self.stacked_widget.currentIndex() == 1:
            tokens = get_theme_tokens(self)
            self.tools_button.setStyleSheet(f"""
                QPushButton {{
                    background-color: {tokens['accent']};
                    color: {tokens['accent_fg']};
                    border-radius: 5px;
                    font-weight: bold;
                    font-size: 14px;
                    margin-bottom: 10px;
                }}
                QPushButton:hover {{
                    background-color: {tokens['accent_hover']};
                }}
            """)
        else:
            self.tools_button.setStyleSheet(get_back_button_stylesheet(self, margin_bottom=10))

    def apply_theme(self, theme_name):
        """
        Apply a theme to the whole application.
        Returns False when the QSS file for the theme is missing.
        """
        stylesheet = get_theme_stylesheet(theme_name)
        if stylesheet is None:
            return False
        self._theme_name = normalize_theme(theme_name)
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.setProperty("mau_theme", self._theme_name)
        self._dark_theme = is_dark_theme(theme_name)
        self.setStyleSheet(stylesheet)
        # Re-pintar iconos/colores del sidebar según el tema (blanco en oscuro, gris en claro)
        if hasattr(self, "settings_btn") and hasattr(self, "dock_widget"):
            self._apply_sidebar_orientation()
        self._refresh_tools_button_style()
        if hasattr(self, "setting_tab") and hasattr(self.setting_tab, "_apply_theme_styles"):
            self.setting_tab._apply_theme_styles()
        if hasattr(self, "about_tab") and hasattr(self.about_tab, "_apply_theme_styles"):
            self.about_tab._apply_theme_styles()
        pname = getattr(self, "current_project_name", "")
        for attr in (
            "project_info_tab",
            "project_todo_tab",
            "project_note_tab",
            "project_vault_tab",
            "project_diagram_tab",
            "project_reminder_tab",
        ):
            tab = getattr(self, attr, None)
            if tab is not None and hasattr(tab, "update_project_name"):
                tab.update_project_name(pname)
        if hasattr(self, "project_diagram_tab") and hasattr(self.project_diagram_tab, "scene"):
            self.project_diagram_tab.scene.update()
            self.project_diagram_tab.view.viewport().update()
        return True

    def _icon_fg(self):
        """Color de los iconos primarios del sidebar: blanco en temas oscuros, gris oscuro en claros."""
        return "#ffffff" if getattr(self, "_dark_theme", True) else "#2c3e50"

    def _sidebar_muted_fg(self):
        """Color gris sutil adaptativo para utilidades del sidebar (>, Configuración, About)."""
        if is_monochrome_dark_theme(self):
            return "#9a9a9a"
        return "#94a3b8" if getattr(self, "_dark_theme", True) else "#64748b"

    def _circle_utility_btn_qss(self, size: int = 32, *, subtle_bg: bool = False) -> str:
        """Estilo circular compacto sin bordes para botones de utilidad del sidebar."""
        radius = size // 2
        rest_bg = "rgba(128, 128, 128, 0.14)" if subtle_bg else "transparent"
        return (
            f"QPushButton {{"
            f" background-color: {rest_bg};"
            f" border: none;"
            f" border-radius: {radius}px;"
            f" padding: 0px;"
            f" margin: 0px;"
            f" min-width: {size}px; max-width: {size}px;"
            f" min-height: {size}px; max-height: {size}px;"
            f"}}"
            f" QPushButton:hover {{ background-color: rgba(128, 128, 128, 0.24); }}"
            f" QPushButton:pressed {{ padding: 0px; background-color: rgba(128, 128, 128, 0.34); }}"
        )

    @staticmethod
    def _clear_layout_items(layout):
        while layout.count():
            layout.takeAt(0)

    def _layout_sidebar_header(self, collapsed: bool, horizontal: bool = False):
        self._clear_layout_items(self.sidebar_header_layout)
        if horizontal:
            self.sidebar_header_layout.setContentsMargins(0, 0, 0, 0)
            self.sidebar_header_layout.setSpacing(4)
            if not collapsed:
                self.sidebar_header_layout.addWidget(self.sidebar_title_label, 0, Qt.AlignVCenter)
            self.sidebar_header_layout.addWidget(self.sidebar_toggle_button, 0, Qt.AlignVCenter)
        elif collapsed:
            self.sidebar_header_layout.setContentsMargins(0, 2, 0, 2)
            self.sidebar_header_layout.setSpacing(0)
            self.sidebar_header_layout.addStretch(1)
            self.sidebar_header_layout.addWidget(self.sidebar_toggle_button, 0, Qt.AlignCenter)
            self.sidebar_header_layout.addStretch(1)
        else:
            self.sidebar_header_layout.setContentsMargins(4, 2, 4, 2)
            self.sidebar_header_layout.setSpacing(4)
            self.sidebar_header_layout.addWidget(self.sidebar_title_label, 0, Qt.AlignVCenter)
            self.sidebar_header_layout.addStretch(1)
            self.sidebar_header_layout.addWidget(self.sidebar_toggle_button, 0, Qt.AlignVCenter)

    def _apply_utility_buttons_style(self, collapsed: bool, horizontal: bool = False):
        """Aplica jerarquía circular uniforme (32px utilidades, 36px crear) y divisor sutil."""
        muted_fg = self._sidebar_muted_fg()
        util_qss = self._circle_utility_btn_qss(32, subtle_bg=False)

        toggle_icon = "chevron-right" if collapsed else "chevron-left"
        self.sidebar_toggle_button.setIcon(get_fa_icon(toggle_icon, color=muted_fg, size=16))
        self.sidebar_toggle_button.setIconSize(QSize(16, 16))
        self.sidebar_toggle_button.setFixedSize(32, 32)
        self.sidebar_toggle_button.setStyleSheet(util_qss)
        self.sidebar_toggle_button.setToolTip(tr("expand_sidebar") if collapsed else tr("collapse_sidebar"))
        self._layout_sidebar_header(collapsed=collapsed, horizontal=horizontal)

        for btn, icon_name in ((self.settings_btn, "gear"), (self.about_btn, "circle-info")):
            btn.setText("")
            btn.setIcon(get_fa_icon(icon_name, color=muted_fg, size=16))
            btn.setIconSize(QSize(16, 16))
            btn.setFixedSize(32, 32)
            btn.setStyleSheet(util_qss)

        if hasattr(self, "sidebar_divider"):
            if horizontal:
                self.sidebar_divider.setFrameShape(QFrame.VLine)
                self.sidebar_divider.setFixedSize(1, 24)
                self.sidebar_layout.setAlignment(self.sidebar_divider, Qt.AlignVCenter)
            elif collapsed:
                self.sidebar_divider.setFrameShape(QFrame.HLine)
                self.sidebar_divider.setFixedSize(28, 1)
                self.sidebar_layout.setAlignment(self.sidebar_divider, Qt.AlignHCenter)
            else:
                self.sidebar_divider.setFrameShape(QFrame.HLine)
                self.sidebar_divider.setMinimumSize(0, 1)
                self.sidebar_divider.setMaximumSize(16777215, 1)
                self.sidebar_layout.setAlignment(self.sidebar_divider, Qt.Alignment())

        if collapsed or horizontal:
            self.create_project_button.setText("")
            self.create_project_button.setIcon(get_fa_icon("plus", color=self._icon_fg(), size=16))
            self.create_project_button.setIconSize(QSize(16, 16))
            self.create_project_button.setFixedSize(36, 36)
            self.create_project_button.setStyleSheet(self._circle_utility_btn_qss(36, subtle_bg=True))
            self.sidebar_layout.setAlignment(
                self.create_project_button,
                Qt.AlignVCenter if horizontal else Qt.AlignHCenter,
            )
        else:
            self.create_project_button.setIcon(get_fa_icon("plus", color=self._icon_fg(), size=16))
            self.create_project_button.setIconSize(QSize(16, 16))
            self.create_project_button.setText(tr("create_project"))
            self.create_project_button.setMinimumWidth(0)
            self.create_project_button.setMaximumWidth(16777215)
            self.create_project_button.setFixedHeight(35)
            self.sidebar_layout.setAlignment(self.create_project_button, Qt.Alignment())
            self.create_project_button.setStyleSheet(self._create_btn_text_qss())

    def _create_btn_text_qss(self):
        """Estilo del botón 'Crear proyecto' expandido con color de texto según el tema."""
        return (
            "QPushButton {"
            f" color: {self._icon_fg()};"
            " border-radius: 5px; font-weight: bold; font-size: 14px; margin-bottom: 4px; }"
        )

    def create_collections(self):
        if 'projects' not in self.db.list_collection_names():
            print("Mongita: Colección 'projects' creada automáticamente al primer insert.")
        if 'todos' not in self.db.list_collection_names():
            print("Mongita: Colección 'todos' creada automáticamente al primer insert.")
        if 'categories' not in self.db.list_collection_names():
            print("Mongita: Colección 'categories' creada automáticamente al primer insert.")
        if 'notes' not in self.db.list_collection_names():
            print("Mongita: Colección 'notes' creada automáticamente al primer insert.")
        if 'reminders' not in self.db.list_collection_names():
            print("Mongita: Colección 'reminders' creada automáticamente al primer insert.")

    def is_tab_visible(self, tab_key: str) -> bool:
        if tab_key == "project":
            return True
        visible_tabs = normalize_visible_tabs(self.config.get("visible_tabs"))
        return bool(visible_tabs.get(tab_key, True))

    def apply_visible_tabs(self):
        visible_tabs = normalize_visible_tabs(self.config.get("visible_tabs"))
        current_widget = self.tabs.currentWidget()
        for idx, (tab_key, widget, _i18n_key) in enumerate(self._tab_registry):
            is_visible = True if tab_key == "project" else bool(visible_tabs.get(tab_key, True))
            if not is_visible and current_widget is widget:
                self.tabs.setCurrentWidget(self.project_tab)
                current_widget = self.project_tab
            self.tabs.setTabVisible(idx, is_visible)

    def ensure_tab_visible(self, tab_key: str, *, show_notice: bool = False) -> bool:
        if tab_key == "project" or self.is_tab_visible(tab_key):
            return False
        if tab_key not in self._tab_key_map:
            return False
        visible_tabs = normalize_visible_tabs(self.config.get("visible_tabs"))
        visible_tabs[tab_key] = True
        self.config = save_config({"visible_tabs": visible_tabs})
        self.apply_visible_tabs()
        if hasattr(self, "setting_tab") and hasattr(self.setting_tab, "sync_visible_tabs_ui"):
            self.setting_tab.sync_visible_tabs_ui()
        if show_notice:
            _idx, _widget, i18n_key = self._tab_key_map[tab_key]
            self.show_snackbar(
                tr("tab_shown_from_search").format(tab=tr(i18n_key)), 3000
            )
        return True

    def delete_project_data(self, project_id):
        pid_str = str(project_id)
        try:
            p_id = ObjectId(pid_str) if ObjectId.is_valid(pid_str) else pid_str
            res = self.db.projects.delete_one({"_id": p_id})
            if getattr(res, "deleted_count", 0) == 0:
                self.db.projects.delete_one({"_id": pid_str})
        except Exception as e:
            print(f"Error deleting project: {e}")

        for coll_name in ("todos", "notes", "reminders"):
            try:
                self.db[coll_name].delete_many({"project_id": pid_str})
            except Exception as e:
                print(f"Error deleting {coll_name} for project {pid_str}: {e}")

        project_folder = os.path.join(self.storage_dir, pid_str)
        if os.path.isdir(project_folder):
            shutil.rmtree(project_folder, ignore_errors=True)

        if str(self.current_project_id) == pid_str:
            self.current_project_item = None
            self.current_project_id = None
            self.current_project_name = ""
            self.current_project_description = ""
            self.current_project_info = {}

    def _show_project_list_context_menu(self, pos):
        item = self.project_list_widget.itemAt(pos)
        if item is None:
            return
        pid = item.data(Qt.UserRole)
        if not pid:
            return

        menu = QMenu(self)
        delete_act = menu.addAction(get_fa_icon("trash", color="#e74c3c", size=14), tr("delete_project"))
        chosen = menu.exec(self.project_list_widget.viewport().mapToGlobal(pos))
        if chosen == delete_act:
            self.project_list_widget.setCurrentItem(item)
            self.display_project_info(item)
            self.stacked_widget.setCurrentWidget(self.tabs)
            self.tabs.setCurrentWidget(self.project_tab)
            self.project_tab.prompt_delete_project()

    def delete_project_and_refresh(self, project_id, project_name: str = ""):
        if not project_id:
            return
        self.delete_project_data(project_id)
        self.load_projects()
        if self.project_list_widget.count() == 0:
            self.show_create_project_form()
        self.show_snackbar(tr("project_deleted_status").format(name=project_name), 3000)

    def focus_reminder_from_notification(self, project_id: str | None = None, reminder_id: str | None = None):
        """Restaura la ventana desde la bandeja si está oculta y enfoca el recordatorio notificado."""
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

        if project_id:
            for i in range(self.project_list_widget.count()):
                item = self.project_list_widget.item(i)
                if item.data(Qt.UserRole) == project_id:
                    self.project_list_widget.setCurrentItem(item)
                    self.display_project_info(item)
                    break

        if reminder_id:
            self.stacked_widget.setCurrentWidget(self.tabs)
            self.ensure_tab_visible("reminders", show_notice=False)
            self.tabs.setCurrentWidget(self.project_reminder_tab)
            self.project_reminder_tab.focus_reminder_by_id(reminder_id)

    @Slot()
    def _on_tray_message_clicked(self):
        monitor = getattr(self, "reminder_monitor", None)
        target = getattr(monitor, "last_notified_target", None) if monitor else None
        if not isinstance(target, dict):
            self.focus_reminder_from_notification()
            return
        self.focus_reminder_from_notification(target.get("project_id"), target.get("reminder_id"))
        self.show()
        self.raise_()
        self.activateWindow()

    def show_create_project_form(self):
        self.current_project_item = None
        self.current_project_name = ""
        self.current_project_description = ""
        self.current_project_info = {}
        self.current_project_id = None 
        self.project_tab.name_input.clear()
        self.project_tab.description_input.clear()
        self.project_tab.clear_table() 
        self.project_tab.change_icon_button.setEnabled(False) 
        self.project_tab.set_delete_visible(False)
        self.project_tab.cancel_delete_project()
        self.project_tab.reset_icon_preview()
        self.project_info_tab.update_project_info("", "", {})
        self.project_info_tab.update_project_name("")
        self.project_todo_tab.update_project_id(None)
        self.project_todo_tab.update_project_name("")
        self.project_note_tab.set_project_id(None)
        self.project_note_tab.update_project_name("")
        self.project_vault_tab.set_project_id(None)
        self.project_vault_tab.update_project_name("")
        self.project_diagram_tab.set_project_id(None)
        self.project_diagram_tab.update_project_name("")
        self.project_reminder_tab.set_project_id(None)
        self.project_reminder_tab.update_project_name("")
        self.stacked_widget.setCurrentWidget(self.tabs)
        self.tabs.setCurrentWidget(self.project_tab)

    @Slot()
    def show_settings_view(self):
        self.stacked_widget.setCurrentWidget(self.setting_tab)

    @Slot()
    def show_about_view(self):
        self.stacked_widget.setCurrentWidget(self.about_tab)

    @Slot()
    def show_project_tabs_view(self):
        self.stacked_widget.setCurrentWidget(self.tabs)

    def retranslate_ui(self):
        self.dock_widget.setWindowTitle(tr("projects_dock"))
        self.sidebar_title_label.setText(tr("projects_dock"))
        if not getattr(self, "is_sidebar_collapsed", False) and not getattr(self, "sidebar_is_horizontal", False):
            self.create_project_button.setText(tr("create_project"))
            self.create_project_button.setIcon(get_fa_icon("plus", color=self._icon_fg(), size=16))
            self.create_project_button.setIconSize(QSize(16, 16))
        if not getattr(self, "is_sidebar_collapsed", False):
            self.sidebar_toggle_button.setToolTip(tr("collapse_sidebar"))
        else:
            self.sidebar_toggle_button.setToolTip(tr("expand_sidebar"))
        self.tools_button.setText(tr("tools_btn"))
        self.tools_button.setIcon(get_fa_icon("rocket", color="#ffffff", size=16))
        self.tools_button.setIconSize(QSize(16, 16))
        self.settings_btn.setToolTip(tr("settings_tooltip"))
        self.about_btn.setToolTip(tr("about_tooltip"))

        # Update tabs
        for idx, (_key, _widget, i18n_key) in enumerate(self._tab_registry):
            self.tabs.setTabText(idx, tr(i18n_key))

        # Retranslate child tabs
        if hasattr(self, "project_tab") and hasattr(self.project_tab, "retranslate_ui"):
            self.project_tab.retranslate_ui()
        if hasattr(self, "project_info_tab") and hasattr(self.project_info_tab, "retranslate_ui"):
            self.project_info_tab.retranslate_ui()
        if hasattr(self, "project_todo_tab") and hasattr(self.project_todo_tab, "retranslate_ui"):
            self.project_todo_tab.retranslate_ui()
        if hasattr(self, "project_note_tab") and hasattr(self.project_note_tab, "retranslate_ui"):
            self.project_note_tab.retranslate_ui()
        if hasattr(self, "project_vault_tab") and hasattr(self.project_vault_tab, "retranslate_ui"):
            self.project_vault_tab.retranslate_ui()
        if hasattr(self, "project_diagram_tab") and hasattr(self.project_diagram_tab, "retranslate_ui"):
            self.project_diagram_tab.retranslate_ui()
        if hasattr(self, "project_reminder_tab") and hasattr(self.project_reminder_tab, "retranslate_ui"):
            self.project_reminder_tab.retranslate_ui()
        if hasattr(self, "setting_tab") and hasattr(self.setting_tab, "retranslate_ui"):
            self.setting_tab.retranslate_ui()
        if hasattr(self, "about_tab") and hasattr(self.about_tab, "retranslate_ui"):
            self.about_tab.retranslate_ui()
        if hasattr(self, "tools_tab") and hasattr(self.tools_tab, "retranslate_ui"):
            self.tools_tab.retranslate_ui()

    def _on_projects_reordered(self, *_args):
        """Sincroniza punteros tras drag & drop en QListWidget y persiste el orden en Mongita."""
        self._persist_project_order()

    def _persist_project_order(self):
        projects_collection = self.db.projects
        refreshed_current = None
        for idx in range(self.project_list_widget.count()):
            item = self.project_list_widget.item(idx)
            if item is None:
                continue
            item.setFlags((item.flags() | Qt.ItemIsDragEnabled) & ~Qt.ItemIsDropEnabled)
            pid = item.data(Qt.UserRole)
            if not pid:
                continue
            if pid == getattr(self, "current_project_id", None):
                refreshed_current = item
            try:
                query_id = ObjectId(pid)
            except Exception:
                query_id = pid
            try:
                projects_collection.update_one(
                    {"_id": query_id},
                    {"$set": {"sort_order": idx}},
                )
            except Exception as e:
                print(f"Error guardando orden de proyecto {pid}: {e}")
        if refreshed_current is not None:
            self.current_project_item = refreshed_current

    def load_projects(self):
        self.gif_labels = []
        self._gif_labels_by_id = {}
        projects_collection = self.db.projects
        projects = list(projects_collection.find())
        projects.sort(key=lambda doc: (doc.get("sort_order") is None, doc.get("sort_order", 0)))

        self.project_list_widget.clear()

        for project in projects:
            desc = project.get('description', '').strip()
            # Truncado elegante y completo con tooltip
            if len(desc) > 30:
                short_desc = desc[:28] + "..."
            else:
                short_desc = desc
            display_text = f"{project['name']}: {short_desc}" if short_desc else project['name']
            item = QListWidgetItem(display_text)
            item.setFlags((item.flags() | Qt.ItemIsDragEnabled) & ~Qt.ItemIsDropEnabled)
            item.setData(Qt.UserRole + 2, display_text)
            item.setToolTip(f"{project['name']}\n{desc}" if desc else project['name'])
            if getattr(self, "is_sidebar_collapsed", False) or getattr(self, "sidebar_is_horizontal", False):
                item.setText("")

            project_id = str(project["_id"])
            item.setData(Qt.UserRole, project_id)

            icon_path = project.get('icon_path', "assets/project_images/default_icon.png")
            item.setData(Qt.UserRole + 1, icon_path)

            project_folder_path = os.path.join(self.storage_dir, project_id)
            if not os.path.exists(project_folder_path):
                try:
                    os.makedirs(project_folder_path)
                except OSError as e:
                    print(f"Error al crear la carpeta: {e}")

            if icon_path.endswith('.gif'):
                gif_label = GIFLabel(icon_path)
                self._gif_labels_by_id[project_id] = gif_label
                self.gif_labels.append((item, gif_label))
                item.setIcon(square_icon(gif_label.currentPixmap()))
            else:
                resolved = get_resource_path(icon_path)
                item.setIcon(square_icon(QPixmap(resolved)))

            item.icon_path = icon_path
            self.project_list_widget.addItem(item)

        if self.project_list_widget.count() > 0:
            first_project_item = self.project_list_widget.item(0)
            self.project_list_widget.setCurrentItem(first_project_item)
            self.display_project_info(first_project_item)

    def update_gif_icons(self):
        gif_map = getattr(self, "_gif_labels_by_id", None)
        if not gif_map:
            return
        for i in range(self.project_list_widget.count()):
            item = self.project_list_widget.item(i)
            if item is None:
                continue
            pid = item.data(Qt.UserRole)
            gif_label = gif_map.get(pid)
            if gif_label is None:
                continue
            try:
                pix = gif_label.currentPixmap()
                if pix and not pix.isNull():
                    item.setIcon(square_icon(pix))
            except Exception:
                continue

    @Slot(int)
    def on_tab_changed(self, index):
        if index < 0 or not self.tabs.isTabVisible(index):
            return
        widget = self.tabs.widget(index)
        if widget is getattr(self, "project_todo_tab", None) and self.current_project_id:
            try:
                if hasattr(self.project_todo_tab, "view_stack") and self.project_todo_tab.view_stack.currentIndex() == 1:
                    self.project_todo_tab.kanban_board.refresh_board()
                else:
                    self.project_todo_tab.load_todos()
            except Exception as e:
                print(f"Error recargando todos en cambio de tab: {e}")
        elif widget is getattr(self, "project_note_tab", None) and self.current_project_id:
            try:
                self.project_note_tab.refresh_notes()
            except Exception as e:
                print(f"Error recargando notas en cambio de tab: {e}")
        elif widget is getattr(self, "project_vault_tab", None) and self.current_project_id:
            try:
                self.project_vault_tab.load_docs_from_dir()
            except Exception as e:
                print(f"Error recargando baúl en cambio de tab: {e}")
        elif widget is getattr(self, "project_diagram_tab", None) and self.current_project_id:
            try:
                self.project_diagram_tab.load_diagrams_from_dir()
            except Exception as e:
                print(f"Error recargando diagramas en cambio de tab: {e}")
        elif widget is getattr(self, "project_reminder_tab", None) and self.current_project_id:
            try:
                self.project_reminder_tab.load_reminders()
            except Exception as e:
                print(f"Error recargando recordatorios en cambio de tab: {e}")

    def _setup_shortcuts(self):
        self.shortcut_global_search = QShortcut(QKeySequence("Ctrl+K"), self)
        self.shortcut_global_search.activated.connect(self.open_global_search)

        self.shortcut_focus_search = QShortcut(QKeySequence("Ctrl+F"), self)
        self.shortcut_focus_search.activated.connect(self._shortcut_focus_search)

        self.shortcut_save = QShortcut(QKeySequence("Ctrl+S"), self)
        self.shortcut_save.activated.connect(self._shortcut_save)

        self.shortcut_new = QShortcut(QKeySequence("Ctrl+N"), self)
        self.shortcut_new.activated.connect(self._shortcut_new)

    @Slot()
    def open_global_search(self):
        dialog = GlobalSearchDialog(self)
        dialog.exec()

    def _navigate_to_search_result(self, entry: dict):
        pid = entry.get("project_id")
        if pid:
            for i in range(self.project_list_widget.count()):
                item = self.project_list_widget.item(i)
                if item.data(Qt.UserRole) == pid:
                    self.project_list_widget.setCurrentItem(item)
                    self.display_project_info(item)
                    break

        self.stacked_widget.setCurrentWidget(self.tabs)
        kind = entry.get("kind")
        kind_to_tab_key = {
            "project": "project",
            "info": "information",
            "todo": "todo",
            "note": "note",
            "vault": "vault",
            "diagram": "diagram",
            "reminder": "reminders",
        }
        tab_key = kind_to_tab_key.get(kind)
        if tab_key and tab_key != "project":
            self.ensure_tab_visible(tab_key, show_notice=True)

        if kind == "project":
            self.tabs.setCurrentWidget(self.project_tab)
        elif kind == "info":
            self.tabs.setCurrentWidget(self.project_info_tab)
            target_key = entry.get("key")
            table = self.project_info_tab.additional_info_table
            for row in range(table.rowCount()):
                k_item = table.item(row, 1)
                if k_item and k_item.text() == target_key:
                    table.selectRow(row)
                    table.scrollToItem(k_item)
                    break
        elif kind == "todo":
            self.tabs.setCurrentWidget(self.project_todo_tab)
            self.project_todo_tab.switch_to_list_view()
            target_id = entry.get("item_id")
            lw = self.project_todo_tab.todo_list_widget
            for i in range(lw.count()):
                it = lw.item(i)
                if it.data(Qt.UserRole) == target_id:
                    lw.setCurrentItem(it)
                    self.project_todo_tab.select_todo_item(it)
                    break
        elif kind == "note":
            self.tabs.setCurrentWidget(self.project_note_tab)
            self.project_note_tab.focus_note_by_id(
                entry.get("note_id") or entry.get("target"),
                open_editor=True,
            )
        elif kind == "vault":
            self.tabs.setCurrentWidget(self.project_vault_tab)
            self.project_vault_tab.open_doc_by_path(entry.get("target"))
        elif kind == "diagram":
            self.tabs.setCurrentWidget(self.project_diagram_tab)
            target = entry.get("target")
            lw = self.project_diagram_tab.diagrams_list
            for i in range(lw.count()):
                it = lw.item(i)
                if it.data(Qt.UserRole) == target:
                    lw.setCurrentItem(it)
                    self.project_diagram_tab.open_selected_diagram(it)
                    break
        elif kind == "reminder":
            self.tabs.setCurrentWidget(self.project_reminder_tab)
            self.project_reminder_tab.focus_reminder_by_id(entry.get("reminder_id"))

    @Slot()
    def _shortcut_focus_search(self):
        if self.stacked_widget.currentWidget() is not self.tabs:
            self.open_global_search()
            return
        current = self.tabs.currentWidget()
        if current is self.project_info_tab and hasattr(self.project_info_tab, "search_input"):
            self.project_info_tab.search_input.setFocus()
            self.project_info_tab.search_input.selectAll()
        elif current is self.project_todo_tab and hasattr(self.project_todo_tab, "search_input"):
            self.project_todo_tab.search_input.setFocus()
            self.project_todo_tab.search_input.selectAll()
        elif current is self.project_note_tab and hasattr(self.project_note_tab, "search_input"):
            self.project_note_tab.search_input.setFocus()
            self.project_note_tab.search_input.selectAll()
        elif current is self.project_vault_tab and hasattr(self.project_vault_tab, "search_input"):
            self.project_vault_tab.search_input.setFocus()
            self.project_vault_tab.search_input.selectAll()
        elif current is self.project_reminder_tab and hasattr(self.project_reminder_tab, "search_input"):
            self.project_reminder_tab.search_input.setFocus()
            self.project_reminder_tab.search_input.selectAll()
        else:
            self.open_global_search()

    @Slot()
    def _shortcut_save(self):
        if self.stacked_widget.currentWidget() is not self.tabs:
            return
        current = self.tabs.currentWidget()
        if current is self.project_tab:
            self.project_tab.save_project_and_info()
        elif current is self.project_info_tab:
            row = self.project_info_tab.additional_info_table.currentRow()
            if row >= 0:
                self.project_info_tab.save_row(row)
        elif current is self.project_todo_tab:
            self.project_todo_tab.save_current_todo()
        elif current is self.project_vault_tab:
            self.project_vault_tab.save_current_doc()
        elif current is self.project_diagram_tab:
            self.project_diagram_tab.save_current_diagram()

    @Slot()
    def _shortcut_new(self):
        if self.stacked_widget.currentWidget() is not self.tabs:
            return
        current = self.tabs.currentWidget()
        if current is self.project_tab:
            self.show_create_project_form()
        elif current is self.project_info_tab and hasattr(self.project_info_tab, "info_name_input"):
            self.project_info_tab.info_name_input.setFocus()
        elif current is self.project_todo_tab:
            self.project_todo_tab.top_add_task_clicked()
        elif current is self.project_note_tab:
            self.project_note_tab.create_new_note()
        elif current is self.project_vault_tab:
            self.project_vault_tab.create_new_doc()
        elif current is self.project_diagram_tab:
            self.project_diagram_tab.create_new_diagram()
        elif current is self.project_reminder_tab:
            self.project_reminder_tab.create_new_reminder()

    @Slot()
    def display_project_info(self, item):
        project_id = item.data(Qt.UserRole)
        if project_id is None: 
            self.show_create_project_form()
            return 

        # Convert to ObjectId for querying
        try:
            p_id = ObjectId(project_id) if isinstance(project_id, str) else project_id
            project = self.db.projects.find_one({"_id": p_id})
        except Exception as e:
            print(f"Error querying project: {e}")
            project = None

        if not project:
            return

        self.stacked_widget.setCurrentWidget(self.tabs)
        self.current_project_item = item
        self.current_project_id = project_id
        self.current_project_name = project["name"]
        self.current_project_description = project["description"]
        self.current_project_info = project.get("info", {})

        icon_path = project.get('icon_path', "assets/project_images/default_icon.png")
        item.setData(Qt.UserRole + 1, icon_path)

        self.project_info_tab.update_project_info(
            self.current_project_name,
            self.current_project_description,
            self.current_project_info
        )
        self.project_tab.update_project_form(
            self.current_project_name,
            self.current_project_description
        )

        if icon_path.endswith('.gif'):
            gif_label = GIFLabel(icon_path)
            icon = QIcon(gif_label.currentPixmap())
        else:
            icon = QIcon(get_resource_path(icon_path))
        self.current_project_item.setIcon(icon)

        #self.project_todo_tab.project_id = self.current_project_id
        self.project_todo_tab.update_project_id(self.current_project_id)
        self.project_note_tab.set_project_id(self.current_project_id)
        self.project_vault_tab.set_project_id(self.current_project_id)
        self.project_diagram_tab.set_project_id(self.current_project_id)
        self.project_reminder_tab.set_project_id(self.current_project_id)

        # Encabezado contextual del proyecto en las pestañas
        self.project_info_tab.update_project_name(self.current_project_name)
        self.project_todo_tab.update_project_name(self.current_project_name)
        self.project_note_tab.update_project_name(self.current_project_name)
        self.project_vault_tab.update_project_name(self.current_project_name)
        self.project_diagram_tab.update_project_name(self.current_project_name)
        self.project_reminder_tab.update_project_name(self.current_project_name)

        # Sincronizar filtro de categories en Information tab (desde info items)
        info = project.get("info", {})
        categories = sorted({
            v.get("category", "") for v in info.values()
            if isinstance(v, dict) and v.get("category", "")
        })
        self.project_info_tab.update_categories_filter(categories)

        self.project_info_tab.clear_search()
        if self.is_tab_visible("information"):
            self.tabs.setCurrentWidget(self.project_info_tab)
        else:
            self.tabs.setCurrentWidget(self.project_tab)

    @Slot()
    def update_project_icon(self, project_name, icon_path):
        if self.current_project_id:
            for i in range(self.project_list_widget.count()):
                item = self.project_list_widget.item(i)
                if item.data(Qt.UserRole) == self.current_project_id:
                    # --- CORRECCIÓN 3: Actualizar la "mochila" de datos ---
                    item.setData(Qt.UserRole + 1, icon_path)
                    
                    if icon_path.endswith('.gif'):
                        gif_label = GIFLabel(icon_path)
                        if not hasattr(self, "_gif_labels_by_id"):
                            self._gif_labels_by_id = {}
                        self._gif_labels_by_id[self.current_project_id] = gif_label
                        item.setIcon(square_icon(gif_label.currentPixmap()))
                    else:
                        if hasattr(self, "_gif_labels_by_id"):
                            self._gif_labels_by_id.pop(self.current_project_id, None)
                        item.setIcon(square_icon(QPixmap(get_resource_path(icon_path))))
                    item.icon_path = icon_path 
                    break

    @Slot()
    def closeEvent(self, event):
        should_minimize = self.config.get("minimize_to_tray", True)
        tray_usable = self.tray_available and self.tray_icon is not None and self.tray_icon.isVisible()

        if should_minimize and tray_usable:
            self.hide()
            self.tray_icon.showMessage(
                "GNU Mau",
                "The application continues to run in the background.",
                QSystemTrayIcon.Information,
                2000
            )
            event.ignore()
        else:
            if hasattr(self, "reminder_monitor") and self.reminder_monitor is not None:
                self.reminder_monitor.stop()
            try:
                self.client.close()
            except Exception as e:
                print(f"Error closing the database: {e}")
            event.accept()
            # Make sure the process ends even when the tray is unavailable
            QApplication.quit()

    @Slot()
    def changeEvent(self, event):
        if (event.type() == QEvent.WindowStateChange and self.isMinimized()
                and self.tray_available and self.tray_icon is not None):
            self.tray_icon.showMessage(
                "Minimized to Tray",
                "The application has been minimized to the system tray",
                QSystemTrayIcon.Information,
                2000
            )

    def minimize_to_tray(self):
        self.hide()

    @Slot()
    def toggle_tools_view(self):
        if self.stacked_widget.currentIndex() == 0:
            # Switch to tools
            self.stacked_widget.setCurrentIndex(1)
            self.tools_button.setText(tr("back_to_projects"))
            tokens = get_theme_tokens(self)
            self.tools_button.setIcon(get_fa_icon("arrow-left", color=tokens["accent_fg"], size=16))
            self.tools_button.setIconSize(QSize(16, 16))
            self._refresh_tools_button_style()
        else:
            # Switch to projects
            self.stacked_widget.setCurrentIndex(0)
            self.tools_button.setText(tr("tools_btn"))
            self.tools_button.setIcon(get_fa_icon("rocket", color=get_theme_tokens(self)["back_btn_fg"], size=16))
            self.tools_button.setIconSize(QSize(16, 16))
            self._refresh_tools_button_style()

if __name__ == "__main__":
    if is_windows():
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("gnumau.app.desktop")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName("GNU Mau")
    app.setApplicationDisplayName("GNU Mau")
    if hasattr(app, "setDesktopFileName"):
        app.setDesktopFileName("gnu-mau")
    emoji_font = get_resource_path("assets/fonts/NotoColorEmoji.ttf")
    if os.path.exists(emoji_font):
        font_id = QFontDatabase.addApplicationFont(emoji_font)
        if font_id != -1:
            print("Loaded bundled emoji font:", QFontDatabase.applicationFontFamilies(font_id))
    window = MainWindow()
    window.show()
    def on_exit():
        print("closing application...")
    app.aboutToQuit.connect(on_exit)
    sys.exit(app.exec())