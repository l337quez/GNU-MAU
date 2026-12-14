from datetime import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QTextEdit, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QSplitter, QInputDialog, QStackedWidget,
    QRadioButton, QDialogButtonBox, QLabel, QDialog, QSizePolicy
)
from PySide6.QtGui import QFont, QTextCursor, QTextCharFormat
from PySide6.QtCore import Qt, Slot, QSize
from bson.objectid import ObjectId

import os
import markdown2
from utils import (
    VisibleCheckBox, clean_text_format, format_project_header,
    get_fa_icon, get_resource_path
)
from i18n import tr
from emoji_picker import EmojiPicker
from todo_text_editor import TodoTextEditor
from notes_cards_view import NotesCardGridWidget


class NewNoteDialog(QDialog):
    def __init__(self, parent=None, default_type=".md"):
        super().__init__(parent)
        self.setWindowTitle(tr("new_note_title", "New Note"))
        self.setFixedWidth(320)
        layout = QVBoxLayout(self)

        self.name_label = QLabel(tr("note_name_label", "Note Name:"))
        layout.addWidget(self.name_label)
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText(tr("note_name_placeholder", "Enter note name..."))
        layout.addWidget(self.name_input)

        self.type_label = QLabel(tr("note_type_label", "Note Type:"))
        layout.addWidget(self.type_label)
        self.md_radio = QRadioButton(tr("note_type_md", "Markdown (.md)"))
        self.txt_radio = QRadioButton(tr("note_type_txt", "Rich Text (.txt)"))
        self.card_radio = QRadioButton(tr("note_type_card", "Quick Note"))

        if default_type == "card":
            self.card_radio.setChecked(True)
        elif default_type == ".txt":
            self.txt_radio.setChecked(True)
        else:
            self.md_radio.setChecked(True)

        layout.addWidget(self.md_radio)
        layout.addWidget(self.txt_radio)
        layout.addWidget(self.card_radio)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, Qt.Horizontal, self)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def get_data(self):
        if self.card_radio.isChecked():
            note_type = "card"
        elif self.txt_radio.isChecked():
            note_type = ".txt"
        else:
            note_type = ".md"
        return self.name_input.text(), note_type


class ProjectNoteTab(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.setObjectName("ProjectNoteTab")
        self.current_note_file = None
        self.current_note_id = None
        self.current_project_name = ""
        self.project_id = None
        self.notes_dir = ""
        self.is_rich_text = False
        self.note_to_delete_path = None
        self.note_to_delete_kind = None
        self.note_to_delete_target = None
        self._notes_to_delete = []
        self._confirm_mode = None
        self._confirm_name_text = ""
        self._confirm_count = 0

        self.preview_css = """
        <style>
            body { 
                font-family: 'Segoe UI', sans-serif; 
                padding: 20px; 
                line-height: 1.6; 
                color: inherit; /* Seguir el color del tema */
            }
            h1, h2, h3 { 
                color: inherit; 
                border-bottom: 1px solid rgba(128, 128, 128, 0.2); 
                padding-bottom: 5px; 
            }
            
            /* Estilos para código - Usamos fondos semi-transparentes para que se adapten */
            pre { 
                background-color: rgba(128, 128, 128, 0.1); 
                border: 1px solid rgba(128, 128, 128, 0.2); 
                padding: 10px; 
                border-radius: 5px; 
                font-family: 'Consolas', monospace; 
                color: inherit;
            }
            code { 
                background-color: rgba(128, 128, 128, 0.1); 
                color: #c7254e; 
                padding: 2px 4px; 
                border-radius: 3px; 
                font-family: 'Consolas', monospace; 
            }
            
            /* Estilo para Citas */
            blockquote { 
                border-left: 5px solid #3498db; 
                margin: 10px 0; 
                padding: 10px 20px; 
                color: inherit; 
                opacity: 0.9;
                background-color: rgba(52, 152, 219, 0.1); 
            }
            
            /* Estilos para Tablas */
            table { border-collapse: collapse; width: 100%; margin: 15px 0; color: inherit; }
            th, td { border: 1px solid rgba(128, 128, 128, 0.3); padding: 8px; text-align: left; }
            th { background-color: rgba(128, 128, 128, 0.1); font-weight: bold; }
            
            /* Estilo para Links */
            a { color: #3498db; text-decoration: none; font-weight: bold; }
            a:hover { text-decoration: underline; }
        </style>
        """

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(15, 15, 15, 15)
        self.main_layout.setSpacing(8)

        # Project contextual header
        self.project_header_label = QLabel()
        self.project_header_label.setFixedHeight(26)
        self.project_header_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.project_header_label.setStyleSheet("margin: 0px; padding: 0px;")
        self.main_layout.addWidget(self.project_header_label)

        # Unified Top Control Bar (Search + New Note + View Switcher)
        self.top_control_layout = QHBoxLayout()
        self.top_control_layout.setContentsMargins(0, 0, 0, 6)
        self.top_control_layout.setSpacing(10)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("search_note", "Search note..."))
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setStyleSheet("""
            QLineEdit {
                padding: 5px 10px;
                border-radius: 6px;
                font-size: 13px;
            }
        """)
        self.search_input.addAction(
            get_fa_icon("magnifying-glass", color="#9cdcfe", size=14),
            QLineEdit.LeadingPosition,
        )
        self.top_control_layout.addWidget(self.search_input, stretch=1)

        self.new_note_btn = QPushButton(tr("new_note", "New note"))
        self.new_note_btn.setIcon(get_fa_icon("plus", color="#9cdcfe", size=14))
        self.new_note_btn.setIconSize(QSize(14, 14))
        self.new_note_btn.setCursor(Qt.PointingHandCursor)
        self.new_note_btn.setFixedHeight(30)
        self.new_note_btn.setStyleSheet("""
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
        self.top_control_layout.addWidget(self.new_note_btn)

        self.btn_view_list = QPushButton(tr("view_list", "List View"))
        self.btn_view_list.setIcon(get_fa_icon("list", color="#ffffff", size=14))
        self.btn_view_list.setIconSize(QSize(14, 14))
        self.btn_view_list.setCursor(Qt.PointingHandCursor)
        self.btn_view_list.setFixedHeight(30)
        self.btn_view_list.clicked.connect(self.switch_to_list_view)

        self.btn_view_cards = QPushButton(tr("view_cards", "Cards View"))
        self.btn_view_cards.setIcon(get_fa_icon("table-cells-large", color="#9cdcfe", size=14))
        self.btn_view_cards.setIconSize(QSize(14, 14))
        self.btn_view_cards.setCursor(Qt.PointingHandCursor)
        self.btn_view_cards.setFixedHeight(30)
        self.btn_view_cards.clicked.connect(self.switch_to_cards_view)

        self.top_control_layout.addWidget(self.btn_view_list)
        self.top_control_layout.addWidget(self.btn_view_cards)
        self.main_layout.addLayout(self.top_control_layout)

        # Stacked View: 0 = Classic List + Editor, 1 = Cards Grid (Mongita)
        self.view_stack = QStackedWidget()
        self.main_layout.addWidget(self.view_stack, stretch=1)

        # --- Index 0: Classic List & Editor Splitter ---
        self.classic_view_widget = QWidget()
        self.classic_view_layout = QVBoxLayout(self.classic_view_widget)
        self.classic_view_layout.setContentsMargins(0, 0, 0, 0)
        self.classic_view_layout.setSpacing(6)

        # Inline Confirmation Widget (horizontal, top of classic view)
        self.delete_confirm_widget = QWidget()
        self.delete_confirm_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.delete_confirm_widget.setVisible(False)
        confirm_layout = QHBoxLayout(self.delete_confirm_widget)
        confirm_layout.setContentsMargins(0, 4, 0, 4)
        confirm_layout.setSpacing(8)

        self.delete_confirm_label = QLabel("")
        self.delete_confirm_label.setStyleSheet("color: #e74c3c; font-weight: bold;")
        confirm_layout.addWidget(self.delete_confirm_label)

        self.confirm_btn = QPushButton(tr("btn_yes_delete", "Yes, Delete"))
        self.confirm_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_btn.setStyleSheet(
            "background-color: #e74c3c; color: white; padding: 5px 12px; border: none; border-radius: 4px; font-weight: bold;"
        )
        self.confirm_btn.clicked.connect(self.perform_delete)
        confirm_layout.addWidget(self.confirm_btn)

        self.cancel_btn = QPushButton(tr("btn_cancel", "Cancel"))
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.setStyleSheet("padding: 5px 12px;")
        self.cancel_btn.clicked.connect(self.cancel_delete)
        confirm_layout.addWidget(self.cancel_btn)

        confirm_layout.addStretch()
        self.classic_view_layout.addWidget(self.delete_confirm_widget)

        # Bulk Selection Bar (hidden until >= 1 visible item is checked)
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

        self.explorer_group = QWidget()
        self.explorer_layout = QVBoxLayout(self.explorer_group)
        self.explorer_layout.setContentsMargins(0, 0, 0, 0)
        self.explorer_layout.setSpacing(6)

        self.notes_list_widget = QListWidget()
        self.notes_list_widget.itemClicked.connect(self.open_selected_note)
        self.notes_list_widget.itemDoubleClicked.connect(self._prompt_rename_note)
        self.explorer_layout.addWidget(self.notes_list_widget)

        self.editor_group = QWidget()
        self.editor_layout = QVBoxLayout(self.editor_group)
        self.editor_layout.setContentsMargins(0, 6, 0, 0)

        self.toolbar = QHBoxLayout()
        self.save_btn = QPushButton(tr("btn_save", "Save"))
        self.save_btn.setIcon(get_fa_icon("floppy-disk", color="#9cdcfe", size=14))
        self.save_btn.setIconSize(QSize(14, 14))
        self.save_btn.clicked.connect(self.save_current_note)

        self.mode_btn = QPushButton()
        self.mode_btn.setIcon(get_fa_icon("pen", color="#9cdcfe", size=14))
        self.mode_btn.setIconSize(QSize(14, 14))
        self.mode_btn.setToolTip("Edit")
        self.mode_btn.setFixedWidth(35)
        self.mode_btn.setCheckable(True)
        self.mode_btn.setChecked(True)
        self.mode_btn.toggled.connect(self.toggle_mode)

        self.toolbar.addWidget(self.save_btn)
        self.toolbar.addWidget(self.mode_btn)

        self.emoji_btn = QPushButton("😊")
        self.emoji_btn.setToolTip("Insert Emoji")
        self.clean_button = QPushButton()
        self.clean_button.setIcon(get_fa_icon("broom", color="#9cdcfe", size=14))
        self.clean_button.setIconSize(QSize(14, 14))
        self.clean_button.setToolTip(tr("clean_format", "Clean Format"))
        self.bold_btn = QPushButton("B")
        self.bold_btn.setToolTip(tr("bold", "Bold"))
        self.italic_btn = QPushButton("I")
        self.italic_btn.setToolTip("Italic")
        self.header_btn = QPushButton("H1")
        self.header_btn.setToolTip("Header")
        self.list_btn = QPushButton("List")
        self.list_btn.setToolTip("Bullet List")
        self.link_btn = QPushButton()
        self.link_btn.setIcon(get_fa_icon("link", color="#9cdcfe", size=14))
        self.link_btn.setIconSize(QSize(14, 14))
        self.link_btn.setToolTip("Insert Link")
        self.quote_btn = QPushButton()
        self.quote_btn.setIcon(get_fa_icon("quote-left", color="#9cdcfe", size=14))
        self.quote_btn.setIconSize(QSize(14, 14))
        self.quote_btn.setToolTip("Blockquote")
        self.code_btn = QPushButton("<>")
        self.code_btn.setToolTip("Code Block")

        self.format_btns = [
            self.emoji_btn, self.clean_button, self.bold_btn, self.italic_btn, self.header_btn,
            self.list_btn, self.link_btn, self.quote_btn, self.code_btn,
        ]

        for btn in self.format_btns:
            btn.setFixedWidth(35)
            if btn == self.list_btn:
                btn.setFixedWidth(40)
            btn.setEnabled(False)

        self.toolbar.addWidget(self.emoji_btn)
        self.toolbar.addWidget(self.clean_button)
        self.toolbar.addWidget(self.header_btn)
        self.toolbar.addWidget(self.bold_btn)
        self.toolbar.addWidget(self.italic_btn)
        self.toolbar.addWidget(self.list_btn)
        self.toolbar.addWidget(self.link_btn)
        self.toolbar.addWidget(self.quote_btn)
        self.toolbar.addWidget(self.code_btn)
        self.toolbar.addStretch()
        self.editor_layout.addLayout(self.toolbar)

        self.stack = QStackedWidget()
        self.edit_area = TodoTextEditor()
        self.edit_area.setPlaceholderText(tr("write_notes_placeholder", "Write your notes here... Use Markdown or formatting buttons!"))
        self.edit_area.setStyleSheet("font-family: 'Consolas', 'Monaco', monospace; font-size: 14px; padding: 15px;")

        self.view_area = QTextEdit()
        self.view_area.setReadOnly(True)

        self.stack.addWidget(self.edit_area)
        self.stack.addWidget(self.view_area)
        self.editor_layout.addWidget(self.stack)

        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.addWidget(self.explorer_group)
        self.splitter.addWidget(self.editor_group)
        self.splitter.setSizes([160, 400])
        self.classic_view_layout.addWidget(self.splitter, stretch=1)
        self.view_stack.addWidget(self.classic_view_widget)

        # --- Index 1: Cards Grid View (Mongita Quick Notes - Option A) ---
        self.cards_view = NotesCardGridWidget(self.main_window, self.project_id)
        self.cards_view.cards_updated.connect(self.on_cards_updated)
        self.view_stack.addWidget(self.cards_view)

        self.update_view_buttons(0)

        # Connections
        self.new_note_btn.clicked.connect(self.create_new_note)
        self.clean_button.clicked.connect(lambda: clean_text_format(self.edit_area, self.save_current_note))
        self.search_input.textChanged.connect(self.on_search_changed)

        self.bold_btn.clicked.connect(self.handle_bold)
        self.italic_btn.clicked.connect(self.handle_italic)
        self.quote_btn.clicked.connect(lambda: self.insert_md("> ", ""))
        self.code_btn.clicked.connect(lambda: self.insert_md("```\n", "\n```"))

        self.header_btn.clicked.connect(self.handle_header)
        self.list_btn.clicked.connect(self.handle_list)
        self.link_btn.clicked.connect(self.handle_link)

        self.emoji_btn.clicked.connect(self.open_emoji_picker)
        self.setEnabled(False)

    def keyPressEvent(self, event):
        """Handle Delete key press to delete checked or selected note in classic list view."""
        if event.key() == Qt.Key_Delete and self.view_stack.currentIndex() == 0 and self.notes_list_widget.hasFocus():
            checked_items = self._get_checked_items(visible_only=True)
            if checked_items:
                self._prompt_delete_items(checked_items)
                return
            current = self.notes_list_widget.currentItem()
            if current is not None:
                self._prompt_delete_items([current])
                return
        super().keyPressEvent(event)

    def update_project_name(self, name):
        """Actualiza el encabezado contextual con el nombre del proyecto."""
        self.current_project_name = name or ""
        self.project_header_label.setText(format_project_header(self.current_project_name))

    def retranslate_ui(self):
        if getattr(self, "current_project_name", ""):
            self.project_header_label.setText(format_project_header(self.current_project_name))
        self.search_input.setPlaceholderText(tr("search_note", "Search note..."))
        self.new_note_btn.setText(tr("new_note", "New note"))
        self.new_note_btn.setIcon(get_fa_icon("plus", color="#9cdcfe", size=14))
        self.new_note_btn.setIconSize(QSize(14, 14))
        self.btn_view_list.setText(tr("view_list", "List View"))
        self.btn_view_cards.setText(tr("view_cards", "Cards View"))
        self.update_view_buttons(self.view_stack.currentIndex())

        self.save_btn.setText(tr("btn_save", "Save"))
        self.save_btn.setIcon(get_fa_icon("floppy-disk", color="#9cdcfe", size=14))
        self.save_btn.setIconSize(QSize(14, 14))
        self.clean_button.setIcon(get_fa_icon("broom", color="#9cdcfe", size=14))
        self.clean_button.setIconSize(QSize(14, 14))
        self.clean_button.setToolTip(tr("clean_format", "Clean Format"))
        self.bold_btn.setToolTip(tr("bold", "Bold"))
        self.link_btn.setIcon(get_fa_icon("link", color="#9cdcfe", size=14))
        self.link_btn.setIconSize(QSize(14, 14))
        self.quote_btn.setIcon(get_fa_icon("quote-left", color="#9cdcfe", size=14))
        self.quote_btn.setIconSize(QSize(14, 14))
        self.select_all_checkbox.setText(tr("select_all"))
        self._update_selection_controls()
        if self.delete_confirm_widget.isVisible():
            self._update_confirm_label()
        self.confirm_btn.setText(tr("btn_yes_delete", "Yes, Delete"))
        self.cancel_btn.setText(tr("btn_cancel", "Cancel"))
        self.edit_area.setPlaceholderText(
            tr("write_notes_placeholder", "Write your notes here... Use Markdown or formatting buttons!")
        )

        if hasattr(self, "cards_view"):
            self.cards_view.retranslate_ui()
        if self.project_id:
            self.load_notes_from_dir()

    def update_view_buttons(self, active_idx):
        active_style = """
            QPushButton {
                background-color: #3b82f6;
                color: #ffffff;
                font-weight: bold;
                border: 1px solid #2563eb;
                border-radius: 6px;
                padding: 4px 14px;
                font-size: 12px;
            }
        """
        inactive_style = """
            QPushButton {
                background-color: rgba(128, 128, 128, 0.12);
                border: 1px solid rgba(128, 128, 128, 0.25);
                border-radius: 6px;
                padding: 4px 14px;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: rgba(128, 128, 128, 0.22);
            }
        """
        if active_idx == 0:
            self.btn_view_list.setIcon(get_fa_icon("list", color="#ffffff", size=14))
            self.btn_view_cards.setIcon(get_fa_icon("table-cells-large", color="#9cdcfe", size=14))
            self.btn_view_list.setStyleSheet(active_style)
            self.btn_view_cards.setStyleSheet(inactive_style)
        else:
            self.btn_view_list.setIcon(get_fa_icon("list", color="#9cdcfe", size=14))
            self.btn_view_cards.setIcon(get_fa_icon("table-cells-large", color="#ffffff", size=14))
            self.btn_view_list.setStyleSheet(inactive_style)
            self.btn_view_cards.setStyleSheet(active_style)

    def switch_to_list_view(self):
        if self.view_stack.currentIndex() != 0:
            self.view_stack.setCurrentIndex(0)
            self.update_view_buttons(0)
            self.load_notes_from_dir()
            if self.search_input.text():
                self.filter_notes(self.search_input.text())

    def switch_to_cards_view(self):
        if self.view_stack.currentIndex() != 1:
            self.cancel_delete()
            if self.current_note_id or self.current_note_file:
                self.save_current_note()
            self.view_stack.setCurrentIndex(1)
            self.update_view_buttons(1)
            self.cards_view.refresh_cards()
            if self.search_input.text():
                self.cards_view.filter_cards(self.search_input.text())

    def on_search_changed(self, text):
        if self.view_stack.currentIndex() == 1:
            self.cards_view.filter_cards(text)
        else:
            self.filter_notes(text)

    def on_cards_updated(self):
        """Keeps the classic list synchronized after edits in Cards View."""
        if self.project_id:
            self.load_notes_from_dir()

    def set_project_id(self, project_id):
        self.project_id = str(project_id) if project_id else None
        self.notes_list_widget.clear()
        self.edit_area.clear()
        self.view_area.clear()
        self.current_note_file = None
        self.current_note_id = None
        self.cancel_delete()
        self._update_selection_controls()

        if self.project_id:
            self.setEnabled(True)
            self.notes_dir = os.path.join(self.main_window.storage_dir, self.project_id)
            if not os.path.exists(self.notes_dir):
                try:
                    os.makedirs(self.notes_dir)
                except OSError:
                    pass
            self.load_notes_from_dir()
            self.cards_view.set_project_id(self.project_id)
            if self.search_input.text():
                self.on_search_changed(self.search_input.text())
        else:
            self.cards_view.set_project_id(None)
            self.setEnabled(False)

    def _attach_note_item_widget(self, item, display_name, icon_name, icon_color, checked=False):
        item.setText("")
        item.setData(Qt.UserRole + 3, display_name)
        item.setData(Qt.UserRole + 4, bool(checked))

        row_widget = QWidget()
        row_widget.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(6, 4, 6, 4)
        row_layout.setSpacing(8)

        checkbox = VisibleCheckBox()
        checkbox.setCursor(Qt.PointingHandCursor)
        checkbox.setChecked(bool(checked))
        checkbox.toggled.connect(
            lambda is_checked, target_item=item: self._on_note_checkbox_toggled(target_item, is_checked)
        )
        row_layout.addWidget(checkbox)

        icon_label = QLabel()
        icon_label.setStyleSheet("background: transparent;")
        icon_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        icon_label.setPixmap(get_fa_icon(icon_name, color=icon_color, size=14).pixmap(QSize(14, 14)))
        row_layout.addWidget(icon_label)

        name_label = QLabel(display_name)
        name_label.setObjectName("note_name_label")
        name_label.setStyleSheet("background: transparent;")
        name_label.setMinimumWidth(0)
        name_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        row_layout.addWidget(name_label, stretch=1)

        row_widget.name_label = name_label
        item.setSizeHint(QSize(0, max(30, row_widget.sizeHint().height())))
        self.notes_list_widget.setItemWidget(item, row_widget)

    def _get_item_checkbox(self, item):
        widget = self.notes_list_widget.itemWidget(item)
        if widget is None:
            return None
        return widget.findChild(VisibleCheckBox)

    def _get_item_display_name(self, item):
        name = item.data(Qt.UserRole + 3)
        if name:
            return str(name)
        return item.text() or os.path.basename(str(item.data(Qt.UserRole) or ""))

    def _get_checked_items(self, visible_only=True):
        checked = []
        for i in range(self.notes_list_widget.count()):
            item = self.notes_list_widget.item(i)
            if visible_only and item.isHidden():
                continue
            cb = self._get_item_checkbox(item)
            if cb is not None and cb.isChecked():
                checked.append(item)
        return checked

    def _update_selection_controls(self):
        visible_count = 0
        checked_count = 0
        for i in range(self.notes_list_widget.count()):
            item = self.notes_list_widget.item(i)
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

    def _on_note_checkbox_toggled(self, item, checked):
        item.setData(Qt.UserRole + 4, bool(checked))
        if self.delete_confirm_widget.isVisible():
            self.cancel_delete()
        self._update_selection_controls()

    def _on_select_all_clicked(self, checked):
        for i in range(self.notes_list_widget.count()):
            item = self.notes_list_widget.item(i)
            if item.isHidden():
                continue
            cb = self._get_item_checkbox(item)
            if cb is not None:
                cb.blockSignals(True)
                cb.setChecked(checked)
                cb.blockSignals(False)
            item.setData(Qt.UserRole + 4, bool(checked))
        if self.delete_confirm_widget.isVisible():
            self.cancel_delete()
        self._update_selection_controls()

    def load_notes_from_dir(self, preserve_checks=True):
        self.cancel_delete()
        selected_kind = None
        selected_target = None
        curr = self.notes_list_widget.currentItem()
        if curr is not None:
            selected_kind = curr.data(Qt.UserRole + 1)
            selected_target = curr.data(Qt.UserRole)

        checked_targets = set()
        if preserve_checks:
            for it in self._get_checked_items(visible_only=False):
                checked_targets.add((it.data(Qt.UserRole + 1), it.data(Qt.UserRole)))

        self.notes_list_widget.blockSignals(True)
        self.notes_list_widget.clear()

        # 1. File-based notes (.md, .txt) on disk
        if self.notes_dir and os.path.exists(self.notes_dir):
            files = sorted(
                f for f in os.listdir(self.notes_dir) if f.endswith(('.md', '.txt'))
            )
            for f in files:
                full_path = os.path.join(self.notes_dir, f)
                item = QListWidgetItem()
                item.setData(Qt.UserRole, full_path)
                item.setData(Qt.UserRole + 1, "file")
                item.setData(Qt.UserRole + 2, "")
                self.notes_list_widget.addItem(item)
                self._attach_note_item_widget(
                    item, f, "file-lines", "#9cdcfe", ("file", full_path) in checked_targets
                )

        # 2. Quick notes (db.notes)
        if self.project_id and hasattr(self.main_window, "db"):
            db_notes = list(self.main_window.db.notes.find({"project_id": str(self.project_id)}))
            db_notes.sort(
                key=lambda d: (
                    bool(d.get("pinned", False)),
                    str(d.get("updated_at") or d.get("created_at") or ""),
                ),
                reverse=True,
            )
            for doc in db_notes:
                note_id = str(doc["_id"])
                title = (doc.get("title") or "").strip() or tr("note_untitled", "Untitled Note")
                accent = (doc.get("color") or "").strip() or ("#3b82f6" if doc.get("pinned") else "#9cdcfe")
                item = QListWidgetItem()
                item.setData(Qt.UserRole, note_id)
                item.setData(Qt.UserRole + 1, "card")
                item.setData(Qt.UserRole + 2, doc.get("content", ""))
                self.notes_list_widget.addItem(item)
                self._attach_note_item_widget(
                    item, title, "note-sticky", accent, ("card", note_id) in checked_targets
                )

        if selected_target is not None:
            for i in range(self.notes_list_widget.count()):
                it = self.notes_list_widget.item(i)
                if it.data(Qt.UserRole + 1) == selected_kind and it.data(Qt.UserRole) == selected_target:
                    self.notes_list_widget.setCurrentItem(it)
                    break

        self.notes_list_widget.blockSignals(False)

        if self.search_input.text():
            self.filter_notes(self.search_input.text())
        else:
            self._update_selection_controls()

    def render_markdown(self):
        raw_text = self.edit_area.toPlainText()
        html = markdown2.markdown(raw_text, extras=["fenced-code-blocks", "blockquote", "tables"])
        self.view_area.setHtml(self.preview_css + html)

    @Slot(bool)
    def toggle_mode(self, checked):
        if self.is_rich_text:
            # En modo Rich Text (.txt), no hay preview, siempre es edición visual
            self.mode_btn.setChecked(False)
            self.stack.setCurrentIndex(0)
            return

        if checked:
            self.mode_btn.setIcon(get_fa_icon("pen", color="#9cdcfe", size=14))
            self.mode_btn.setIconSize(QSize(14, 14))
            self.mode_btn.setToolTip("Edit")
            self.mode_btn.setFixedWidth(35)

            self.render_markdown()
            self.stack.setCurrentIndex(1)
            for btn in self.format_btns:
                btn.setEnabled(False)
        else:
            self.mode_btn.setIcon(get_fa_icon("eye", color="#9cdcfe", size=14))
            self.mode_btn.setIconSize(QSize(14, 14))
            self.mode_btn.setToolTip("Preview")
            self.mode_btn.setFixedWidth(35)
            self.stack.setCurrentIndex(0)
            for btn in self.format_btns:
                btn.setEnabled(True)
            self.edit_area.setFocus()

    def _find_db_note(self, note_id: str):
        notes_col = self.main_window.db.notes
        try:
            oid = ObjectId(note_id) if ObjectId.is_valid(str(note_id)) else note_id
            doc = notes_col.find_one({"_id": oid})
            if doc:
                return doc
        except Exception:
            pass
        return notes_col.find_one({"_id": str(note_id)})

    @Slot()
    def open_selected_note(self, item):
        if not item:
            return
        note_kind = item.data(Qt.UserRole + 1) or "file"

        if note_kind == "card":
            note_id = item.data(Qt.UserRole)
            doc = self._find_db_note(note_id)
            if not doc:
                return
            self.current_note_file = None
            self.current_note_id = str(doc["_id"])
            self.is_rich_text = False
            content = doc.get("content", "")

            self.edit_area.blockSignals(True)
            self.edit_area.setPlainText(content)
            self.mode_btn.setVisible(True)
            self.mode_btn.setChecked(True)
            self.render_markdown()
            self.stack.setCurrentIndex(1)
            for btn in self.format_btns:
                btn.setEnabled(False)
            self.edit_area.blockSignals(False)
            return

        self.current_note_id = None
        self.current_note_file = item.data(Qt.UserRole)
        if self.current_note_file and os.path.exists(self.current_note_file):
            self.is_rich_text = self.current_note_file.endswith(".txt")
            try:
                with open(self.current_note_file, 'r', encoding='utf-8') as f:
                    content = f.read()

                    self.edit_area.blockSignals(True)
                    if self.is_rich_text:
                        self.edit_area.setHtml(content)
                        self.mode_btn.setVisible(False)
                        self.stack.setCurrentIndex(0)
                        for btn in self.format_btns:
                            btn.setEnabled(True)
                    else:
                        self.edit_area.setPlainText(content)
                        self.mode_btn.setVisible(True)
                        self.mode_btn.setChecked(True)
                        self.render_markdown()
                        self.stack.setCurrentIndex(1)
                        for btn in self.format_btns:
                            btn.setEnabled(False)
                    self.edit_area.blockSignals(False)
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Could not open note: {e}")

    @Slot()
    def save_current_note(self):
        if self.current_note_id:
            content = self.edit_area.toPlainText()
            now = datetime.now().isoformat(timespec="seconds")
            notes_col = self.main_window.db.notes
            updates = {"content": content, "updated_at": now}
            try:
                oid = ObjectId(self.current_note_id) if ObjectId.is_valid(str(self.current_note_id)) else self.current_note_id
                res = notes_col.update_one({"_id": oid}, {"$set": updates})
                if getattr(res, "matched_count", 0) == 0:
                    notes_col.update_one({"_id": str(self.current_note_id)}, {"$set": updates})
            except Exception:
                notes_col.update_one({"_id": str(self.current_note_id)}, {"$set": updates})

            if self.mode_btn.isChecked():
                self.render_markdown()

            for i in range(self.notes_list_widget.count()):
                it = self.notes_list_widget.item(i)
                if it.data(Qt.UserRole + 1) == "card" and it.data(Qt.UserRole) == self.current_note_id:
                    it.setData(Qt.UserRole + 2, content)
                    break

            self.cards_view.refresh_cards()
            if hasattr(self.main_window, "show_snackbar"):
                self.main_window.show_snackbar(tr("status_saved"), 2000)
            return

        if self.current_note_file:
            try:
                if self.is_rich_text:
                    # Para persistencia perfecta en Rich Text, usamos HTML
                    content = self.edit_area.toHtml()
                else:
                    content = self.edit_area.toPlainText()

                with open(self.current_note_file, 'w', encoding='utf-8') as f:
                    f.write(content)

                if not self.is_rich_text and self.mode_btn.isChecked():
                    self.render_markdown()
                if hasattr(self.main_window, "show_snackbar"):
                    self.main_window.show_snackbar(tr("status_saved"), 2000)
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Could not save: {e}")

    def insert_md(self, prefix, suffix):
        if self.stack.currentIndex() != 0:
            return
        cursor = self.edit_area.textCursor()
        if cursor.hasSelection():
            text = cursor.selectedText()
            cursor.insertText(f"{prefix}{text}{suffix}")
        else:
            cursor.insertText(f"{prefix}{suffix}")
            if suffix:
                cursor.movePosition(QTextCursor.Left, QTextCursor.MoveAnchor, len(suffix))
        self.edit_area.setFocus()

    @Slot()
    def create_new_note(self):
        if not self.project_id:
            return

        if self.view_stack.currentIndex() == 1:
            self.cards_view.open_new_card_dialog()
            return

        dialog = NewNoteDialog(self)
        if dialog.exec():
            name, note_type = dialog.get_data()
            name = name.strip()

            if note_type == "card":
                title = name or tr("note_untitled", "Untitled Note")
                now = datetime.now().isoformat(timespec="seconds")
                doc = {
                    "project_id": str(self.project_id),
                    "title": title,
                    "content": "",
                    "note_type": "card",
                    "pinned": False,
                    "color": "",
                    "created_at": now,
                    "updated_at": now,
                }
                res = self.main_window.db.notes.insert_one(doc)
                new_id = str(res.inserted_id)
                self.load_notes_from_dir()
                self.cards_view.refresh_cards()
                for i in range(self.notes_list_widget.count()):
                    item = self.notes_list_widget.item(i)
                    if item.data(Qt.UserRole + 1) == "card" and item.data(Qt.UserRole) == new_id:
                        self.notes_list_widget.setCurrentItem(item)
                        self.open_selected_note(item)
                        self.mode_btn.setChecked(False)
                        break
                return

            if name:
                ext = note_type
                if not name.lower().endswith(ext):
                    name += ext
                is_rich = ext == ".txt"
                path = os.path.join(self.notes_dir, name)
                try:
                    with open(path, 'w', encoding='utf-8') as f:
                        if is_rich:
                            # Contenido inicial en HTML para notas Rich
                            f.write("<html><body><p>My rich note content...</p></body></html>")
                        else:
                            f.write(f"# {name.replace('.md', '').replace('.txt', '')}\n\nWrite here...")
                    self.load_notes_from_dir()
                    for i in range(self.notes_list_widget.count()):
                        item = self.notes_list_widget.item(i)
                        if item.data(Qt.UserRole + 1) == "file" and item.data(Qt.UserRole) == path:
                            self.notes_list_widget.setCurrentItem(item)
                            self.open_selected_note(item)
                            break
                except Exception as e:
                    QMessageBox.critical(self, "Error", str(e))

    def handle_bold(self):
        if self.is_rich_text:
            cursor = self.edit_area.textCursor()
            fmt = cursor.charFormat()
            new_fmt = QTextCharFormat()
            new_fmt.setFontWeight(QFont.Bold if fmt.fontWeight() != QFont.Bold else QFont.Normal)
            cursor.mergeCharFormat(new_fmt)
            self.edit_area.setFocus()
        else:
            self.insert_md("**", "**")

    def handle_italic(self):
        if self.is_rich_text:
            cursor = self.edit_area.textCursor()
            fmt = cursor.charFormat()
            new_fmt = QTextCharFormat()
            new_fmt.setFontItalic(not fmt.fontItalic())
            cursor.mergeCharFormat(new_fmt)
            self.edit_area.setFocus()
        else:
            self.insert_md("*", "*")

    def handle_list(self):
        if self.is_rich_text:
            # Para Rich Text, usamos la lógica de checkboxes de TodoTextEditor
            self.edit_area.add_checkboxes_to_selected_text()
        else:
            self.insert_md("- ", "")

    def handle_header(self):
        if self.is_rich_text:
            cursor = self.edit_area.textCursor()
            char_fmt = cursor.charFormat()
            char_fmt.setFontPointSize(18 if char_fmt.fontPointSize() != 18 else 12)
            char_fmt.setFontWeight(QFont.Bold if char_fmt.fontPointSize() == 18 else QFont.Normal)
            cursor.setCharFormat(char_fmt)
            self.edit_area.setFocus()
        else:
            self.insert_md("# ", "")

    def handle_link(self):
        if self.is_rich_text:
            url, ok = QInputDialog.getText(self, "Insert Link", "URL:")
            if ok and url:
                cursor = self.edit_area.textCursor()
                text = cursor.selectedText() or "link"
                cursor.insertHtml(f'<a href="{url}">{text}</a>')
                self.edit_area.setFocus()
        else:
            self.insert_md("[", "](url)")

    def filter_notes(self, text):
        query = (text or "").strip().lower()
        for i in range(self.notes_list_widget.count()):
            item = self.notes_list_widget.item(i)
            title_match = query in self._get_item_display_name(item).lower()
            content_match = query in (item.data(Qt.UserRole + 2) or "").lower()
            matches = title_match or content_match
            item.setHidden(not matches)
            if not matches:
                cb = self._get_item_checkbox(item)
                if cb is not None and cb.isChecked():
                    cb.blockSignals(True)
                    cb.setChecked(False)
                    cb.blockSignals(False)
                item.setData(Qt.UserRole + 4, False)
        if self.delete_confirm_widget.isVisible():
            self.cancel_delete()
        self._update_selection_controls()

    def open_emoji_picker(self):
        # Solo funciona si estamos en modo edición
        if self.stack.currentIndex() != 0:
            return

        dialog = EmojiPicker(self)
        if dialog.exec():
            if dialog.selected_emoji:
                self.insert_md(dialog.selected_emoji, "")

    def _update_confirm_label(self):
        if self._confirm_mode == "single":
            self.delete_confirm_label.setText(
                tr("confirm_delete_record").format(key=self._confirm_name_text)
            )
        elif self._confirm_mode == "bulk":
            self.delete_confirm_label.setText(
                tr("confirm_delete_selected_notes").format(count=self._confirm_count)
            )

    def _prompt_delete_items(self, items):
        entries = []
        for item in items:
            if item is None:
                continue
            target = item.data(Qt.UserRole)
            kind = item.data(Qt.UserRole + 1) or "file"
            name = self._get_item_display_name(item)
            if target:
                entries.append((kind, target, name))
        if not entries:
            return

        self._notes_to_delete = entries
        if len(entries) == 1:
            self._confirm_mode = "single"
            self._confirm_name_text = entries[0][2]
            self._confirm_count = 1
            self.note_to_delete_kind = entries[0][0]
            self.note_to_delete_target = entries[0][1]
            self.note_to_delete_path = entries[0][1] if entries[0][0] == "file" else None
        else:
            self._confirm_mode = "bulk"
            self._confirm_name_text = ""
            self._confirm_count = len(entries)
            self.note_to_delete_kind = None
            self.note_to_delete_target = None
            self.note_to_delete_path = None

        self._update_confirm_label()
        self.delete_confirm_widget.setVisible(True)
        self.cancel_btn.setFocus()

    @Slot()
    def on_delete_selected_clicked(self):
        checked_items = self._get_checked_items(visible_only=True)
        if not checked_items:
            return
        self._prompt_delete_items(checked_items)

    @Slot()
    def delete_selected_note(self):
        """Show inline confirmation for deleting the currently selected note."""
        current_item = self.notes_list_widget.currentItem()
        if not current_item:
            return
        self._prompt_delete_items([current_item])

    @Slot()
    def perform_delete(self):
        entries = list(self._notes_to_delete)
        if not entries and self.note_to_delete_target:
            entries = [(self.note_to_delete_kind or "file", self.note_to_delete_target, self._confirm_name_text)]

        single_name = self._confirm_name_text
        deleted_names = []
        deleted_card = False

        if entries:
            notes_col = self.main_window.db.notes if hasattr(self.main_window, "db") else None
            try:
                for kind, target, name in entries:
                    if kind == "card":
                        if notes_col is not None:
                            res = (
                                notes_col.delete_one({"_id": ObjectId(target)})
                                if ObjectId.is_valid(str(target))
                                else notes_col.delete_one({"_id": target})
                            )
                            if getattr(res, "deleted_count", 0) == 0:
                                notes_col.delete_one({"_id": str(target)})
                        deleted_card = True
                        deleted_names.append(name)
                        if self.current_note_id == target:
                            self.current_note_id = None
                            self.is_rich_text = False
                            self.edit_area.clear()
                            self.view_area.clear()
                            for btn in self.format_btns:
                                btn.setEnabled(False)
                    else:
                        if os.path.exists(target):
                            os.remove(target)
                        deleted_names.append(name or os.path.basename(target))
                        if self.current_note_file == target:
                            self.current_note_file = None
                            self.is_rich_text = False
                            self.edit_area.clear()
                            self.view_area.clear()
                            for btn in self.format_btns:
                                btn.setEnabled(False)
            except Exception as e:
                self.delete_confirm_label.setText(f"Error: Could not delete note: {str(e)}")
                return

            self.load_notes_from_dir(preserve_checks=False)
            if deleted_card and hasattr(self, "cards_view"):
                self.cards_view.refresh_cards()

        self.cancel_delete()
        self._update_selection_controls()

        deleted_count = len(deleted_names)
        if deleted_count:
            name_for_msg = single_name or deleted_names[0]
            msg = (
                tr("note_deleted_title").format(title=name_for_msg)
                if deleted_count == 1
                else tr("notes_deleted_count").format(count=deleted_count)
            )
            if hasattr(self.main_window, "show_snackbar"):
                self.main_window.show_snackbar(msg, 2500)
            elif hasattr(self.main_window, "statusBar"):
                self.main_window.statusBar().showMessage(msg, 2500)

    @Slot()
    def cancel_delete(self):
        self.note_to_delete_path = None
        self.note_to_delete_kind = None
        self.note_to_delete_target = None
        self._notes_to_delete = []
        self._confirm_mode = None
        self._confirm_name_text = ""
        self._confirm_count = 0
        self.delete_confirm_widget.hide()

    @Slot(QListWidgetItem)
    def _prompt_rename_note(self, item):
        if not item:
            return
        note_kind = item.data(Qt.UserRole + 1) or "file"
        old_display = self._get_item_display_name(item)

        new_name, ok = QInputDialog.getText(
            self,
            tr("rename_note", "Rename Note"),
            tr("note_name_prompt", "New note name:"),
            QLineEdit.Normal,
            old_display,
        )
        if not ok:
            return
        new_name = (new_name or "").strip()
        if not new_name:
            return

        if note_kind == "card":
            note_id = item.data(Qt.UserRole)
            if new_name == old_display:
                return
            now = datetime.now().isoformat(timespec="seconds")
            notes_col = self.main_window.db.notes
            try:
                oid = ObjectId(note_id) if ObjectId.is_valid(str(note_id)) else note_id
                res = notes_col.update_one({"_id": oid}, {"$set": {"title": new_name, "updated_at": now}})
                if getattr(res, "matched_count", 0) == 0:
                    notes_col.update_one({"_id": str(note_id)}, {"$set": {"title": new_name, "updated_at": now}})
            except Exception:
                notes_col.update_one({"_id": str(note_id)}, {"$set": {"title": new_name, "updated_at": now}})

            item.setData(Qt.UserRole + 3, new_name)
            row_widget = self.notes_list_widget.itemWidget(item)
            if row_widget is not None:
                name_label = getattr(row_widget, "name_label", None) or row_widget.findChild(QLabel, "note_name_label")
                if name_label is not None:
                    name_label.setText(new_name)
            if hasattr(self, "cards_view"):
                self.cards_view.refresh_cards()
            if self.search_input.text():
                self.filter_notes(self.search_input.text())
            return

        old_path = item.data(Qt.UserRole)
        if not old_path or not os.path.exists(old_path):
            return

        old_ext = os.path.splitext(old_path)[1]
        if old_ext and not new_name.lower().endswith((".md", ".txt")):
            new_name += old_ext

        old_dir = os.path.dirname(old_path)
        new_path = os.path.join(old_dir, new_name)
        if new_path == old_path:
            return

        if os.path.exists(new_path):
            QMessageBox.warning(
                self,
                tr("rename_note", "Rename Note"),
                tr("note_already_exists", "Note '{name}' already exists.").format(name=new_name),
            )
            return

        try:
            os.rename(old_path, new_path)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not rename note: {e}")
            return

        item.setData(Qt.UserRole, new_path)
        item.setData(Qt.UserRole + 3, new_name)
        if self.current_note_file == old_path:
            self.current_note_file = new_path

        row_widget = self.notes_list_widget.itemWidget(item)
        if row_widget is not None:
            name_label = getattr(row_widget, "name_label", None) or row_widget.findChild(QLabel, "note_name_label")
            if name_label is not None:
                name_label.setText(new_name)
        if self.search_input.text():
            self.filter_notes(self.search_input.text())
