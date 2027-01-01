import sys
import os
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QLineEdit, QTextEdit, QPushButton,
                               QListWidgetItem, QHBoxLayout, QFileDialog, QTableWidget, QTableWidgetItem,
                               QHeaderView, QCompleter, QApplication, QComboBox,
                               QAbstractItemView)
from PySide6.QtCore import Slot, Qt, QStringListModel, QSize, QEvent, QTimer
import json
from PySide6.QtGui import QIcon, QClipboard, QPixmap, QMovie, QPainter
from bson.objectid import ObjectId
from utils import (SECRET_MASK, VisibleCheckBox, get_fa_icon, get_resource_path, make_relative_path,
                   open_system_terminal, open_browser, is_widget_dark,
                   create_table_action_button, create_table_actions_container,
                   style_table_action_button, refresh_table_action_buttons)
from i18n import tr

# Tamaño cuadrado uniforme del botón de preview y de su lienzo de icono.
SQUARE_SIZE = 48
ICON_SIZE = 42
ICON_MARGIN = 2


def make_square_pixmap(source, canvas=ICON_SIZE, margin=ICON_MARGIN):
    """
    Centra un pixmap en un lienzo cuadrado transparente sin recortar ni
    deformar la imagen (Qt.KeepAspectRatio + margen interno).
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
    """QIcon cuadrado (42x42) para el preview del proyecto."""
    return QIcon(make_square_pixmap(source, ICON_SIZE, ICON_MARGIN))

class ProjectTab(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        layout = QVBoxLayout()

        # ── Inline delete confirmation bar ───────────────────────────────────
        self.confirmation_widget = QWidget()
        self.confirmation_widget.setVisible(False)
        confirm_layout = QHBoxLayout(self.confirmation_widget)
        confirm_layout.setContentsMargins(0, 4, 0, 4)
        confirm_layout.setSpacing(8)

        self.confirm_label = QLabel()
        self.confirm_label.setStyleSheet("color: #e74c3c; font-weight: bold;")
        self.confirm_label.setWordWrap(True)
        confirm_layout.addWidget(self.confirm_label)

        self.confirm_yes_btn = QPushButton(tr("btn_yes_delete"))
        self.confirm_yes_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_yes_btn.setStyleSheet(
            "background-color: #e74c3c; color: white; padding: 5px 12px; border: none; border-radius: 4px; font-weight: bold;"
        )
        self.confirm_yes_btn.clicked.connect(self.confirm_delete_project)
        confirm_layout.addWidget(self.confirm_yes_btn)

        self.confirm_no_btn = QPushButton(tr("btn_cancel"))
        self.confirm_no_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_no_btn.setStyleSheet("padding: 5px 12px;")
        self.confirm_no_btn.clicked.connect(self.cancel_delete_project)
        confirm_layout.addWidget(self.confirm_no_btn)
        confirm_layout.addStretch()
        layout.addWidget(self.confirmation_widget)

        # ── Header: preview clicable del icono + nombre ─────────────────────
        self.change_icon_button = QPushButton()
        self.change_icon_button.setFixedSize(SQUARE_SIZE, SQUARE_SIZE)
        self.change_icon_button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        self.change_icon_button.setText("")
        self.change_icon_button.setCursor(Qt.PointingHandCursor)
        self.change_icon_button.setToolTip(tr("btn_gif"))
        self.change_icon_button.setEnabled(False)
        self.change_icon_button.clicked.connect(self.change_icon)
        self.change_icon_button.setStyleSheet("""
            QPushButton {
                background-color: rgba(128, 128, 128, 0.10);
                border: none;
                border-radius: 6px;
                padding: 0px;
                margin: 0px;
                min-width: 48px;
                max-width: 48px;
                min-height: 48px;
                max-height: 48px;
            }
            QPushButton:hover {
                background-color: rgba(128, 128, 128, 0.20);
            }
            QPushButton:disabled {
                background-color: rgba(128, 128, 128, 0.04);
            }
        """)
        self.icon_movie = None

        header_layout = QHBoxLayout()
        header_layout.setSpacing(10)
        header_layout.addWidget(self.change_icon_button, 0, Qt.AlignTop)

        name_layout = QVBoxLayout()
        name_layout.setSpacing(2)
        self.name_label = QLabel(tr("project_name"))
        self.name_input = QLineEdit()
        name_layout.addWidget(self.name_label)
        name_layout.addWidget(self.name_input)
        header_layout.addLayout(name_layout, 1)

        self.delete_project_btn = QPushButton(tr("delete_project"))
        self.delete_project_btn.setIcon(get_fa_icon("trash", color="#e74c3c", size=13))
        self.delete_project_btn.setIconSize(QSize(13, 13))
        self.delete_project_btn.setCursor(Qt.PointingHandCursor)
        self.delete_project_btn.setToolTip(tr("delete_project_tooltip"))
        self.delete_project_btn.setStyleSheet("""
            QPushButton {
                padding: 5px 10px;
                border-radius: 4px;
                border: 1px solid #e74c3c;
                color: #e74c3c;
                background: transparent;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: rgba(231, 76, 60, 0.14);
            }
        """)
        self.delete_project_btn.clicked.connect(self.prompt_delete_project)
        self.delete_project_btn.setVisible(False)
        header_layout.addWidget(self.delete_project_btn, 0, Qt.AlignBottom)

        layout.addLayout(header_layout)

        self._update_project_icon_preview(None)

        self.description_label = QLabel(tr("project_description"))
        self.description_input = QTextEdit()
        self.description_input.setMaximumHeight(60)
        layout.addWidget(self.description_label)
        layout.addWidget(self.description_input)

        # ── Key-value registration ──────────────────────────────────────────
        self.register_kv_label = QLabel(tr("register_key_value"))
        layout.addWidget(self.register_kv_label)

        self.toolbar_layout = QHBoxLayout()
        self.toolbar_layout.setSpacing(6)

        self.info_name_input = QLineEdit()
        self.info_name_input.setPlaceholderText(tr("key_placeholder"))
        self.info_name_input.setMinimumWidth(90)

        self.info_value_input = QLineEdit()
        self.info_value_input.setPlaceholderText(tr("value_placeholder"))
        self.info_value_input.setMinimumWidth(110)

        self.action_selector = QComboBox()
        self.action_selector.setIconSize(QSize(14, 14))
        self.action_selector.addItem(get_fa_icon("ban", color="#9cdcfe", size=14), tr("action_none"))
        self.action_selector.addItem(get_fa_icon("terminal", color="#9cdcfe", size=14), tr("action_terminal"))
        self.action_selector.addItem(get_fa_icon("globe", color="#9cdcfe", size=14), tr("action_browser"))
        self.action_selector.setMinimumWidth(155)
        self.action_selector.setSizeAdjustPolicy(QComboBox.AdjustToContents)

        # Category selector — editable para escribir nueva categoría
        self.category_selector = QComboBox()
        self.category_selector.setEditable(True)
        self.category_selector.setInsertPolicy(QComboBox.NoInsert)
        self.category_selector.lineEdit().setPlaceholderText(tr("category_placeholder"))
        self.category_selector.setMinimumWidth(160)
        self.category_selector.setMaximumWidth(220)
        self._cat_completer = QCompleter(self)
        self._cat_completer.setCaseSensitivity(Qt.CaseInsensitive)
        self._cat_completer.setFilterMode(Qt.MatchContains)
        self.category_selector.setCompleter(self._cat_completer)

        self.secret_checkbox = VisibleCheckBox(tr("secret_field"))
        self.secret_checkbox.setIcon(get_fa_icon("lock", color="#9cdcfe", size=14))
        self.secret_checkbox.setIconSize(QSize(14, 14))
        self.secret_checkbox.setToolTip(tr("secret_field_tooltip"))
        self.secret_checkbox.setCursor(Qt.PointingHandCursor)
        self.secret_checkbox.toggled.connect(self._toggle_secret_mode)

        self.toolbar_layout.addWidget(self.info_name_input, 2)
        self.toolbar_layout.addWidget(self.info_value_input, 2)
        self.toolbar_layout.addWidget(self.action_selector, 0)
        self.toolbar_layout.addWidget(self.category_selector, 1)
        self.toolbar_layout.addWidget(self.secret_checkbox, 0)

        layout.addLayout(self.toolbar_layout)

        # ── Save button (above the list) ─────────────────────────────────────
        self.save_all_button = QPushButton(tr("btn_save"))
        self.save_all_button.setIcon(get_fa_icon("floppy-disk", color="#ffffff", size=14))
        self.save_all_button.setIconSize(QSize(14, 14))
        self.save_all_button.setCursor(Qt.PointingHandCursor)
        self.save_all_button.setStyleSheet("""
            QPushButton {
                font-weight: bold;
                background-color: #4CAF50;
                color: white;
                padding: 7px;
                border: none;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #45a049; }
        """)
        self.save_all_button.clicked.connect(self.save_project_and_info)
        layout.addWidget(self.save_all_button)

        # ── Table ────────────────────────────────────────────────────────────
        self.additional_info_table = QTableWidget(0, 3)
        self.additional_info_table.setHorizontalHeaderLabels([tr("table_key"), tr("table_value"), tr("table_actions")])
        header = self.additional_info_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        self.additional_info_table.setColumnWidth(2, 110)
        self.additional_info_table.setAlternatingRowColors(True)
        self.additional_info_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.additional_info_table.verticalHeader().setVisible(False)
        layout.addWidget(self.additional_info_table)


        self.setLayout(layout)

    # ─────────────────────────────────────────────────────────────────────────
    # Categories helpers
    # ─────────────────────────────────────────────────────────────────────────

    def _get_all_categories(self) -> list:
        """Unique categories used by this project's info items."""
        cats = set()
        info = getattr(self.main_window, 'current_project_info', {})
        for item in info.values():
            if isinstance(item, dict):
                cat = item.get('category', '')
                if cat:
                    cats.add(cat)
        return sorted(cats)

    def _refresh_category_selector(self):
        """Rellena el combo con las categorías existentes (sin borrar lo escrito)."""
        cats = self._get_all_categories()
        current_text = self.category_selector.currentText()
        self.category_selector.blockSignals(True)
        self.category_selector.clear()
        self.category_selector.addItem("")          # opción vacía = sin categoría
        for cat in cats:
            self.category_selector.addItem(cat)
        self._cat_completer.setModel(self.category_selector.model())
        # Restaurar lo que había escrito
        self.category_selector.setCurrentText(current_text)
        self.category_selector.blockSignals(False)

    def _sync_info_tab_filter(self):
        """Actualiza el filtro de Information tab con las categorías actuales."""
        if hasattr(self.main_window, 'project_info_tab'):
            self.main_window.project_info_tab.update_categories_filter(
                self._get_all_categories()
            )

    # ─────────────────────────────────────────────────────────────────────────
    # Save logic
    # ─────────────────────────────────────────────────────────────────────────

    @Slot()
    def save_project_and_info(self):
        key = self.info_name_input.text().strip()
        value = self.info_value_input.text().strip()

        if key and value:
            self.add_project_info_logic(key, value)

        self.save_project_metadata()

    def _toggle_secret_mode(self, checked):
        """Conmuta el campo de valor entre texto visible y contraseña."""
        self.info_value_input.setEchoMode(
            QLineEdit.Password if checked else QLineEdit.Normal
        )

    def add_project_info_logic(self, name, value):
        idx = self.action_selector.currentIndex()
        action_type = [None, "terminal", "browser"][idx]
        category = self.category_selector.currentText().strip()
        is_secret = self.secret_checkbox.isChecked()

        existing = self.main_window.current_project_info.get(name)
        existing_pinned = bool(existing.get("pinned", False)) if isinstance(existing, dict) else False

        info_data = {
            "value": value,
            "action": action_type,
            "category": category,
            "is_secret": is_secret,
            "pinned": existing_pinned,
        }
        self.main_window.current_project_info[name] = info_data
        self.add_info_item(name, value, action_type, is_secret=is_secret)

        self.info_name_input.clear()
        self.info_value_input.clear()
        self.action_selector.setCurrentIndex(0)
        self.category_selector.setCurrentIndex(0)
        self.secret_checkbox.setChecked(False)

        self._refresh_category_selector()
        self._sync_info_tab_filter()

    def save_project_metadata(self):
        project_name = self.name_input.text().strip()
        project_description = self.description_input.toPlainText().strip()

        if not project_name:
            return

        projects_collection = self.main_window.db.projects

        if self.main_window.current_project_item is None:
            default_path = "assets/project_images/default_icon.png"
            project_doc = {
                "name": project_name,
                "description": project_description,
                "info": self.main_window.current_project_info,
                "icon_path": default_path,
                "sort_order": self.main_window.project_list_widget.count(),
            }
            result = projects_collection.insert_one(project_doc)
            self.main_window.current_project_id = str(result.inserted_id)
            self.main_window.current_project_name = project_name
            self.main_window.current_project_description = project_description

            short_desc = (project_description[:28] + "...") if len(project_description) > 30 else project_description
            display_text = f"{project_name}: {short_desc}" if short_desc else project_name
            new_item = QListWidgetItem(display_text)
            new_item.setFlags((new_item.flags() | Qt.ItemIsDragEnabled) & ~Qt.ItemIsDropEnabled)
            new_item.setData(Qt.UserRole + 2, display_text)
            new_item.setToolTip(f"{project_name}\n{project_description}" if project_description else project_name)
            if getattr(self.main_window, "is_sidebar_collapsed", False) or getattr(self.main_window, "sidebar_is_horizontal", False):
                new_item.setText("")
            new_item.setIcon(QIcon(default_path))
            new_item.setData(Qt.UserRole, self.main_window.current_project_id)
            new_item.setData(Qt.UserRole + 1, default_path)
            self.main_window.project_list_widget.addItem(new_item)
            self.main_window.current_project_item = new_item

            self.change_icon_button.setEnabled(True)
            self.set_delete_visible(True)

        else:
            p_id = self.main_window.current_project_id
            if isinstance(p_id, str): p_id = ObjectId(p_id)

            projects_collection.update_one(
                {"_id": p_id},
                {"$set": {
                    "name": project_name,
                    "description": project_description,
                    "info": self.main_window.current_project_info
                }}
            )

            self.main_window.current_project_name = project_name
            self.main_window.current_project_description = project_description
            short_desc = (project_description[:28] + "...") if len(project_description) > 30 else project_description
            display_text = f"{project_name}: {short_desc}" if short_desc else project_name
            cur_item = self.main_window.current_project_item
            cur_item.setData(Qt.UserRole + 2, display_text)
            cur_item.setToolTip(f"{project_name}\n{project_description}" if project_description else project_name)
            if not (getattr(self.main_window, "is_sidebar_collapsed", False) or getattr(self.main_window, "sidebar_is_horizontal", False)):
                cur_item.setText(display_text)

        self.main_window.statusBar().showMessage(f"Project '{project_name}' saved!", 3000)

        if hasattr(self.main_window, 'project_info_tab'):
            self.main_window.project_info_tab.update_project_info(
                project_name, project_description, self.main_window.current_project_info
            )
        if hasattr(self.main_window, 'project_todo_tab'):
            if self.main_window.project_todo_tab.project_id != self.main_window.current_project_id:
                self.main_window.project_todo_tab.update_project_id(self.main_window.current_project_id)
            self.main_window.project_todo_tab.update_project_name(project_name)
        if hasattr(self.main_window, 'project_note_tab'):
            if self.main_window.project_note_tab.project_id != self.main_window.current_project_id:
                self.main_window.project_note_tab.set_project_id(self.main_window.current_project_id)
            self.main_window.project_note_tab.update_project_name(project_name)
        if hasattr(self.main_window, 'project_vault_tab'):
            if self.main_window.project_vault_tab.project_id != self.main_window.current_project_id:
                self.main_window.project_vault_tab.set_project_id(self.main_window.current_project_id)
            self.main_window.project_vault_tab.update_project_name(project_name)
        if hasattr(self.main_window, 'project_diagram_tab'):
            if self.main_window.project_diagram_tab.project_id != self.main_window.current_project_id:
                self.main_window.project_diagram_tab.set_project_id(self.main_window.current_project_id)
            self.main_window.project_diagram_tab.update_project_name(project_name)
        if hasattr(self.main_window, 'project_reminder_tab'):
            if self.main_window.project_reminder_tab.project_id != self.main_window.current_project_id:
                self.main_window.project_reminder_tab.set_project_id(self.main_window.current_project_id)
            self.main_window.project_reminder_tab.update_project_name(project_name)

    @Slot()
    def change_icon(self):
        initial_dir = os.path.join(os.getcwd(), "assets/project_images")
        icon_path, _ = QFileDialog.getOpenFileName(self, "Select Icon", initial_dir, "Images (*.gif *.png *.ico *.webp)")

        if icon_path:
            stored_path = make_relative_path(icon_path)
            if hasattr(self.main_window, 'current_project_id') and self.main_window.current_project_id:
                try:
                    p_id = self.main_window.current_project_id
                    if isinstance(p_id, str):
                        p_id = ObjectId(p_id)
                    result = self.main_window.db.projects.update_one(
                        {"_id": p_id},
                        {"$set": {"icon_path": stored_path}}
                    )
                    if result.modified_count == 0:
                        self.main_window.db.projects.update_one(
                            {"name": self.name_input.text()},
                            {"$set": {"icon_path": stored_path}}
                        )
                except Exception as e:
                    print(f"ERROR al guardar icono: {e}")

            if self.main_window.current_project_item:
                self.main_window.current_project_item.setIcon(QIcon(icon_path))
                self.main_window.current_project_item.setData(Qt.UserRole + 1, icon_path)

            self.main_window.update_project_icon(self.name_input.text(), icon_path)
            # Refrescar la previsualización de la cabecera (GIF o imagen)
            self._update_project_icon_preview(stored_path)

    def _stop_icon_movie(self):
        """Detiene y libera la animación actual de la previsualización."""
        if self.icon_movie is not None:
            try:
                self.icon_movie.frameChanged.disconnect(self._on_icon_frame)
            except (RuntimeError, TypeError):
                pass
            try:
                self.icon_movie.stop()
            except Exception:
                pass
            self.icon_movie = None

    def _on_icon_frame(self, _frame):
        """Actualiza el icono del botón de preview con el frame actual del GIF."""
        if self.icon_movie is not None:
            pixmap = self.icon_movie.currentPixmap()
            if not pixmap.isNull():
                self.change_icon_button.setIcon(square_icon(pixmap))

    def _update_project_icon_preview(self, icon_path):
        """Muestra el icono/GIF del proyecto en el botón de preview."""
        self._stop_icon_movie()

        if not icon_path:
            icon_path = "assets/project_images/default_icon.png"

        resolved = icon_path if os.path.isabs(icon_path) else get_resource_path(icon_path)
        if not os.path.exists(resolved):
            resolved = get_resource_path("assets/project_images/default_icon.png")
        if not os.path.exists(resolved):
            self.change_icon_button.setIcon(QIcon())
            return

        is_gif = str(icon_path).lower().endswith(".gif") or resolved.lower().endswith(".gif")
        if is_gif:
            movie = QMovie(resolved)
            if movie.isValid():
                self.icon_movie = movie
                movie.frameChanged.connect(self._on_icon_frame)
                movie.start()
                self._on_icon_frame(0)
                return

        pixmap = QPixmap(resolved)
        if not pixmap.isNull():
            self.change_icon_button.setIcon(square_icon(pixmap))
        else:
            self.change_icon_button.setIcon(QIcon())

    def reset_icon_preview(self):
        """Vuelve al icono por defecto (por ejemplo al crear un proyecto)."""
        self._update_project_icon_preview(None)

    # ─────────────────────────────────────────────────────────────────────────
    # Load / display
    # ─────────────────────────────────────────────────────────────────────────

    def update_project_form(self, name, description):
        self.cancel_delete_project()
        self.name_input.setText(name)
        self.description_input.setText(description)
        self.name_input.setReadOnly(False)
        self.description_input.setReadOnly(False)
        self.change_icon_button.setEnabled(True)
        self.set_delete_visible(True)

        # Previsualización del icono/GIF del proyecto seleccionado
        icon_path = "assets/project_images/default_icon.png"
        current_item = getattr(self.main_window, "current_project_item", None)
        if current_item is not None:
            icon_path = current_item.data(Qt.UserRole + 1) or icon_path
        self._update_project_icon_preview(icon_path)

        self.update_additional_info_table()
        self._refresh_category_selector()
        self._sync_info_tab_filter()

    def update_additional_info_table(self):
        self.clear_table()
        info_dict = getattr(self.main_window, 'current_project_info', {})
        for key, info_item in info_dict.items():
            value = info_item["value"] if isinstance(info_item, dict) else info_item

            action = "none"
            is_secret = False
            if isinstance(info_item, dict):
                action = info_item.get("action")
                if not action and info_item.get("terminal"):
                    action = "terminal"
                is_secret = bool(info_item.get("is_secret", False))

            self.add_info_item(key, value, action, is_secret=is_secret)

    def clear_table(self):
        self.additional_info_table.setRowCount(0)

    def add_info_item(self, key, value, action=None, is_secret=False):
        row_position = self.additional_info_table.rowCount()
        self.additional_info_table.insertRow(row_position)
        self.additional_info_table.setItem(row_position, 0, QTableWidgetItem(key))

        value_item = QTableWidgetItem(SECRET_MASK if is_secret else value)
        value_item.setData(Qt.UserRole, value)
        value_item.setData(Qt.UserRole + 1, bool(is_secret))
        value_item.setData(Qt.UserRole + 2, False)
        self.additional_info_table.setItem(row_position, 1, value_item)

        is_dark = is_widget_dark(self)
        buttons = []

        if is_secret:
            reveal_btn = create_table_action_button(
                "reveal",
                tr("reveal_secret"),
                active=False,
                is_dark=is_dark,
            )
            reveal_btn.clicked.connect(
                lambda checked=False, item=value_item, btn=reveal_btn: self._toggle_secret_row(item, btn)
            )
            buttons.append(reveal_btn)

        copy_button = create_table_action_button(
            "copy",
            tr("copy_tooltip"),
            is_dark=is_dark,
            on_click=lambda checked=False, k=key, item=value_item: self.copy_to_clipboard(
                item.data(Qt.UserRole), k
            ),
        )
        buttons.append(copy_button)

        if action == "terminal":
            term_btn = create_table_action_button(
                "terminal",
                tr("action_terminal"),
                is_dark=is_dark,
                on_click=lambda checked=False, v=value: open_system_terminal(v),
            )
            buttons.append(term_btn)

        elif action == "browser":
            web_btn = create_table_action_button(
                "browser",
                tr("action_browser"),
                is_dark=is_dark,
                on_click=lambda checked=False, v=value: open_browser(v),
            )
            buttons.append(web_btn)

        self.additional_info_table.setCellWidget(
            row_position, 2, create_table_actions_container(buttons)
        )

    def _toggle_secret_row(self, value_item, reveal_btn):
        """Muestra u oculta el valor real de una fila secreta."""
        if not value_item.data(Qt.UserRole + 1):
            return

        is_revealed = bool(value_item.data(Qt.UserRole + 2))
        real_value = value_item.data(Qt.UserRole) or ""

        if is_revealed:
            value_item.setText(SECRET_MASK)
            value_item.setData(Qt.UserRole + 2, False)
            reveal_btn.setToolTip(tr("reveal_secret"))
        else:
            value_item.setText(real_value)
            value_item.setData(Qt.UserRole + 2, True)
            reveal_btn.setToolTip(tr("hide_secret"))

        style_table_action_button(
            reveal_btn, "reveal", active=not is_revealed, is_dark=is_widget_dark(self)
        )

    @Slot()
    def copy_to_clipboard(self, text, key=None):
        clipboard = QApplication.clipboard()
        clipboard.setText(text)
        if key and hasattr(self.main_window, "show_snackbar"):
            self.main_window.show_snackbar(
                tr("copied_key_success").format(key=key), 2500
            )

    def set_delete_visible(self, visible: bool):
        if hasattr(self, "delete_project_btn"):
            self.delete_project_btn.setVisible(bool(visible))

    @Slot()
    def prompt_delete_project(self):
        pid = getattr(self.main_window, "current_project_id", None)
        if not pid or getattr(self.main_window, "current_project_item", None) is None:
            return
        pname = getattr(self.main_window, "current_project_name", "") or self.name_input.text().strip()
        self.confirm_label.setText(tr("confirm_delete_project").format(name=pname))
        self.confirmation_widget.setVisible(True)

    @Slot()
    def confirm_delete_project(self):
        pid = getattr(self.main_window, "current_project_id", None)
        pname = getattr(self.main_window, "current_project_name", "") or self.name_input.text().strip()
        self.cancel_delete_project()
        if pid and hasattr(self.main_window, "delete_project_and_refresh"):
            self.main_window.delete_project_and_refresh(pid, pname)

    @Slot()
    def cancel_delete_project(self):
        if hasattr(self, "confirmation_widget"):
            self.confirmation_widget.setVisible(False)

    def retranslate_ui(self):
        self.name_label.setText(tr("project_name"))
        self.description_label.setText(tr("project_description"))
        self.delete_project_btn.setText(tr("delete_project"))
        self.delete_project_btn.setToolTip(tr("delete_project_tooltip"))
        self.confirm_yes_btn.setText(tr("btn_yes_delete"))
        self.confirm_no_btn.setText(tr("btn_cancel"))
        if self.confirmation_widget.isVisible():
            pname = getattr(self.main_window, "current_project_name", "") or self.name_input.text().strip()
            self.confirm_label.setText(tr("confirm_delete_project").format(name=pname))
        self.register_kv_label.setText(tr("register_key_value"))
        self.info_name_input.setPlaceholderText(tr("key_placeholder"))
        self.info_value_input.setPlaceholderText(tr("value_placeholder"))
        self.category_selector.lineEdit().setPlaceholderText(tr("category_placeholder"))
        self.secret_checkbox.setText(tr("secret_field"))
        self.secret_checkbox.setToolTip(tr("secret_field_tooltip"))
        self.additional_info_table.setHorizontalHeaderLabels([
            tr("table_key"), tr("table_value"), tr("table_actions")
        ])
        self.save_all_button.setText(tr("btn_save"))
        self.save_all_button.setIcon(get_fa_icon("floppy-disk", color="#ffffff", size=14))
        self.save_all_button.setIconSize(QSize(14, 14))
        self.change_icon_button.setText("")
        self.change_icon_button.setToolTip(tr("btn_gif"))

        # Opciones de acción preservando el índice seleccionado
        current_idx = self.action_selector.currentIndex()
        self.action_selector.blockSignals(True)
        self.action_selector.clear()
        self.action_selector.addItem(get_fa_icon("ban", color="#9cdcfe", size=14), tr("action_none"))
        self.action_selector.addItem(get_fa_icon("terminal", color="#9cdcfe", size=14), tr("action_terminal"))
        self.action_selector.addItem(get_fa_icon("globe", color="#9cdcfe", size=14), tr("action_browser"))
        self.action_selector.setCurrentIndex(max(0, min(current_idx, 2)))
        self.action_selector.blockSignals(False)

        # Tooltips de copiar/revelar en las filas existentes
        for row in range(self.additional_info_table.rowCount()):
            value_item = self.additional_info_table.item(row, 1)
            actions_widget = self.additional_info_table.cellWidget(row, 2)
            if not actions_widget or not value_item:
                continue
            revealed = bool(value_item.data(Qt.UserRole + 2))
            for btn in actions_widget.findChildren(QPushButton):
                role = btn.property("mau_role")
                if role == "copy":
                    btn.setToolTip(tr("copy_tooltip"))
                elif role == "reveal":
                    btn.setToolTip(tr("hide_secret") if revealed else tr("reveal_secret"))
                elif role == "terminal":
                    btn.setToolTip(tr("action_terminal"))
                elif role == "browser":
                    btn.setToolTip(tr("action_browser"))

    def _refresh_action_buttons(self):
        refresh_table_action_buttons(self.additional_info_table, 2, self)
        if hasattr(self, "secret_checkbox"):
            self.secret_checkbox.setIcon(get_fa_icon("lock", color="#9cdcfe", size=14))
        if hasattr(self, "action_selector"):
            self.action_selector.setItemIcon(0, get_fa_icon("ban", color="#9cdcfe", size=14))
            self.action_selector.setItemIcon(1, get_fa_icon("terminal", color="#9cdcfe", size=14))
            self.action_selector.setItemIcon(2, get_fa_icon("globe", color="#9cdcfe", size=14))

    def changeEvent(self, event):
        if event.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange, QEvent.StyleChange):
            self._refresh_action_buttons()
            QTimer.singleShot(0, self._refresh_action_buttons)
        super().changeEvent(event)
