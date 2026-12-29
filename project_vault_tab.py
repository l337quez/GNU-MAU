import os
import re
import markdown2
from PySide6.QtCore import QEvent, QSize, Qt, Slot
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from emoji_picker import EmojiPicker
from i18n import tr
from todo_text_editor import TodoTextEditor
from utils import (
    VisibleCheckBox,
    clean_text_format,
    format_project_header,
    get_fa_icon,
    get_theme_tokens,
    is_monochrome_dark_theme,
    is_widget_dark,
)


def read_vault_md_text(path: str, max_bytes: int = 262144) -> str:
    """Read plain UTF-8 Markdown content from a .md vault file."""
    if not path or not os.path.isfile(path):
        return ""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read(max_bytes)
    except OSError:
        return ""


def _sanitize_vault_filename(raw_name: str) -> str:
    """Strip path separators/traversal and enforce .md extension."""
    cleaned = (raw_name or "").replace("\\", "/").strip()
    cleaned = cleaned.split("/")[-1].strip()
    cleaned = re.sub(r"[\x00-\x1f]", "", cleaned)
    if not cleaned or cleaned in (".", ".."):
        return ""
    if not cleaned.lower().endswith(".md"):
        cleaned = f"{cleaned}.md"
    if cleaned in (".md", "..md"):
        return ""
    return cleaned


class NewVaultDocDialog(QDialog):
    """Dialog to create or rename a Markdown document in the Vault with inline validation."""

    def __init__(
        self,
        parent=None,
        vault_dir: str = "",
        *,
        initial_name: str = "",
        title_key: str = "new_vault_doc_title",
        label_key: str = "vault_doc_name_label",
        exclude_filename: str = "",
    ):
        super().__init__(parent)
        self.vault_dir = vault_dir or ""
        self.exclude_filename = exclude_filename or ""
        self._filename = ""

        self.setWindowTitle(tr(title_key))
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.name_label = QLabel(tr(label_key))
        layout.addWidget(self.name_label)

        self.name_input = QLineEdit(initial_name)
        self.name_input.setPlaceholderText(tr("vault_doc_name_placeholder"))
        self.name_input.textChanged.connect(self._clear_error)
        self.name_input.returnPressed.connect(self._on_accept)
        layout.addWidget(self.name_input)

        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #e74c3c; font-weight: 600;")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.cancel_btn = QPushButton(tr("btn_cancel"))
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.setStyleSheet("padding: 6px 14px;")
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.cancel_btn)

        self.save_btn = QPushButton(tr("btn_save"))
        self.save_btn.setIcon(get_fa_icon("floppy-disk", color="#ffffff", size=14))
        self.save_btn.setIconSize(QSize(14, 14))
        self.save_btn.setCursor(Qt.PointingHandCursor)
        self.save_btn.setStyleSheet(
            """
            QPushButton {
                background-color: #4CAF50;
                color: #ffffff;
                font-weight: bold;
                border: none;
                border-radius: 4px;
                padding: 6px 14px;
            }
            QPushButton:hover { background-color: #45a049; }
            """
        )
        self.save_btn.clicked.connect(self._on_accept)
        btn_row.addWidget(self.save_btn)

        layout.addLayout(btn_row)
        self.name_input.setFocus()
        if initial_name:
            self.name_input.selectAll()

    def _clear_error(self):
        if self.error_label.isVisible():
            self.error_label.clear()
            self.error_label.setVisible(False)

    def _show_error(self, message: str):
        self.error_label.setText(message)
        self.error_label.setVisible(True)
        self.name_input.setFocus()

    def _on_accept(self):
        fname = _sanitize_vault_filename(self.name_input.text())
        if not fname:
            self._show_error(tr("vault_doc_name_required"))
            return

        if self.vault_dir and fname != self.exclude_filename:
            target_path = os.path.join(self.vault_dir, fname)
            if os.path.exists(target_path):
                self._show_error(tr("vault_doc_already_exists").format(name=fname))
                return

        self._filename = fname
        self.accept()

    def get_filename(self) -> str:
        return self._filename


class ProjectVaultTab(QWidget):
    """Project-scoped Markdown Vault (.md files only under storage/<project_id>/)."""

    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.setObjectName("ProjectVaultTab")
        self.project_id = None
        self.vault_dir = ""
        self.current_project_name = ""
        self.current_doc_file = None
        self._docs_to_delete: list[tuple[str, str]] = []
        self._confirm_mode = None
        self._confirm_name_text = ""
        self._confirm_count = 0

        self._init_ui()
        self.setEnabled(False)

    def _build_preview_css(self) -> str:
        is_dark = is_widget_dark(self)
        tokens = get_theme_tokens(self)
        text_fg = "#f0f0f0" if is_monochrome_dark_theme(self) else ("#e2e8f0" if is_dark else "#0f172a")
        code_fg = tokens["code_fg"]
        quote_bg = tokens["accent_tint_bg"]
        quote_border = tokens["accent"]
        link_fg = tokens["link_fg"]
        return f"""
        <style>
            body {{
                font-family: 'Segoe UI', sans-serif;
                padding: 18px;
                line-height: 1.6;
                color: {text_fg};
            }}
            h1, h2, h3, h4 {{
                color: {text_fg};
                border-bottom: 1px solid rgba(128, 128, 128, 0.22);
                padding-bottom: 4px;
            }}
            pre {{
                background-color: rgba(128, 128, 128, 0.12);
                border: 1px solid rgba(128, 128, 128, 0.24);
                padding: 10px;
                border-radius: 6px;
                font-family: 'Consolas', 'Monaco', monospace;
                color: {text_fg};
            }}
            code {{
                background-color: rgba(128, 128, 128, 0.12);
                color: {code_fg};
                padding: 2px 5px;
                border-radius: 3px;
                font-family: 'Consolas', 'Monaco', monospace;
            }}
            blockquote {{
                border-left: 4px solid {quote_border};
                margin: 10px 0;
                padding: 8px 16px;
                color: {text_fg};
                background-color: {quote_bg};
            }}
            table {{
                border-collapse: collapse;
                width: 100%;
                margin: 12px 0;
                color: {text_fg};
            }}
            th, td {{
                border: 1px solid rgba(128, 128, 128, 0.3);
                padding: 8px;
                text-align: left;
            }}
            th {{
                background-color: rgba(128, 128, 128, 0.12);
                font-weight: bold;
            }}
            a {{
                color: {link_fg};
                text-decoration: none;
                font-weight: bold;
            }}
        </style>
        """

    def _init_ui(self):
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(15, 15, 15, 15)
        self.main_layout.setSpacing(8)

        # Project contextual header (26px)
        self.project_header_label = QLabel()
        self.project_header_label.setFixedHeight(26)
        self.project_header_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.project_header_label.setStyleSheet("margin: 0px; padding: 0px;")
        self.main_layout.addWidget(self.project_header_label)

        # Top control bar: search + new .md button
        self.top_control_layout = QHBoxLayout()
        self.top_control_layout.setContentsMargins(0, 0, 0, 4)
        self.top_control_layout.setSpacing(10)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("search_vault"))
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setStyleSheet(
            """
            QLineEdit {
                padding: 5px 10px;
                border-radius: 6px;
                font-size: 13px;
            }
            """
        )
        self.search_action = self.search_input.addAction(
            get_fa_icon("magnifying-glass", color="#9cdcfe", size=14),
            QLineEdit.LeadingPosition,
        )
        self.search_input.textChanged.connect(self.filter_docs)
        self.top_control_layout.addWidget(self.search_input, stretch=1)

        self.new_doc_btn = QPushButton(tr("new_vault_doc"))
        self.new_doc_btn.setIcon(get_fa_icon("plus", color="#9cdcfe", size=14))
        self.new_doc_btn.setIconSize(QSize(14, 14))
        self.new_doc_btn.setCursor(Qt.PointingHandCursor)
        self.new_doc_btn.setFixedHeight(30)
        self.new_doc_btn.setStyleSheet(
            """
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
            """
        )
        self.new_doc_btn.clicked.connect(self.create_new_doc)
        self.top_control_layout.addWidget(self.new_doc_btn)

        self.main_layout.addLayout(self.top_control_layout)

        # Inline confirmation banner
        self.confirmation_widget = QWidget()
        self.confirmation_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.confirmation_widget.setVisible(False)
        confirm_layout = QHBoxLayout(self.confirmation_widget)
        confirm_layout.setContentsMargins(0, 4, 0, 4)
        confirm_layout.setSpacing(8)

        self.confirm_label = QLabel("")
        self.confirm_label.setStyleSheet("color: #e74c3c; font-weight: bold;")
        self.confirm_label.setWordWrap(True)
        confirm_layout.addWidget(self.confirm_label)

        self.confirm_yes_btn = QPushButton(tr("btn_yes_delete"))
        self.confirm_yes_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_yes_btn.setStyleSheet(
            "background-color: #e74c3c; color: white; padding: 5px 12px; border: none; border-radius: 4px; font-weight: bold;"
        )
        self.confirm_yes_btn.clicked.connect(self.confirm_deletion)
        confirm_layout.addWidget(self.confirm_yes_btn)

        self.confirm_no_btn = QPushButton(tr("btn_cancel"))
        self.confirm_no_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_no_btn.setStyleSheet("padding: 5px 12px;")
        self.confirm_no_btn.clicked.connect(self.cancel_deletion)
        confirm_layout.addWidget(self.confirm_no_btn)

        confirm_layout.addStretch()
        self.main_layout.addWidget(self.confirmation_widget)

        # Bulk selection bar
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
        self.delete_selected_btn.setStyleSheet(
            """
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
            """
        )
        self.delete_selected_btn.clicked.connect(self.on_delete_selected_clicked)
        selection_layout.addWidget(self.delete_selected_btn)

        self.main_layout.addWidget(self.selection_bar)

        # Vertical splitter: list above, Markdown editor/preview below
        self.explorer_group = QWidget()
        explorer_layout = QVBoxLayout(self.explorer_group)
        explorer_layout.setContentsMargins(0, 0, 0, 0)
        explorer_layout.setSpacing(4)

        self.docs_list_widget = QListWidget()
        self.docs_list_widget.itemClicked.connect(self.open_selected_doc)
        self.docs_list_widget.itemDoubleClicked.connect(self._prompt_rename_doc)
        self.docs_list_widget.installEventFilter(self)
        explorer_layout.addWidget(self.docs_list_widget)

        self.editor_group = QWidget()
        editor_layout = QVBoxLayout(self.editor_group)
        editor_layout.setContentsMargins(0, 6, 0, 0)
        editor_layout.setSpacing(6)

        self.toolbar = QHBoxLayout()
        self.save_btn = QPushButton(tr("btn_save"))
        self.save_btn.setIcon(get_fa_icon("floppy-disk", color="#9cdcfe", size=14))
        self.save_btn.setIconSize(QSize(14, 14))
        self.save_btn.setCursor(Qt.PointingHandCursor)
        self.save_btn.clicked.connect(self.save_current_doc)

        self.mode_btn = QPushButton()
        self.mode_btn.setIcon(get_fa_icon("pen", color="#9cdcfe", size=14))
        self.mode_btn.setIconSize(QSize(14, 14))
        self.mode_btn.setToolTip(tr("vault_edit_tooltip"))
        self.mode_btn.setFixedWidth(35)
        self.mode_btn.setCheckable(True)
        self.mode_btn.setChecked(True)
        self.mode_btn.setCursor(Qt.PointingHandCursor)
        self.mode_btn.toggled.connect(self.toggle_mode)

        self.toolbar.addWidget(self.save_btn)
        self.toolbar.addWidget(self.mode_btn)

        self.emoji_btn = QPushButton("😊")
        self.emoji_btn.setToolTip(tr("vault_emoji_tooltip"))
        self.emoji_btn.clicked.connect(self.open_emoji_picker)

        self.clean_button = QPushButton()
        self.clean_button.setIcon(get_fa_icon("broom", color="#9cdcfe", size=14))
        self.clean_button.setIconSize(QSize(14, 14))
        self.clean_button.setToolTip(tr("clean_format"))
        self.clean_button.clicked.connect(
            lambda: clean_text_format(self.edit_area, self.save_current_doc)
        )

        self.header_btn = QPushButton("H1")
        self.header_btn.setToolTip(tr("vault_header_tooltip"))
        self.header_btn.clicked.connect(lambda: self.insert_md("# ", ""))

        self.bold_btn = QPushButton("B")
        self.bold_btn.setToolTip(tr("bold"))
        self.bold_btn.clicked.connect(lambda: self.insert_md("**", "**"))

        self.italic_btn = QPushButton("I")
        self.italic_btn.setToolTip(tr("vault_italic_tooltip"))
        self.italic_btn.clicked.connect(lambda: self.insert_md("*", "*"))

        self.list_btn = QPushButton("List")
        self.list_btn.setToolTip(tr("vault_list_tooltip"))
        self.list_btn.clicked.connect(lambda: self.insert_md("- ", ""))

        self.link_btn = QPushButton()
        self.link_btn.setIcon(get_fa_icon("link", color="#9cdcfe", size=14))
        self.link_btn.setIconSize(QSize(14, 14))
        self.link_btn.setToolTip(tr("vault_link_tooltip"))
        self.link_btn.clicked.connect(lambda: self.insert_md("[", "](url)"))

        self.quote_btn = QPushButton()
        self.quote_btn.setIcon(get_fa_icon("quote-left", color="#9cdcfe", size=14))
        self.quote_btn.setIconSize(QSize(14, 14))
        self.quote_btn.setToolTip(tr("vault_quote_tooltip"))
        self.quote_btn.clicked.connect(lambda: self.insert_md("> ", ""))

        self.code_btn = QPushButton("<>")
        self.code_btn.setToolTip(tr("vault_code_tooltip"))
        self.code_btn.clicked.connect(lambda: self.insert_md("```\n", "\n```"))

        self.format_btns = [
            self.emoji_btn,
            self.clean_button,
            self.header_btn,
            self.bold_btn,
            self.italic_btn,
            self.list_btn,
            self.link_btn,
            self.quote_btn,
            self.code_btn,
        ]
        for btn in self.format_btns:
            btn.setFixedWidth(40 if btn is self.list_btn else 35)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setEnabled(False)
            self.toolbar.addWidget(btn)

        self.toolbar.addStretch()
        editor_layout.addLayout(self.toolbar)

        self.stack = QStackedWidget()
        self.edit_area = TodoTextEditor()
        self.edit_area.setPlaceholderText(tr("vault_editor_placeholder"))
        self.edit_area.setStyleSheet(
            "font-family: 'Consolas', 'Monaco', monospace; font-size: 14px; padding: 15px;"
        )

        self.view_area = QTextEdit()
        self.view_area.setReadOnly(True)

        self.stack.addWidget(self.edit_area)
        self.stack.addWidget(self.view_area)
        editor_layout.addWidget(self.stack)

        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.addWidget(self.explorer_group)
        self.splitter.addWidget(self.editor_group)
        self.splitter.setSizes([160, 400])
        self.main_layout.addWidget(self.splitter, stretch=1)

    def _notify(self, message: str, duration_ms: int = 2500):
        if hasattr(self.main_window, "show_snackbar"):
            self.main_window.show_snackbar(message, duration_ms)
        elif hasattr(self.main_window, "statusBar") and self.main_window.statusBar():
            self.main_window.statusBar().showMessage(message, duration_ms)

    def set_project_id(self, project_id):
        self.project_id = str(project_id) if project_id else None
        self.docs_list_widget.clear()
        self.edit_area.clear()
        self.view_area.clear()
        self.current_doc_file = None
        self.cancel_deletion()
        for btn in self.format_btns:
            btn.setEnabled(False)
        self._update_selection_controls()

        if self.project_id and self.project_id != "default_project_id":
            self.setEnabled(True)
            self.vault_dir = os.path.join(self.main_window.storage_dir, self.project_id)
            os.makedirs(self.vault_dir, exist_ok=True)
            self.load_docs_from_dir()
            if self.search_input.text():
                self.filter_docs()
        else:
            self.vault_dir = ""
            self.setEnabled(False)

    def update_project_name(self, name):
        self.current_project_name = name or ""
        self.project_header_label.setText(format_project_header(self.current_project_name))

    def _attach_doc_item_widget(self, item: QListWidgetItem, display_name: str, checked: bool = False):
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
            lambda is_checked, target_item=item: self._on_doc_checkbox_toggled(target_item, is_checked)
        )
        row_layout.addWidget(checkbox)

        icon_label = QLabel()
        icon_label.setObjectName("vault_doc_icon_label")
        icon_label.setStyleSheet("background: transparent;")
        icon_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        icon_label.setPixmap(
            get_fa_icon("file-lines", color=get_theme_tokens(self)["icon_accent"], size=14).pixmap(QSize(14, 14))
        )
        row_layout.addWidget(icon_label)

        name_label = QLabel(display_name)
        name_label.setObjectName("vault_doc_name_label")
        name_label.setStyleSheet("background: transparent;")
        name_label.setMinimumWidth(0)
        name_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        row_layout.addWidget(name_label, stretch=1)

        row_widget.name_label = name_label
        item.setSizeHint(QSize(0, max(30, row_widget.sizeHint().height())))
        self.docs_list_widget.setItemWidget(item, row_widget)

    def _get_item_checkbox(self, item: QListWidgetItem):
        widget = self.docs_list_widget.itemWidget(item)
        if widget is None:
            return None
        return widget.findChild(VisibleCheckBox)

    def _get_item_display_name(self, item: QListWidgetItem) -> str:
        name = item.data(Qt.UserRole + 3)
        if name:
            return str(name)
        return item.text() or os.path.basename(str(item.data(Qt.UserRole) or ""))

    def _get_checked_items(self, visible_only: bool = True) -> list[QListWidgetItem]:
        checked = []
        for i in range(self.docs_list_widget.count()):
            item = self.docs_list_widget.item(i)
            if visible_only and item.isHidden():
                continue
            cb = self._get_item_checkbox(item)
            if cb is not None and cb.isChecked():
                checked.append(item)
        return checked

    def _update_selection_controls(self):
        visible_count = 0
        checked_count = 0
        for i in range(self.docs_list_widget.count()):
            item = self.docs_list_widget.item(i)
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

    def _on_doc_checkbox_toggled(self, item: QListWidgetItem, checked: bool):
        item.setData(Qt.UserRole + 4, bool(checked))
        if self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    @Slot(bool)
    def _on_select_all_clicked(self, checked: bool):
        for i in range(self.docs_list_widget.count()):
            item = self.docs_list_widget.item(i)
            if item.isHidden():
                continue
            cb = self._get_item_checkbox(item)
            if cb is not None:
                cb.blockSignals(True)
                cb.setChecked(checked)
                cb.blockSignals(False)
            item.setData(Qt.UserRole + 4, bool(checked))
        if self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    def load_docs_from_dir(self, preserve_checks: bool = True):
        self.cancel_deletion()
        curr = self.docs_list_widget.currentItem()
        selected_path = curr.data(Qt.UserRole) if curr is not None else None

        checked_paths = set()
        if preserve_checks:
            for it in self._get_checked_items(visible_only=False):
                checked_paths.add(it.data(Qt.UserRole))

        self.docs_list_widget.blockSignals(True)
        self.docs_list_widget.clear()

        if self.vault_dir and os.path.isdir(self.vault_dir):
            files = sorted(f for f in os.listdir(self.vault_dir) if f.lower().endswith(".md"))
            for fname in files:
                full_path = os.path.join(self.vault_dir, fname)
                if not os.path.isfile(full_path):
                    continue
                item = QListWidgetItem()
                item.setData(Qt.UserRole, full_path)
                item.setData(Qt.UserRole + 1, "md")
                item.setData(Qt.UserRole + 2, read_vault_md_text(full_path))
                self.docs_list_widget.addItem(item)
                self._attach_doc_item_widget(item, fname, full_path in checked_paths)

        if selected_path is not None:
            for i in range(self.docs_list_widget.count()):
                it = self.docs_list_widget.item(i)
                if it.data(Qt.UserRole) == selected_path:
                    self.docs_list_widget.setCurrentItem(it)
                    break

        self.docs_list_widget.blockSignals(False)

        if self.search_input.text():
            self.filter_docs()
        else:
            self._update_selection_controls()

    def render_markdown(self):
        raw_text = self.edit_area.toPlainText()
        html = markdown2.markdown(raw_text, extras=["fenced-code-blocks", "blockquote", "tables"])
        self.view_area.setHtml(self._build_preview_css() + html)

    @Slot(bool)
    def toggle_mode(self, checked: bool):
        if checked:
            self.mode_btn.setIcon(get_fa_icon("pen", color="#9cdcfe", size=14))
            self.mode_btn.setIconSize(QSize(14, 14))
            self.mode_btn.setToolTip(tr("vault_edit_tooltip"))
            self.render_markdown()
            self.stack.setCurrentIndex(1)
            for btn in self.format_btns:
                btn.setEnabled(False)
        else:
            self.mode_btn.setIcon(get_fa_icon("eye", color="#9cdcfe", size=14))
            self.mode_btn.setIconSize(QSize(14, 14))
            self.mode_btn.setToolTip(tr("vault_preview_tooltip"))
            self.stack.setCurrentIndex(0)
            for btn in self.format_btns:
                btn.setEnabled(bool(self.current_doc_file))
            if self.current_doc_file:
                self.edit_area.setFocus()

    @Slot(QListWidgetItem)
    def open_selected_doc(self, item: QListWidgetItem):
        if not item:
            return
        path = item.data(Qt.UserRole)
        if not path or not os.path.isfile(path):
            return
        self.current_doc_file = path
        content = read_vault_md_text(path)
        self.edit_area.blockSignals(True)
        self.edit_area.setPlainText(content)
        self.edit_area.blockSignals(False)

        self.mode_btn.blockSignals(True)
        self.mode_btn.setChecked(True)
        self.mode_btn.setIcon(get_fa_icon("pen", color="#9cdcfe", size=14))
        self.mode_btn.setToolTip(tr("vault_edit_tooltip"))
        self.mode_btn.blockSignals(False)
        self.render_markdown()
        self.stack.setCurrentIndex(1)
        for btn in self.format_btns:
            btn.setEnabled(False)

    def open_doc_by_path(self, target_path: str) -> bool:
        if not target_path:
            return False
        norm_target = os.path.abspath(target_path)
        if self.search_input.text():
            self.search_input.clear()
        for i in range(self.docs_list_widget.count()):
            it = self.docs_list_widget.item(i)
            it_path = it.data(Qt.UserRole)
            if it_path and os.path.abspath(it_path) == norm_target:
                self.docs_list_widget.setCurrentItem(it)
                self.open_selected_doc(it)
                return True
        return False

    @Slot()
    def save_current_doc(self):
        if not self.current_doc_file:
            return
        content = self.edit_area.toPlainText()
        with open(self.current_doc_file, "w", encoding="utf-8") as fh:
            fh.write(content)

        for i in range(self.docs_list_widget.count()):
            it = self.docs_list_widget.item(i)
            if it.data(Qt.UserRole) == self.current_doc_file:
                it.setData(Qt.UserRole + 2, content)
                break

        if self.mode_btn.isChecked():
            self.render_markdown()
        self._notify(tr("status_saved"), 2000)

    def insert_md(self, prefix: str, suffix: str):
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

    def open_emoji_picker(self):
        if self.stack.currentIndex() != 0:
            return
        dialog = EmojiPicker(self)
        if dialog.exec() and dialog.selected_emoji:
            self.insert_md(dialog.selected_emoji, "")

    @Slot()
    def create_new_doc(self):
        if not self.project_id or not self.vault_dir:
            return
        dialog = NewVaultDocDialog(self, vault_dir=self.vault_dir)
        if dialog.exec() != QDialog.Accepted:
            return
        fname = dialog.get_filename()
        if not fname:
            return
        path = os.path.join(self.vault_dir, fname)
        bare = fname[:-3] if fname.lower().endswith(".md") else fname
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"# {bare}\n\n")
        self.load_docs_from_dir()
        self.open_doc_by_path(path)
        self.mode_btn.setChecked(False)

    @Slot(QListWidgetItem)
    def _prompt_rename_doc(self, item: QListWidgetItem):
        if not item:
            return
        old_path = item.data(Qt.UserRole)
        if not old_path or not os.path.isfile(old_path):
            return
        old_name = self._get_item_display_name(item)
        dialog = NewVaultDocDialog(
            self,
            vault_dir=self.vault_dir,
            initial_name=old_name,
            title_key="rename_vault_doc",
            label_key="vault_doc_name_prompt",
            exclude_filename=old_name,
        )
        if dialog.exec() != QDialog.Accepted:
            return
        new_name = dialog.get_filename()
        if not new_name or new_name == old_name:
            return
        new_path = os.path.join(os.path.dirname(old_path), new_name)
        os.rename(old_path, new_path)

        item.setData(Qt.UserRole, new_path)
        item.setData(Qt.UserRole + 3, new_name)
        if self.current_doc_file == old_path:
            self.current_doc_file = new_path

        row_widget = self.docs_list_widget.itemWidget(item)
        if row_widget is not None:
            name_label = getattr(row_widget, "name_label", None) or row_widget.findChild(
                QLabel, "vault_doc_name_label"
            )
            if name_label is not None:
                name_label.setText(new_name)
        if self.search_input.text():
            self.filter_docs()

    @Slot()
    def filter_docs(self, _text: str = ""):
        query = (self.search_input.text() or "").strip().lower()
        for i in range(self.docs_list_widget.count()):
            item = self.docs_list_widget.item(i)
            title_match = (not query) or (query in self._get_item_display_name(item).lower())
            content_match = (not query) or (query in (item.data(Qt.UserRole + 2) or "").lower())
            matches = title_match or content_match
            item.setHidden(not matches)
            if not matches:
                cb = self._get_item_checkbox(item)
                if cb is not None and cb.isChecked():
                    cb.blockSignals(True)
                    cb.setChecked(False)
                    cb.blockSignals(False)
                item.setData(Qt.UserRole + 4, False)
        if self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    def _update_confirm_label(self):
        if self._confirm_mode == "single":
            self.confirm_label.setText(
                tr("confirm_delete_record").format(key=self._confirm_name_text)
            )
        elif self._confirm_mode == "bulk":
            self.confirm_label.setText(
                tr("confirm_delete_selected_vault_docs").format(count=self._confirm_count)
            )

    def _prompt_delete_items(self, items: list[QListWidgetItem]):
        entries: list[tuple[str, str]] = []
        for item in items:
            if item is None:
                continue
            path = item.data(Qt.UserRole)
            name = self._get_item_display_name(item)
            if path:
                entries.append((str(path), name))
        if not entries:
            return

        self._docs_to_delete = entries
        if len(entries) == 1:
            self._confirm_mode = "single"
            self._confirm_name_text = entries[0][1]
            self._confirm_count = 1
        else:
            self._confirm_mode = "bulk"
            self._confirm_name_text = ""
            self._confirm_count = len(entries)

        self._update_confirm_label()
        self.confirmation_widget.setVisible(True)
        self.confirm_no_btn.setFocus()

    @Slot()
    def on_delete_selected_clicked(self):
        checked_items = self._get_checked_items(visible_only=True)
        if checked_items:
            self._prompt_delete_items(checked_items)

    @Slot()
    def confirm_deletion(self):
        entries = list(self._docs_to_delete)
        single_name = self._confirm_name_text
        deleted_names: list[str] = []

        for path, name in entries:
            if os.path.exists(path):
                os.remove(path)
            deleted_names.append(name or os.path.basename(path))
            if self.current_doc_file == path:
                self.current_doc_file = None
                self.edit_area.clear()
                self.view_area.clear()
                for btn in self.format_btns:
                    btn.setEnabled(False)

        if entries:
            self.load_docs_from_dir(preserve_checks=False)

        self.cancel_deletion()
        self._update_selection_controls()

        if deleted_names:
            msg = (
                tr("vault_doc_deleted_title").format(title=single_name or deleted_names[0])
                if len(deleted_names) == 1
                else tr("vault_docs_deleted_count").format(count=len(deleted_names))
            )
            self._notify(msg, 2500)

    @Slot()
    def cancel_deletion(self):
        self._docs_to_delete = []
        self._confirm_mode = None
        self._confirm_name_text = ""
        self._confirm_count = 0
        self.confirmation_widget.setVisible(False)

    def eventFilter(self, source, event):
        if source is self.docs_list_widget and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Delete:
                checked_items = self._get_checked_items(visible_only=True)
                if checked_items:
                    self._prompt_delete_items(checked_items)
                    return True
                current = self.docs_list_widget.currentItem()
                if current is not None and not current.isHidden():
                    self._prompt_delete_items([current])
                    return True
        return super().eventFilter(source, event)

    def _refresh_theme_icons(self):
        if hasattr(self, "search_action"):
            self.search_action.setIcon(get_fa_icon("magnifying-glass", color="#9cdcfe", size=14))
        for attr, icon_name in (
            ("new_doc_btn", "plus"),
            ("save_btn", "floppy-disk"),
            ("clean_button", "broom"),
            ("link_btn", "link"),
            ("quote_btn", "quote-left"),
        ):
            btn = getattr(self, attr, None)
            if btn is not None:
                btn.setIcon(get_fa_icon(icon_name, color="#9cdcfe", size=14))
        if hasattr(self, "mode_btn"):
            self.mode_btn.setIcon(
                get_fa_icon("pen" if self.mode_btn.isChecked() else "eye", color="#9cdcfe", size=14)
            )
        if hasattr(self, "docs_list_widget"):
            pix = get_fa_icon("file-lines", color=get_theme_tokens(self)["icon_accent"], size=14).pixmap(QSize(14, 14))
            for i in range(self.docs_list_widget.count()):
                row_w = self.docs_list_widget.itemWidget(self.docs_list_widget.item(i))
                if row_w is not None:
                    ic = row_w.findChild(QLabel, "vault_doc_icon_label")
                    if ic is not None:
                        ic.setPixmap(pix)

    def changeEvent(self, event):
        if event.type() in (
            QEvent.PaletteChange,
            QEvent.ApplicationPaletteChange,
            QEvent.StyleChange,
        ):
            self._refresh_theme_icons()
            if self.current_doc_file and self.mode_btn.isChecked():
                self.render_markdown()
        super().changeEvent(event)

    def retranslate_ui(self):
        self.update_project_name(self.current_project_name)
        self.search_input.setPlaceholderText(tr("search_vault"))
        self.new_doc_btn.setText(tr("new_vault_doc"))
        self.select_all_checkbox.setText(tr("select_all"))
        self._update_selection_controls()
        if self.confirmation_widget.isVisible():
            self._update_confirm_label()
        self.confirm_yes_btn.setText(tr("btn_yes_delete"))
        self.confirm_no_btn.setText(tr("btn_cancel"))
        self.save_btn.setText(tr("btn_save"))
        self.mode_btn.setToolTip(
            tr("vault_edit_tooltip") if self.mode_btn.isChecked() else tr("vault_preview_tooltip")
        )
        self.emoji_btn.setToolTip(tr("vault_emoji_tooltip"))
        self.clean_button.setToolTip(tr("clean_format"))
        self.header_btn.setToolTip(tr("vault_header_tooltip"))
        self.bold_btn.setToolTip(tr("bold"))
        self.italic_btn.setToolTip(tr("vault_italic_tooltip"))
        self.list_btn.setToolTip(tr("vault_list_tooltip"))
        self.link_btn.setToolTip(tr("vault_link_tooltip"))
        self.quote_btn.setToolTip(tr("vault_quote_tooltip"))
        self.code_btn.setToolTip(tr("vault_code_tooltip"))
        self.edit_area.setPlaceholderText(tr("vault_editor_placeholder"))
