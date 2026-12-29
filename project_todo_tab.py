# Pyside imports
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QListWidget, QListWidgetItem, QLineEdit, QAbstractItemView,
    QApplication, QLabel, QSplitter, QStackedWidget, QSizePolicy,
    QComboBox, QMenu
)
from PySide6.QtCore import QTimer, Qt, QSize, QPoint, QEvent
from PySide6.QtGui import QTextCursor, QTextCharFormat, QFont
# Other imports
from bson.objectid import ObjectId
# MAU imports
from todo_text_editor import TodoTextEditor
from emoji_picker import EmojiPicker
from utils import (VisibleCheckBox, clean_text_format, format_project_header, get_fa_icon,
                   get_segmented_button_styles, get_theme_tokens)
from i18n import tr
from kanban_view import (
    KanbanBoardWidget, get_priority_meta, normalize_priority, populate_priority_combo
)

class ProjectTodoTab(QWidget):
    def __init__(self, main_window, project_id):
        super().__init__()
        self.main_window = main_window
        self.project_id = project_id
        self.todos_collection = self.main_window.db.todos
        self.current_project_name = ""
        self.current_todo_id = None
        self.current_todo_item = None  # Rastreo explícito del item seleccionado
        self._todos_to_delete = []
        self._confirm_mode = None
        self._confirm_title_text = ""
        self._confirm_count = 0
        self._selected_column_filter = None

        self.init_ui()
        self.load_todos()

    def init_ui(self):
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(15, 15, 15, 15)
        self.main_layout.setSpacing(8)

        # Project contextual header
        self.project_header_label = QLabel()
        self.project_header_label.setFixedHeight(26)
        self.project_header_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.project_header_label.setStyleSheet("margin: 0px; padding: 0px;")
        self.main_layout.addWidget(self.project_header_label)

        # Confirmation Widget (Inline - Top Level)
        self.confirmation_widget = QWidget()
        self.confirmation_widget.setVisible(False)
        self.confirm_layout = QHBoxLayout(self.confirmation_widget)
        self.confirm_layout.setContentsMargins(0, 5, 0, 5)
        self.confirm_layout.setSpacing(8)

        self.confirm_label = QLabel("")
        self.confirm_label.setStyleSheet("color: #e74c3c; font-weight: bold;")
        self.confirm_layout.addWidget(self.confirm_label)

        self.confirm_yes_btn = QPushButton(tr("btn_yes_delete"))
        self.confirm_yes_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_yes_btn.setStyleSheet(
            "background-color: #e74c3c; color: white; padding: 5px 12px; border: none; border-radius: 4px; font-weight: bold;"
        )
        self.confirm_yes_btn.clicked.connect(self.confirm_deletion)
        self.confirm_layout.addWidget(self.confirm_yes_btn)

        self.confirm_no_btn = QPushButton(tr("btn_cancel"))
        self.confirm_no_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_no_btn.setStyleSheet("padding: 5px 12px;")
        self.confirm_no_btn.clicked.connect(self.cancel_deletion)
        self.confirm_layout.addWidget(self.confirm_no_btn)

        self.confirm_layout.addStretch()

        self.main_layout.addWidget(self.confirmation_widget)

        # Top Control Bar (Search + Add Column + View Switcher)
        self.top_control_layout = QHBoxLayout()
        self.top_control_layout.setContentsMargins(0, 0, 0, 6)
        self.top_control_layout.setSpacing(10)

        # Buscador de tareas (hereda el tema activo)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("search_tasks_placeholder", "Search tasks..."))
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setStyleSheet("""
            QLineEdit {
                padding: 5px 10px;
                border-radius: 6px;
                font-size: 13px;
            }
        """)
        self.search_action = self.search_input.addAction(
            get_fa_icon("magnifying-glass", color="#9cdcfe", size=14),
            QLineEdit.LeadingPosition,
        )
        self.filter_action = self.search_input.addAction(
            get_fa_icon("filter", color="#9cdcfe", size=14),
            QLineEdit.TrailingPosition,
        )
        self.filter_action.setToolTip(tr("filter_by_column", "Filter by column"))
        self.filter_action.triggered.connect(self._show_column_filter_menu)
        self.search_input.textChanged.connect(self.on_search_changed)
        self.top_control_layout.addWidget(self.search_input, stretch=1)

        # Botón Nueva Tarea (funciona en ambas vistas)
        self.top_add_task_btn = QPushButton(tr("new_list", "New Task"))
        self.top_add_task_btn.setIcon(get_fa_icon("plus", color="#9cdcfe", size=14))
        self.top_add_task_btn.setIconSize(QSize(14, 14))
        self.top_add_task_btn.setCursor(Qt.PointingHandCursor)
        self.top_add_task_btn.setFixedHeight(30)
        self.top_add_task_btn.setStyleSheet("""
            QPushButton {
                background-color: rgba(128, 128, 128, 0.12);
                border: 1px solid rgba(128, 128, 128, 0.25);
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: rgba(128, 128, 128, 0.22);
            }
        """)
        self.top_add_task_btn.clicked.connect(self.top_add_task_clicked)
        self.top_control_layout.addWidget(self.top_add_task_btn)

        # Botón Agregar Columna (activo en vista Board)
        self.add_column_btn = QPushButton(tr("add_column", "Add Column"))
        self.add_column_btn.setIcon(get_fa_icon("table-columns", color="#9cdcfe", size=14))
        self.add_column_btn.setIconSize(QSize(14, 14))
        self.add_column_btn.setCursor(Qt.PointingHandCursor)
        self.add_column_btn.setFixedHeight(30)
        self.add_column_btn.clicked.connect(self.add_column_clicked)
        self.top_control_layout.addWidget(self.add_column_btn)

        # Selector segmentado de vista: [ List ] [ Board ] (cambio en 1 clic sin desplazamientos)
        self.btn_view_list = QPushButton(tr("view_list", "List"))
        self.btn_view_list.setIcon(get_fa_icon("list", color="#ffffff", size=14))
        self.btn_view_list.setIconSize(QSize(14, 14))
        self.btn_view_list.setCursor(Qt.PointingHandCursor)
        self.btn_view_list.setFixedHeight(30)
        self.btn_view_list.clicked.connect(self.switch_to_list_view)

        self.btn_view_board = QPushButton(tr("view_board", "Board"))
        self.btn_view_board.setIcon(get_fa_icon("table-columns", color="#9cdcfe", size=14))
        self.btn_view_board.setIconSize(QSize(14, 14))
        self.btn_view_board.setCursor(Qt.PointingHandCursor)
        self.btn_view_board.setFixedHeight(30)
        self.btn_view_board.clicked.connect(self.switch_to_board_view)

        self.update_view_buttons(0)

        self.top_control_layout.addWidget(self.btn_view_list)
        self.top_control_layout.addWidget(self.btn_view_board)

        self.main_layout.addLayout(self.top_control_layout)

        # QStackedWidget para alternar entre vista Clásica y Kanban
        self.view_stack = QStackedWidget()
        self.main_layout.addWidget(self.view_stack)

        # Vista Clásica (Barra de selección masiva + QSplitter)
        self.classic_view_widget = QWidget()
        self.classic_view_layout = QVBoxLayout(self.classic_view_widget)
        self.classic_view_layout.setContentsMargins(0, 0, 0, 0)
        self.classic_view_layout.setSpacing(6)

        self.selection_bar = QWidget()
        self.selection_bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.selection_bar.setVisible(False)
        selection_layout = QHBoxLayout(self.selection_bar)
        selection_layout.setContentsMargins(0, 2, 0, 2)
        selection_layout.setSpacing(8)

        self.select_all_checkbox = VisibleCheckBox(tr("select_all"))
        self.select_all_checkbox.setCursor(Qt.PointingHandCursor)
        self.select_all_checkbox.clicked.connect(self._on_select_all_clicked)
        selection_layout.addWidget(self.select_all_checkbox)

        selection_layout.addStretch()

        self.delete_selected_btn = QPushButton(tr("delete_selected"))
        self.delete_selected_btn.setIcon(get_fa_icon("trash", color="#e74c3c", size=13))
        self.delete_selected_btn.setIconSize(QSize(13, 13))
        self.delete_selected_btn.setCursor(Qt.PointingHandCursor)
        self.delete_selected_btn.setStyleSheet("""
            QPushButton {
                padding: 4px 10px;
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
        self.delete_selected_btn.clicked.connect(self.on_delete_selected_clicked)
        selection_layout.addWidget(self.delete_selected_btn)

        self.classic_view_layout.addWidget(self.selection_bar)

        # Divisor redimensionable (QSplitter) para vista clásica
        self.splitter = QSplitter(Qt.Horizontal)

        self.left_panel = QWidget()
        self.left_panel_layout = QVBoxLayout(self.left_panel)
        self.left_panel_layout.setContentsMargins(0, 0, 0, 0)
        self.left_panel_layout.setSpacing(5)

        self.todo_list_widget = QListWidget()
        self.todo_list_widget.setDragDropMode(QAbstractItemView.InternalMove)
        self.todo_list_widget.itemClicked.connect(self.select_todo_item)
        self.todo_list_widget.model().rowsMoved.connect(self._on_rows_moved)

        self.left_panel_layout.addWidget(self.todo_list_widget)

        # --- Panel Derecho ---
        self.right_panel = QWidget()
        self.right_panel_layout = QVBoxLayout(self.right_panel)

        self.title_row_layout = QHBoxLayout()
        self.title_row_layout.setContentsMargins(0, 0, 0, 0)
        self.title_row_layout.setSpacing(8)

        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText(tr("list_title_placeholder"))
        self.title_input.textChanged.connect(self.start_save_timer)
        self.title_row_layout.addWidget(self.title_input, stretch=1)

        self.priority_label = QLabel(tr("priority_label", "Priority:"))
        self.priority_label.setStyleSheet("font-weight: 500;")
        self.title_row_layout.addWidget(self.priority_label)

        self.priority_combo = QComboBox()
        populate_priority_combo(self.priority_combo, "medium")
        self.priority_combo.setMinimumWidth(115)
        self.priority_combo.currentIndexChanged.connect(self._on_priority_changed)
        self.title_row_layout.addWidget(self.priority_combo)

        self.toolbar_layout = QHBoxLayout()
        self.checkbox_button = QPushButton(tr("insert_task"))
        self.checkbox_button.setIcon(get_fa_icon("plus", color="#9cdcfe", size=14))
        self.checkbox_button.setIconSize(QSize(14, 14))
        self.checkbox_button.clicked.connect(self.insert_checkbox_at_cursor)
        self.toolbar_layout.addWidget(self.checkbox_button)

        self.emoji_button = QPushButton("😊")
        self.emoji_button.setFixedWidth(35) 
        self.emoji_button.clicked.connect(self.open_emoji_picker)
        self.toolbar_layout.addWidget(self.emoji_button)

        self.clean_button = QPushButton()
        self.clean_button.setIcon(get_fa_icon("broom", color="#9cdcfe", size=14))
        self.clean_button.setIconSize(QSize(14, 14))
        self.clean_button.setFixedWidth(35) 
        self.clean_button.setToolTip(tr("clean_format"))
        self.clean_button.clicked.connect(lambda: clean_text_format(self.text_editor, self.save_current_todo))
        self.toolbar_layout.addWidget(self.clean_button)

        self.bold_btn = QPushButton("B")
        self.bold_btn.setFixedWidth(35)
        self.bold_btn.setToolTip(tr("bold"))
        self.bold_btn.clicked.connect(self.toggle_bold) 
        self.toolbar_layout.addWidget(self.bold_btn)

        self.copy_btn = QPushButton()
        self.copy_btn.setIcon(get_fa_icon("copy", color="#9cdcfe", size=14))
        self.copy_btn.setIconSize(QSize(14, 14))
        self.copy_btn.setFixedWidth(35)
        self.copy_btn.setToolTip(tr("copy_tasks"))
        self.copy_btn.clicked.connect(self.copy_to_clipboard)
        self.toolbar_layout.addWidget(self.copy_btn)

        self.toolbar_layout.addStretch()

        self.text_editor = TodoTextEditor()
        self.text_editor.textChanged.connect(self.start_save_timer)

        self.right_panel_layout.addLayout(self.title_row_layout)
        self.right_panel_layout.addLayout(self.toolbar_layout)
        self.right_panel_layout.addWidget(self.text_editor)

        self.splitter.addWidget(self.left_panel)
        self.splitter.addWidget(self.right_panel)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 2)

        self.classic_view_layout.addWidget(self.splitter, stretch=1)
        self.view_stack.addWidget(self.classic_view_widget)

        # Tablero Kanban con cards arrastrables estilo Jira/Trello
        self.kanban_board = KanbanBoardWidget(self.main_window, self.project_id)
        self.kanban_board.card_updated.connect(self.on_kanban_updated)
        self.view_stack.addWidget(self.kanban_board)

        self.save_timer = QTimer(self)
        self.save_timer.setInterval(1000)
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self.save_current_todo)

    def _attach_todo_item_widget(self, item, title, checked=False, priority="medium", column=""):
        prio = normalize_priority(priority)
        item.setText("")
        item.setData(Qt.UserRole + 1, title)
        item.setData(Qt.UserRole + 2, bool(checked))
        item.setData(Qt.UserRole + 3, column)
        item.setData(Qt.UserRole + 4, prio)

        row_widget = QWidget()
        row_widget.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(6, 4, 6, 4)
        row_layout.setSpacing(8)

        checkbox = VisibleCheckBox()
        checkbox.setCursor(Qt.PointingHandCursor)
        checkbox.setChecked(bool(checked))
        checkbox.toggled.connect(
            lambda is_checked, target_item=item: self._on_todo_checkbox_toggled(target_item, is_checked)
        )
        row_layout.addWidget(checkbox)

        title_label = QLabel(title)
        title_label.setObjectName("todo_title_label")
        title_label.setStyleSheet("background: transparent;")
        title_label.setMinimumWidth(0)
        title_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        row_layout.addWidget(title_label, stretch=1)

        meta = get_priority_meta(prio)
        prio_icon = QLabel()
        prio_icon.setObjectName("todo_priority_icon")
        prio_icon.setFixedSize(16, 16)
        prio_icon.setAlignment(Qt.AlignCenter)
        prio_icon.setStyleSheet("background: transparent;")
        prio_icon.setPixmap(get_fa_icon(meta["icon"], color=meta["color"], size=12).pixmap(12, 12))
        prio_icon.setToolTip(f"{tr('priority_label', 'Priority:')} {meta['label']}")
        row_layout.addWidget(prio_icon)

        item.setSizeHint(QSize(0, max(30, row_widget.sizeHint().height())))
        self.todo_list_widget.setItemWidget(item, row_widget)

    def _get_item_checkbox(self, item):
        widget = self.todo_list_widget.itemWidget(item)
        if widget is None:
            return None
        return widget.findChild(VisibleCheckBox)

    def _get_item_title(self, item):
        return item.data(Qt.UserRole + 1) or ""

    def _get_checked_items(self, visible_only=True):
        checked = []
        for i in range(self.todo_list_widget.count()):
            item = self.todo_list_widget.item(i)
            if visible_only and item.isHidden():
                continue
            cb = self._get_item_checkbox(item)
            if cb is not None and cb.isChecked():
                checked.append(item)
        return checked

    def _update_selection_controls(self):
        visible_count = 0
        checked_count = 0
        for i in range(self.todo_list_widget.count()):
            item = self.todo_list_widget.item(i)
            if item.isHidden():
                continue
            visible_count += 1
            cb = self._get_item_checkbox(item)
            if cb is not None and cb.isChecked():
                checked_count += 1

        has_selection = checked_count > 0
        self.selection_bar.setVisible(has_selection)

        self.select_all_checkbox.blockSignals(True)
        self.select_all_checkbox.setEnabled(has_selection)
        self.select_all_checkbox.setChecked(visible_count > 0 and checked_count == visible_count)
        self.select_all_checkbox.blockSignals(False)

        self.delete_selected_btn.setEnabled(has_selection)
        self.delete_selected_btn.setIcon(get_fa_icon("trash", color="#e74c3c", size=13))
        self.delete_selected_btn.setText(
            tr("delete_selected_count").format(count=checked_count)
            if has_selection
            else tr("delete_selected")
        )

    def _on_todo_checkbox_toggled(self, item, checked):
        item.setData(Qt.UserRole + 2, bool(checked))
        if self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    def _on_select_all_clicked(self, checked):
        for i in range(self.todo_list_widget.count()):
            item = self.todo_list_widget.item(i)
            if item.isHidden():
                continue
            cb = self._get_item_checkbox(item)
            if cb is not None:
                cb.blockSignals(True)
                cb.setChecked(checked)
                cb.blockSignals(False)
            item.setData(Qt.UserRole + 2, bool(checked))
        if self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    def _on_rows_moved(self, *_args):
        QTimer.singleShot(0, self._rebuild_todo_item_widgets)

    def _rebuild_todo_item_widgets(self):
        for i in range(self.todo_list_widget.count()):
            item = self.todo_list_widget.item(i)
            if self.todo_list_widget.itemWidget(item) is None:
                self._attach_todo_item_widget(
                    item,
                    self._get_item_title(item),
                    bool(item.data(Qt.UserRole + 2)),
                    priority=item.data(Qt.UserRole + 4) or "medium",
                    column=item.data(Qt.UserRole + 3) or "",
                )

    def _update_confirm_label(self):
        if self._confirm_mode == "single":
            self.confirm_label.setText(
                tr("confirm_delete_record").format(key=self._confirm_title_text)
            )
        elif self._confirm_mode == "bulk":
            self.confirm_label.setText(
                tr("confirm_delete_selected_lists").format(count=self._confirm_count)
            )

    def on_delete_selected_clicked(self):
        checked_items = self._get_checked_items(visible_only=True)
        if not checked_items:
            return
        self._todos_to_delete = [
            item.data(Qt.UserRole) for item in checked_items if item.data(Qt.UserRole)
        ]
        if not self._todos_to_delete:
            return
        if len(checked_items) == 1:
            self._confirm_mode = "single"
            self._confirm_title_text = self._get_item_title(checked_items[0])
            self._confirm_count = 1
        else:
            self._confirm_mode = "bulk"
            self._confirm_title_text = ""
            self._confirm_count = len(checked_items)
        self._update_confirm_label()
        self.confirmation_widget.setVisible(True)

    def confirm_deletion(self):
        ids_to_delete = list(self._todos_to_delete)
        if not ids_to_delete and self.current_todo_id:
            ids_to_delete = [self.current_todo_id]

        deleted_count = 0
        single_title = self._confirm_title_text
        if ids_to_delete:
            self.save_timer.stop()
            for tid in ids_to_delete:
                res = self.todos_collection.delete_one({"_id": ObjectId(tid)}) if ObjectId.is_valid(str(tid)) else self.todos_collection.delete_one({"_id": tid})
                if getattr(res, "deleted_count", 0) == 0:
                    self.todos_collection.delete_one({"_id": str(tid)})
            deleted_count = len(ids_to_delete)

            if self.current_todo_id in ids_to_delete:
                self.current_todo_id = None
                self.current_todo_item = None
                self.title_input.blockSignals(True)
                self.text_editor.blockSignals(True)
                self.title_input.clear()
                self.text_editor.clear()
                populate_priority_combo(self.priority_combo, "medium")
                self.title_input.blockSignals(False)
                self.text_editor.blockSignals(False)

            self.load_todos()

        self.cancel_deletion()

        if deleted_count:
            msg = (
                tr("list_deleted_title").format(title=single_title)
                if deleted_count == 1
                else tr("lists_deleted_count").format(count=deleted_count)
            )
            if hasattr(self.main_window, "show_snackbar"):
                self.main_window.show_snackbar(msg, 2500)
            elif hasattr(self.main_window, "statusBar"):
                self.main_window.statusBar().showMessage(msg, 2500)

    def cancel_deletion(self):
        self._todos_to_delete = []
        self._confirm_mode = None
        self._confirm_title_text = ""
        self._confirm_count = 0
        self.confirmation_widget.setVisible(False)

    def load_todos(self):
        self.cancel_deletion()
        self.title_input.blockSignals(True)
        self.text_editor.blockSignals(True)
        self.todo_list_widget.clear()
        
        if hasattr(self, "kanban_board"):
            self.kanban_board.load_columns()
        columns = self.kanban_board.columns if hasattr(self, "kanban_board") and self.kanban_board.columns else []
        default_col = columns[0] if columns else "To Do"

        todos = self.todos_collection.find({"project_id": str(self.project_id)})
        for todo in todos:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, str(todo["_id"]))
            self.todo_list_widget.addItem(item)
            raw_col = todo.get("status") or todo.get("column")
            resolved_col = raw_col if (raw_col and (not columns or raw_col in columns)) else default_col
            self._attach_todo_item_widget(
                item,
                todo.get("title", ""),
                False,
                priority=todo.get("priority", "medium"),
                column=resolved_col,
            )
        
        self.title_input.blockSignals(False)
        self.text_editor.blockSignals(False)

        if (hasattr(self, "search_input") and self.search_input.text()) or self._selected_column_filter is not None:
            self.filter_classic_todos(self.search_input.text())
        else:
            self._update_selection_controls()

        first_visible_row = next(
            (i for i in range(self.todo_list_widget.count()) if not self.todo_list_widget.item(i).isHidden()),
            None,
        )
        if first_visible_row is not None:
            self.title_input.setEnabled(True)
            self.text_editor.setEnabled(True)
            self.priority_combo.setEnabled(True)
            self.todo_list_widget.setCurrentRow(first_visible_row)
            self.select_todo_item(self.todo_list_widget.item(first_visible_row))
        else:
            self.current_todo_id = None
            self.current_todo_item = None
            self.title_input.blockSignals(True)
            self.text_editor.blockSignals(True)
            self.title_input.clear()
            self.text_editor.clear()
            populate_priority_combo(self.priority_combo, "medium")
            self.title_input.blockSignals(False)
            self.text_editor.blockSignals(False)
            self.title_input.setEnabled(False)
            self.text_editor.setEnabled(False)
            self.priority_combo.setEnabled(False)
            self.title_input.setPlaceholderText(tr("no_tasks_placeholder"))

    def top_add_task_clicked(self):
        if self.view_stack.currentIndex() == 1:
            first_col = self.kanban_board.columns[0] if self.kanban_board.columns else "To Do"
            self.kanban_board.add_card_to_column(first_col)
        else:
            self.create_new_todo()

    def create_new_todo(self):
        self.save_current_todo()
        first_col = self.kanban_board.columns[0] if hasattr(self, "kanban_board") and self.kanban_board.columns else "To Do"
        new_todo = {
            "title": tr("default_new_todo_title", "New List"),
            "content": tr("default_new_task", "☐ My first task"),
            "project_id": str(self.project_id),
            "status": first_col,
            "column": first_col,
            "priority": "medium",
        }
        res = self.todos_collection.insert_one(new_todo)
        self.load_todos()
        
        for i in range(self.todo_list_widget.count()):
            if self.todo_list_widget.item(i).data(Qt.UserRole) == str(res.inserted_id):
                self.todo_list_widget.setCurrentRow(i)
                self.select_todo_item(self.todo_list_widget.item(i))
                break

    def select_todo_item(self, item):
        if not item: return
        self.title_input.setEnabled(True)
        self.text_editor.setEnabled(True)
        self.priority_combo.setEnabled(True)
        self.save_current_todo()
        self.current_todo_id = item.data(Qt.UserRole)
        self.current_todo_item = item
        data = self.todos_collection.find_one({"_id": ObjectId(self.current_todo_id)})
        
        if data:
            self.title_input.blockSignals(True)
            self.text_editor.blockSignals(True)
            self.title_input.setText(data.get("title", ""))
            self.text_editor.setMarkdown(data.get("content", ""))
            populate_priority_combo(self.priority_combo, data.get("priority", "medium"))
            self.title_input.blockSignals(False)
            self.text_editor.blockSignals(False)

    def insert_checkbox_at_cursor(self):
        cursor = self.text_editor.textCursor()
        if not cursor.atBlockStart():
            cursor.insertBlock()
        cursor.insertText("☐ ")
        self.text_editor.setFocus()

    def start_save_timer(self):
        if self.current_todo_id:
            self.save_timer.start()

    def _on_priority_changed(self, _index):
        if self.current_todo_id:
            self.save_current_todo()

    def save_current_todo(self, target_item=None):
            if not self.current_todo_id: return
            self.save_timer.stop()
            
            title = self.title_input.text()
            content = self.text_editor.toMarkdown()
            priority = normalize_priority(self.priority_combo.currentData())

            self.todos_collection.update_one(
                {"_id": ObjectId(self.current_todo_id)},
                {"$set": {
                    "title": title, 
                    "content": content,
                    "priority": priority,
                    "project_id": str(self.project_id)
                }}
            )
            
            if hasattr(self.main_window, "show_snackbar"):
                self.main_window.show_snackbar(tr("status_saved"), 2000)
            
            # Siempre usar el item rastreado explícitamente, nunca currentItem()
            item_to_update = self.current_todo_item
            if item_to_update:
                try:
                    item_to_update.setData(Qt.UserRole + 1, title)
                    item_to_update.setData(Qt.UserRole + 4, priority)
                    row_widget = self.todo_list_widget.itemWidget(item_to_update)
                    if row_widget is not None:
                        label = row_widget.findChild(QLabel, "todo_title_label") or row_widget.findChild(QLabel)
                        if label is not None:
                            label.setText(title)
                        prio_icon = row_widget.findChild(QLabel, "todo_priority_icon")
                        if prio_icon is not None:
                            meta = get_priority_meta(priority)
                            prio_icon.setPixmap(get_fa_icon(meta["icon"], color=meta["color"], size=12).pixmap(12, 12))
                            prio_icon.setToolTip(f"{tr('priority_label', 'Priority:')} {meta['label']}")
                except RuntimeError:
                    self.current_todo_item = None

    def update_view_buttons(self, active_idx):
        tokens = get_theme_tokens(self)
        active_style, inactive_style = get_segmented_button_styles(self, pad_h=14)
        if active_idx == 0:
            self.btn_view_list.setIcon(get_fa_icon("list", color=tokens["accent_fg"], size=14))
            self.btn_view_board.setIcon(get_fa_icon("table-columns", color="#9cdcfe", size=14))
            self.btn_view_list.setStyleSheet(active_style)
            self.btn_view_board.setStyleSheet(inactive_style)
            self.add_column_btn.setVisible(False)
            self.add_column_btn.setEnabled(False)
        else:
            self.btn_view_list.setIcon(get_fa_icon("list", color="#9cdcfe", size=14))
            self.btn_view_board.setIcon(get_fa_icon("table-columns", color=tokens["accent_fg"], size=14))
            self.btn_view_list.setStyleSheet(inactive_style)
            self.btn_view_board.setStyleSheet(active_style)
            self.add_column_btn.setVisible(True)
            self.add_column_btn.setEnabled(True)
            self.add_column_btn.setStyleSheet("""
                QPushButton {
                    background-color: rgba(128, 128, 128, 0.12);
                    border: 1px solid rgba(128, 128, 128, 0.25);
                    border-radius: 6px;
                    padding: 4px 12px;
                    font-size: 12px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    background-color: rgba(128, 128, 128, 0.22);
                }
            """)

    def switch_to_list_view(self):
        """Cambia a la vista de lista clásica en 1 solo clic garantizado."""
        if self.view_stack.currentIndex() != 0:
            self.view_stack.setCurrentIndex(0)
            self.update_view_buttons(0)
            self.load_todos()

    def switch_to_board_view(self):
        """Cambia a la vista de tablero Kanban en 1 solo clic garantizado."""
        if self.view_stack.currentIndex() != 1:
            self.cancel_deletion()
            if self.current_todo_id:
                self.save_current_todo()
            self.view_stack.setCurrentIndex(1)
            self.update_view_buttons(1)
            self.kanban_board.refresh_board()
            if self.search_input.text() or self._selected_column_filter is not None:
                self.kanban_board.filter_cards(self.search_input.text(), self._selected_column_filter)

    def toggle_view_mode(self):
        if self.view_stack.currentIndex() == 0:
            self.switch_to_board_view()
        else:
            self.switch_to_list_view()

    def _update_filter_action_ui(self):
        if not hasattr(self, "filter_action"):
            return
        if self._selected_column_filter is None:
            self.filter_action.setIcon(get_fa_icon("filter", color="#9cdcfe", size=14))
            self.filter_action.setToolTip(tr("filter_by_column", "Filter by column"))
        else:
            self.filter_action.setIcon(get_fa_icon("filter", color=get_theme_tokens(self)["accent"], size=14))
            self.filter_action.setToolTip(
                f"{tr('filter_by_column', 'Filter by column')}: {self._selected_column_filter}"
            )

    def _show_column_filter_menu(self):
        if hasattr(self, "kanban_board"):
            self.kanban_board.load_columns()
        columns = list(self.kanban_board.columns) if hasattr(self, "kanban_board") else []

        menu = QMenu(self)
        all_act = menu.addAction(tr("filter_all_columns", "All columns"))
        all_act.setCheckable(True)
        all_act.setChecked(self._selected_column_filter is None)
        all_act.triggered.connect(lambda _chk=False: self._set_column_filter(None))

        if columns:
            menu.addSeparator()
            for col in columns:
                act = menu.addAction(col)
                act.setCheckable(True)
                act.setChecked(self._selected_column_filter == col)
                act.triggered.connect(lambda _chk=False, c=col: self._set_column_filter(c))

        anchor = self.search_input.mapToGlobal(
            QPoint(max(0, self.search_input.width() - menu.sizeHint().width()), self.search_input.height() + 2)
        )
        menu.exec(anchor)

    def _set_column_filter(self, column_name):
        self._selected_column_filter = column_name
        self._update_filter_action_ui()
        self.on_search_changed(self.search_input.text())

    def on_search_changed(self, text):
        """Filtra en tiempo real según la vista activa."""
        if self.view_stack.currentIndex() == 1:
            self.kanban_board.filter_cards(text, self._selected_column_filter)
        else:
            self.filter_classic_todos(text)

    def filter_classic_todos(self, query):
        query = (query or "").strip().lower()
        for i in range(self.todo_list_widget.count()):
            item = self.todo_list_widget.item(i)
            title_matches = (not query) or (query in self._get_item_title(item).lower())
            item_col = item.data(Qt.UserRole + 3) or ""
            col_matches = (self._selected_column_filter is None) or (item_col == self._selected_column_filter)
            matches = title_matches and col_matches
            item.setHidden(not matches)
            if not matches:
                cb = self._get_item_checkbox(item)
                if cb is not None and cb.isChecked():
                    cb.blockSignals(True)
                    cb.setChecked(False)
                    cb.blockSignals(False)
                item.setData(Qt.UserRole + 2, False)
        if self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    def add_column_clicked(self):
        if self.view_stack.currentIndex() != 1:
            self.toggle_view_mode()
        self.kanban_board.prompt_add_column()

    def on_kanban_updated(self):
        # Si el filtro por columna quedó obsoleto tras renombrar/eliminar columna, limpiarlo
        if self._selected_column_filter is not None and hasattr(self, "kanban_board"):
            if self._selected_column_filter not in self.kanban_board.columns:
                self._selected_column_filter = None
                self._update_filter_action_ui()
                self.kanban_board.filter_cards(self.search_input.text(), None)

    def update_project_id(self, new_project_id):
        if self.current_todo_id:
            self.save_current_todo()
        self.project_id = new_project_id
        self.current_todo_id = None
        self._selected_column_filter = None
        self._update_filter_action_ui()
        self.kanban_board.project_id = new_project_id
        self.kanban_board.current_column_filter = None
        if self.view_stack.currentIndex() == 1:
            self.kanban_board.refresh_board()
        else:
            self.load_todos()

    def open_emoji_picker(self):
        dialog = EmojiPicker(self)
        
        if dialog.exec(): 
            if dialog.selected_emoji:
                cursor = self.text_editor.textCursor()
                cursor.insertText(dialog.selected_emoji)
                self.text_editor.setFocus()
    


    def toggle_bold(self):
        cursor = self.text_editor.textCursor()
        
        if not cursor.hasSelection():
            fmt = self.text_editor.currentCharFormat()
            new_weight = QFont.Bold if fmt.fontWeight() != QFont.Bold else QFont.Normal
            fmt.setFontWeight(new_weight)
            self.text_editor.setCurrentCharFormat(fmt)
        else:
            fmt = cursor.charFormat()
            new_fmt = QTextCharFormat()
            new_fmt.setFontWeight(QFont.Bold if fmt.fontWeight() != QFont.Bold else QFont.Normal)
            cursor.mergeCharFormat(new_fmt)
        
        self.text_editor.setFocus()
        self.start_save_timer()

    def copy_to_clipboard(self):
        content = self.text_editor.toPlainText()
        if content:
            QApplication.clipboard().setText(content)
            if hasattr(self.main_window, "show_snackbar"):
                self.main_window.show_snackbar(tr("copied_to_clipboard"), 2500)
            elif hasattr(self.main_window, "statusBar"):
                self.main_window.statusBar().showMessage(tr("copied_to_clipboard"), 2500)
        else:
            if hasattr(self.main_window, "show_snackbar"):
                self.main_window.show_snackbar(tr("nothing_to_copy"), 2500)
            elif hasattr(self.main_window, "statusBar"):
                self.main_window.statusBar().showMessage(tr("nothing_to_copy"), 2500)

    def _refresh_theme_icons(self):
        if hasattr(self, "search_action"):
            self.search_action.setIcon(get_fa_icon("magnifying-glass", color="#9cdcfe", size=14))
        for attr, icon_name in (
            ("top_add_task_btn", "plus"),
            ("add_column_btn", "table-columns"),
            ("checkbox_button", "plus"),
            ("clean_button", "broom"),
            ("copy_btn", "copy"),
        ):
            btn = getattr(self, attr, None)
            if btn is not None:
                btn.setIcon(get_fa_icon(icon_name, color="#9cdcfe", size=14))
        if hasattr(self, "view_stack"):
            self.update_view_buttons(self.view_stack.currentIndex())
        self._update_filter_action_ui()

    def changeEvent(self, event):
        if event.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange, QEvent.StyleChange):
            self._refresh_theme_icons()
        super().changeEvent(event)

    def update_project_name(self, name):
        """Actualiza el encabezado contextual con el nombre del proyecto."""
        self.current_project_name = name or ""
        self.project_header_label.setText(format_project_header(self.current_project_name))

    def retranslate_ui(self):
        if getattr(self, "current_project_name", ""):
            self.project_header_label.setText(format_project_header(self.current_project_name))
        self.select_all_checkbox.setText(tr("select_all"))
        self._update_selection_controls()
        if self.confirmation_widget.isVisible():
            self._update_confirm_label()
        self.confirm_yes_btn.setText(tr("btn_yes_delete"))
        self.confirm_no_btn.setText(tr("btn_cancel"))
        self.checkbox_button.setText(tr("insert_task"))
        self.clean_button.setToolTip(tr("clean_format"))
        self.bold_btn.setToolTip(tr("bold"))
        self.copy_btn.setToolTip(tr("copy_tasks"))
        self.top_add_task_btn.setText(tr("new_list", "New Task"))
        self.search_input.setPlaceholderText(tr("search_tasks_placeholder", "Search tasks..."))
        self._update_filter_action_ui()
        self.priority_label.setText(tr("priority_label", "Priority:"))
        current_prio = self.priority_combo.currentData() or "medium"
        populate_priority_combo(self.priority_combo, current_prio)
        for i in range(self.todo_list_widget.count()):
            item = self.todo_list_widget.item(i)
            row_widget = self.todo_list_widget.itemWidget(item)
            if row_widget is not None:
                prio_icon = row_widget.findChild(QLabel, "todo_priority_icon")
                if prio_icon is not None:
                    meta = get_priority_meta(item.data(Qt.UserRole + 4) or "medium")
                    prio_icon.setToolTip(f"{tr('priority_label', 'Priority:')} {meta['label']}")
        self.add_column_btn.setText(tr("add_column", "Add Column"))
        self.btn_view_list.setText(tr("view_list", "List"))
        self.btn_view_board.setText(tr("view_board", "Board"))
        self.update_view_buttons(self.view_stack.currentIndex())
        if self.todo_list_widget.count() == 0:
            self.title_input.setPlaceholderText(tr("no_tasks_placeholder"))
        else:
            self.title_input.setPlaceholderText(tr("list_title_placeholder"))
        if hasattr(self, "kanban_board") and self.view_stack.currentIndex() == 1:
            self.kanban_board.refresh_board()