from PySide6.QtCore import QEvent, QSize, Qt, Slot
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from i18n import tr
from notes_cards_view import NotesCardGridWidget
from utils import format_project_header, get_fa_icon


class ProjectNoteTab(QWidget):
    """Project-scoped Quick Notes tab powered exclusively by Mongita cards (db.notes)."""

    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.setObjectName("ProjectNoteTab")
        self.project_id = None
        self.current_project_name = ""

        self._init_ui()
        self.setEnabled(False)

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

        # Top Control Bar (Search + New Note)
        self.top_control_layout = QHBoxLayout()
        self.top_control_layout.setContentsMargins(0, 0, 0, 6)
        self.top_control_layout.setSpacing(10)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("search_note", "Search note..."))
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
        self.top_control_layout.addWidget(self.search_input, stretch=1)

        self.new_note_btn = QPushButton(tr("new_note", "New note"))
        self.new_note_btn.setIcon(get_fa_icon("plus", color="#9cdcfe", size=14))
        self.new_note_btn.setIconSize(QSize(14, 14))
        self.new_note_btn.setCursor(Qt.PointingHandCursor)
        self.new_note_btn.setFixedHeight(30)
        self.new_note_btn.setStyleSheet(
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
        self.top_control_layout.addWidget(self.new_note_btn)
        self.main_layout.addLayout(self.top_control_layout)

        # Quick Notes Cards Grid (Mongita db.notes)
        self.cards_view = NotesCardGridWidget(self.main_window, self.project_id, parent=self)
        self.main_layout.addWidget(self.cards_view, stretch=1)

        self.search_input.textChanged.connect(self.cards_view.filter_cards)
        self.new_note_btn.clicked.connect(self.create_new_note)

    def set_project_id(self, project_id):
        self.project_id = str(project_id) if project_id else None
        if self.project_id and self.project_id != "default_project_id":
            self.setEnabled(True)
            self.cards_view.set_project_id(self.project_id)
            if self.search_input.text():
                self.cards_view.filter_cards(self.search_input.text())
        else:
            self.cards_view.set_project_id(None)
            self.setEnabled(False)

    def update_project_name(self, name):
        """Actualiza el encabezado contextual con el nombre del proyecto."""
        self.current_project_name = name or ""
        self.project_header_label.setText(format_project_header(self.current_project_name))

    @Slot()
    def refresh_notes(self):
        self.cards_view.refresh_cards()
        if self.search_input.text():
            self.cards_view.filter_cards(self.search_input.text())

    @Slot()
    def create_new_note(self):
        if not self.project_id or self.project_id == "default_project_id":
            return
        self.cards_view.open_new_card_dialog()

    def focus_note_by_id(self, note_id: str, open_editor: bool = True) -> bool:
        found = self.cards_view.focus_card_by_id(note_id, open_editor=open_editor)
        if not self.cards_view._current_query and self.search_input.text():
            self.search_input.blockSignals(True)
            self.search_input.clear()
            self.search_input.blockSignals(False)
        return found

    def changeEvent(self, event):
        if event.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange, QEvent.StyleChange):
            if hasattr(self, "search_action"):
                self.search_action.setIcon(get_fa_icon("magnifying-glass", color="#9cdcfe", size=14))
            if hasattr(self, "new_note_btn"):
                self.new_note_btn.setIcon(get_fa_icon("plus", color="#9cdcfe", size=14))
            if hasattr(self, "cards_view") and hasattr(self.cards_view, "refresh_theme_styles"):
                self.cards_view.refresh_theme_styles()
        super().changeEvent(event)

    def retranslate_ui(self):
        self.update_project_name(self.current_project_name)
        self.search_input.setPlaceholderText(tr("search_note", "Search note..."))
        self.new_note_btn.setText(tr("new_note", "New note"))
        self.new_note_btn.setIcon(get_fa_icon("plus", color="#9cdcfe", size=14))
        self.new_note_btn.setIconSize(QSize(14, 14))
        self.cards_view.retranslate_ui()
