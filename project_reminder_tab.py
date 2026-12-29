import calendar
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta
from bson.objectid import ObjectId
from PySide6.QtCore import (
    QDate,
    QEvent,
    QObject,
    QRect,
    QSize,
    SLOT,
    Qt,
    QTime,
    QTimer,
    QDateTime,
    Slot,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from i18n import tr
from utils import (
    VisibleCheckBox,
    create_table_action_button,
    create_table_actions_container,
    format_project_header,
    get_fa_icon,
    get_resource_path,
    is_linux,
    is_widget_dark,
    refresh_table_action_buttons,
)

RECURRENCE_KEYS = ("none", "daily", "weekly", "monthly")
FILTER_KEYS = ("all", "pending", "overdue", "completed")


def parse_due_iso(value) -> datetime | None:
    """Parse an ISO due timestamp string (or datetime) into naive local datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone().replace(tzinfo=None)
        return value
    raw = str(value).strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is not None:
            dt = dt.astimezone().replace(tzinfo=None)
        return dt
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return None


def format_due_iso(dt: datetime) -> str:
    """Format a datetime into canonical ISO minute precision."""
    return dt.strftime("%Y-%m-%dT%H:%M")


def format_due_display(value) -> str:
    """Format a due date string or datetime for UI display."""
    dt = parse_due_iso(value)
    if dt is None:
        return str(value or "")
    return dt.strftime("%Y-%m-%d %H:%M")


def _add_recurrence_step(base: datetime, recurrence: str, steps: int) -> datetime:
    if recurrence == "daily":
        return base + timedelta(days=steps)
    if recurrence == "weekly":
        return base + timedelta(weeks=steps)
    if recurrence == "monthly":
        total_months = (base.month - 1) + steps
        year = base.year + total_months // 12
        month = (total_months % 12) + 1
        max_day = calendar.monthrange(year, month)[1]
        day = min(base.day, max_day)
        return base.replace(year=year, month=month, day=day)
    return base


def advance_due_datetime(dt, recurrence: str, reference: datetime | None = None) -> datetime:
    """Advance due datetime by recurrence period, clamping month-end and skipping past <= reference."""
    parsed = parse_due_iso(dt)
    if parsed is None:
        parsed = reference or datetime.now()
    if recurrence not in ("daily", "weekly", "monthly"):
        return parsed
    ref = reference if reference is not None else datetime.now()
    step = 0
    candidate = parsed
    while True:
        step += 1
        candidate = _add_recurrence_step(parsed, recurrence, step)
        if candidate > ref:
            return candidate


def compute_snooze_datetime(due_value, minutes: int, reference: datetime | None = None) -> datetime:
    """Compute next due datetime when snoozing from max(due, now)."""
    ref = reference if reference is not None else datetime.now()
    parsed = parse_due_iso(due_value)
    base = max(parsed, ref) if parsed is not None else ref
    return base + timedelta(minutes=minutes)


def compute_reminder_status(doc: dict, now: datetime | None = None) -> str:
    """Return 'completed', 'overdue', or 'pending' for a reminder document."""
    if doc.get("completed"):
        return "completed"
    ref = now if now is not None else datetime.now()
    due_dt = parse_due_iso(doc.get("due_at"))
    if due_dt is not None and due_dt <= ref:
        return "overdue"
    return "pending"


def _default_due_datetime(now: datetime | None = None) -> datetime:
    base = (now if now is not None else datetime.now()) + timedelta(hours=1)
    rounded_min = ((base.minute + 4) // 5) * 5
    delta_min = rounded_min - base.minute
    return (base + timedelta(minutes=delta_min)).replace(second=0, microsecond=0)


class _ReminderRowDelegate(QStyledItemDelegate):
    """Paints overdue tint/bar and completed bar over QSS row styling."""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        status = index.sibling(index.row(), 1).data(Qt.UserRole + 1)
        if status == "overdue":
            painter.save()
            if not (option.state & QStyle.State_Selected):
                painter.fillRect(option.rect, QColor(239, 68, 68, 24))
            if index.column() == 0:
                bar_rect = QRect(option.rect.x(), option.rect.y(), 3, option.rect.height())
                painter.fillRect(bar_rect, QColor("#ef4444"))
            painter.restore()
        elif status == "completed":
            if index.column() == 0:
                painter.save()
                bar_rect = QRect(option.rect.x(), option.rect.y(), 3, option.rect.height())
                painter.fillRect(bar_rect, QColor("#4CAF50"))
                painter.restore()


class ReminderDialog(QDialog):
    """Modal dialog for creating or editing a project reminder."""

    def __init__(self, parent=None, reminder: dict | None = None):
        super().__init__(parent)
        self._reminder = reminder or {}
        is_edit = bool(reminder)
        self.setWindowTitle(tr("edit_reminder") if is_edit else tr("new_reminder"))
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)

        self.title_input = QLineEdit(self._reminder.get("title", ""))
        self.title_input.setPlaceholderText(tr("reminder_title_placeholder"))
        self.title_input.textChanged.connect(self._clear_error)
        form.addRow(tr("reminder_title_label"), self.title_input)

        self.notes_input = QTextEdit()
        self.notes_input.setPlainText(self._reminder.get("notes", ""))
        self.notes_input.setPlaceholderText(tr("reminder_notes_placeholder"))
        self.notes_input.setMaximumHeight(85)
        form.addRow(tr("reminder_notes_label"), self.notes_input)

        self.due_edit = QDateTimeEdit()
        self.due_edit.setCalendarPopup(True)
        self.due_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        due_dt = parse_due_iso(self._reminder.get("due_at")) or _default_due_datetime()
        self.due_edit.setDateTime(
            QDateTime(
                QDate(due_dt.year, due_dt.month, due_dt.day),
                QTime(due_dt.hour, due_dt.minute),
            )
        )
        form.addRow(tr("reminder_due_label"), self.due_edit)

        self.recurrence_combo = QComboBox()
        for key in RECURRENCE_KEYS:
            self.recurrence_combo.addItem(tr(f"recurrence_{key}"), key)
        rec_val = self._reminder.get("recurrence", "none")
        rec_idx = self.recurrence_combo.findData(rec_val)
        self.recurrence_combo.setCurrentIndex(rec_idx if rec_idx >= 0 else 0)
        form.addRow(tr("reminder_recurrence_label"), self.recurrence_combo)

        self.completed_checkbox = VisibleCheckBox(tr("reminder_completed_label"))
        self.completed_checkbox.setCursor(Qt.PointingHandCursor)
        self.completed_checkbox.setChecked(bool(self._reminder.get("completed", False)))
        form.addRow("", self.completed_checkbox)

        layout.addLayout(form)

        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: #e74c3c; font-weight: 600;")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.cancel_btn = QPushButton(tr("btn_cancel"))
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.setStyleSheet("padding: 6px 14px;")
        self.cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.cancel_btn)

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
        self.save_btn.clicked.connect(self._on_save_clicked)
        btn_layout.addWidget(self.save_btn)

        layout.addLayout(btn_layout)
        self.title_input.setFocus()

    def _clear_error(self):
        if self.error_label.isVisible():
            self.error_label.clear()
            self.error_label.setVisible(False)

    def _on_save_clicked(self):
        if not self.title_input.text().strip():
            self.error_label.setText(tr("reminder_title_required"))
            self.error_label.setVisible(True)
            self.title_input.setFocus()
            return
        self.accept()

    def get_payload(self) -> dict:
        qdt = self.due_edit.dateTime()
        qd = qdt.date()
        qt = qdt.time()
        due_dt = datetime(qd.year(), qd.month(), qd.day(), qt.hour(), qt.minute())
        return {
            "title": self.title_input.text().strip(),
            "notes": self.notes_input.toPlainText().strip(),
            "due_at": format_due_iso(due_dt),
            "recurrence": self.recurrence_combo.currentData() or "none",
            "completed": self.completed_checkbox.isChecked(),
        }


class ProjectReminderTab(QWidget):
    """Project-scoped Reminders tab with search, filters, inline delete, snooze and recurrence."""

    ACTIONS_COL = 5

    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.project_id = None
        self.current_project_name = ""
        self._active_filter = "all"
        self._reminders_to_delete: list[str] = []
        self._confirm_mode = None
        self._confirm_title_text = ""
        self._confirm_count = 0

        self._init_ui()

    def _init_ui(self):
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(15, 15, 15, 15)
        self.main_layout.setSpacing(8)

        # Contextual project header (26px)
        self.project_header_label = QLabel()
        self.project_header_label.setFixedHeight(26)
        self.project_header_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.project_header_label.setStyleSheet("margin: 0px; padding: 0px;")
        self.main_layout.addWidget(self.project_header_label)

        # Top bar: search + segmented filters + new button
        self.top_bar_layout = QHBoxLayout()
        self.top_bar_layout.setContentsMargins(0, 0, 0, 4)
        self.top_bar_layout.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("search_reminders_placeholder"))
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
        self.search_input.addAction(
            get_fa_icon("magnifying-glass", color="#9cdcfe", size=14),
            QLineEdit.LeadingPosition,
        )
        self.search_input.textChanged.connect(self.apply_filters)
        self.top_bar_layout.addWidget(self.search_input, stretch=1)

        self.filter_buttons: dict[str, QPushButton] = {}
        for fkey in FILTER_KEYS:
            btn = QPushButton(tr(f"reminder_filter_{fkey}"))
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(30)
            btn.clicked.connect(lambda checked=False, k=fkey: self.set_filter(k))
            self.filter_buttons[fkey] = btn
            self.top_bar_layout.addWidget(btn)

        self.btn_filter_all = self.filter_buttons["all"]
        self.btn_filter_pending = self.filter_buttons["pending"]
        self.btn_filter_overdue = self.filter_buttons["overdue"]
        self.btn_filter_completed = self.filter_buttons["completed"]
        self._update_filter_buttons()

        self.new_reminder_btn = QPushButton(tr("new_reminder"))
        self.new_reminder_btn.setIcon(get_fa_icon("plus", color="#9cdcfe", size=14))
        self.new_reminder_btn.setIconSize(QSize(14, 14))
        self.new_reminder_btn.setCursor(Qt.PointingHandCursor)
        self.new_reminder_btn.setFixedHeight(30)
        self.new_reminder_btn.setStyleSheet(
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
        self.new_reminder_btn.clicked.connect(self.create_new_reminder)
        self.top_bar_layout.addWidget(self.new_reminder_btn)

        self.main_layout.addLayout(self.top_bar_layout)

        # Selection bar (bulk delete)
        self.selection_bar = QWidget()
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

        # Inline confirmation banner
        self.confirmation_widget = QWidget()
        self.confirmation_widget.setVisible(False)
        confirm_layout = QHBoxLayout(self.confirmation_widget)
        confirm_layout.setContentsMargins(0, 5, 0, 5)
        confirm_layout.setSpacing(8)

        self.confirm_label = QLabel("")
        self.confirm_label.setStyleSheet("color: #e74c3c; font-weight: bold;")
        self.confirm_label.setWordWrap(True)

        self.confirm_yes_btn = QPushButton(tr("btn_yes_delete"))
        self.confirm_yes_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_yes_btn.setStyleSheet(
            "background-color: #e74c3c; color: white; padding: 5px 12px; border: none; border-radius: 4px; font-weight: bold;"
        )
        self.confirm_yes_btn.clicked.connect(self.confirm_deletion)

        self.confirm_no_btn = QPushButton(tr("btn_cancel"))
        self.confirm_no_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_no_btn.setStyleSheet("padding: 5px 12px;")
        self.confirm_no_btn.clicked.connect(self.cancel_deletion)

        confirm_layout.addWidget(self.confirm_label)
        confirm_layout.addWidget(self.confirm_yes_btn)
        confirm_layout.addWidget(self.confirm_no_btn)
        confirm_layout.addStretch()

        self.main_layout.addWidget(self.confirmation_widget)

        # Reminders table (6 columns)
        self.reminders_table = QTableWidget(0, 6)
        self._apply_table_headers()
        header = self.reminders_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        self.reminders_table.setColumnWidth(0, 38)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        self.reminders_table.setColumnWidth(2, 145)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        self.reminders_table.setColumnWidth(3, 105)
        header.setSectionResizeMode(4, QHeaderView.Fixed)
        self.reminders_table.setColumnWidth(4, 110)
        header.setSectionResizeMode(self.ACTIONS_COL, QHeaderView.Fixed)
        self.reminders_table.setColumnWidth(self.ACTIONS_COL, 110)

        self.reminders_table.setAlternatingRowColors(True)
        self.reminders_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.reminders_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.reminders_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.reminders_table.verticalHeader().setVisible(False)
        self.reminders_table.setItemDelegate(_ReminderRowDelegate(self.reminders_table))
        self.reminders_table.cellClicked.connect(self._on_table_cell_clicked)
        self.reminders_table.cellDoubleClicked.connect(self._on_table_cell_double_clicked)
        self.reminders_table.installEventFilter(self)

        self.main_layout.addWidget(self.reminders_table, stretch=1)

        # Empty state label
        self.empty_label = QLabel(tr("reminders_empty"))
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setStyleSheet("color: #888888; font-size: 13px; padding: 24px;")
        self.empty_label.setWordWrap(True)
        self.empty_label.setVisible(False)
        self.main_layout.addWidget(self.empty_label, stretch=1)

    def _apply_table_headers(self):
        self.reminders_table.setHorizontalHeaderLabels(
            [
                "",
                tr("reminder_col_title"),
                tr("reminder_col_due"),
                tr("reminder_col_recurrence"),
                tr("reminder_col_status"),
                tr("table_actions"),
            ]
        )

    def _update_filter_buttons(self):
        active_style = """
            QPushButton {
                background-color: #3b82f6;
                color: #ffffff;
                font-weight: bold;
                border: 1px solid #2563eb;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 12px;
            }
        """
        inactive_style = """
            QPushButton {
                background-color: rgba(128, 128, 128, 0.12);
                border: 1px solid rgba(128, 128, 128, 0.25);
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: rgba(128, 128, 128, 0.22);
            }
        """
        for fkey, btn in self.filter_buttons.items():
            btn.setStyleSheet(active_style if fkey == self._active_filter else inactive_style)

    def set_filter(self, filter_key: str):
        if filter_key not in FILTER_KEYS:
            filter_key = "all"
        self._active_filter = filter_key
        self._update_filter_buttons()
        self.apply_filters()

    def set_project_id(self, project_id):
        self.project_id = project_id
        self.cancel_deletion()
        self.load_reminders()

    def update_project_name(self, name):
        self.current_project_name = name or ""
        self.project_header_label.setText(format_project_header(self.current_project_name))

    def _has_valid_project(self) -> bool:
        return bool(self.project_id) and str(self.project_id) != "default_project_id"

    def _reminders_collection(self):
        return self.main_window.db.reminders

    @staticmethod
    def _find_by_id(collection, reminder_id: str):
        if ObjectId.is_valid(str(reminder_id)):
            doc = collection.find_one({"_id": ObjectId(str(reminder_id))})
            if doc is not None:
                return doc
        return collection.find_one({"_id": str(reminder_id)})

    @staticmethod
    def _update_by_id(collection, reminder_id: str, updates: dict):
        if ObjectId.is_valid(str(reminder_id)):
            res = collection.update_one({"_id": ObjectId(str(reminder_id))}, {"$set": updates})
            if getattr(res, "matched_count", 0) > 0:
                return res
        return collection.update_one({"_id": str(reminder_id)}, {"$set": updates})

    @staticmethod
    def _delete_by_id(collection, reminder_id: str):
        if ObjectId.is_valid(str(reminder_id)):
            res = collection.delete_one({"_id": ObjectId(str(reminder_id))})
            if getattr(res, "deleted_count", 0) > 0:
                return res
        return collection.delete_one({"_id": str(reminder_id)})

    def _create_row_checkbox(self):
        container = QWidget()
        container.setStyleSheet("background: transparent;")
        container.setAttribute(Qt.WA_TranslucentBackground, True)
        cb_layout = QHBoxLayout(container)
        cb_layout.setContentsMargins(0, 0, 0, 0)
        cb_layout.setAlignment(Qt.AlignCenter)
        checkbox = VisibleCheckBox()
        checkbox.setCursor(Qt.PointingHandCursor)
        checkbox.toggled.connect(self._on_row_checkbox_toggled)
        cb_layout.addWidget(checkbox)
        return container

    def _get_row_checkbox(self, row: int):
        container = self.reminders_table.cellWidget(row, 0)
        if container is None:
            return None
        return container.findChild(QCheckBox)

    def _get_checked_rows(self, visible_only: bool = True) -> list[int]:
        checked = []
        for row in range(self.reminders_table.rowCount()):
            if visible_only and self.reminders_table.isRowHidden(row):
                continue
            cb = self._get_row_checkbox(row)
            if cb is not None and cb.isChecked():
                checked.append(row)
        return checked

    def _update_selection_controls(self):
        visible_count = 0
        checked_count = 0
        for row in range(self.reminders_table.rowCount()):
            if self.reminders_table.isRowHidden(row):
                continue
            visible_count += 1
            cb = self._get_row_checkbox(row)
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

    @Slot(int, int)
    def _on_table_cell_clicked(self, row, column):
        if column == 0:
            cb = self._get_row_checkbox(row)
            if cb is not None:
                cb.toggle()

    @Slot(int, int)
    def _on_table_cell_double_clicked(self, row, column):
        if column in (0, self.ACTIONS_COL):
            return
        title_item = self.reminders_table.item(row, 1)
        if title_item is not None:
            rid = title_item.data(Qt.UserRole)
            if rid:
                self.edit_reminder(rid)

    @Slot(bool)
    def _on_row_checkbox_toggled(self, _checked):
        if self._confirm_mode == "bulk" and self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    @Slot(bool)
    def _on_select_all_clicked(self, checked):
        for row in range(self.reminders_table.rowCount()):
            if self.reminders_table.isRowHidden(row):
                continue
            cb = self._get_row_checkbox(row)
            if cb is not None:
                cb.blockSignals(True)
                cb.setChecked(checked)
                cb.blockSignals(False)
        if self._confirm_mode == "bulk" and self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    def load_reminders(self):
        self.cancel_deletion()
        self.reminders_table.setRowCount(0)

        if not self._has_valid_project():
            self.reminders_table.setVisible(False)
            self.empty_label.setVisible(True)
            self._update_selection_controls()
            return

        docs = list(self._reminders_collection().find({"project_id": str(self.project_id)}))
        now = datetime.now()

        def _sort_key(d):
            completed = 1 if d.get("completed") else 0
            due_dt = parse_due_iso(d.get("due_at")) or datetime.max
            return (completed, due_dt, (d.get("title") or "").casefold())

        docs.sort(key=_sort_key)

        has_rows = len(docs) > 0
        self.reminders_table.setVisible(has_rows)
        self.empty_label.setVisible(not has_rows)

        is_dark = is_widget_dark(self)
        for doc in docs:
            self._append_reminder_row(doc, now=now, is_dark=is_dark)

        self.apply_filters()

    def _append_reminder_row(self, doc: dict, *, now: datetime, is_dark: bool):
        row = self.reminders_table.rowCount()
        self.reminders_table.insertRow(row)

        rid = str(doc["_id"])
        title = doc.get("title", "")
        notes = doc.get("notes", "")
        due_at = doc.get("due_at", "")
        recurrence = doc.get("recurrence", "none")
        if recurrence not in RECURRENCE_KEYS:
            recurrence = "none"
        status = compute_reminder_status(doc, now=now)
        is_completed = status == "completed"

        select_item = QTableWidgetItem("")
        select_item.setFlags(Qt.ItemIsEnabled)
        self.reminders_table.setItem(row, 0, select_item)
        self.reminders_table.setCellWidget(row, 0, self._create_row_checkbox())

        title_item = QTableWidgetItem(title)
        title_item.setData(Qt.UserRole, rid)
        title_item.setData(Qt.UserRole + 1, status)
        title_item.setData(Qt.UserRole + 2, recurrence)
        if notes:
            title_item.setToolTip(notes)
        font = title_item.font()
        font.setStrikeOut(is_completed)
        title_item.setFont(font)
        self.reminders_table.setItem(row, 1, title_item)

        due_item = QTableWidgetItem(format_due_display(due_at))
        due_item.setData(Qt.UserRole, due_at)
        due_item.setTextAlignment(Qt.AlignCenter)
        self.reminders_table.setItem(row, 2, due_item)

        rec_item = QTableWidgetItem(tr(f"recurrence_{recurrence}"))
        rec_item.setData(Qt.UserRole, recurrence)
        rec_item.setTextAlignment(Qt.AlignCenter)
        self.reminders_table.setItem(row, 3, rec_item)

        status_item = QTableWidgetItem(tr(f"reminder_status_{status}"))
        status_item.setData(Qt.UserRole, status)
        status_item.setTextAlignment(Qt.AlignCenter)
        if status == "overdue":
            status_item.setForeground(QColor("#ef4444"))
            sfont = status_item.font()
            sfont.setBold(True)
            status_item.setFont(sfont)
        elif status == "completed":
            status_item.setForeground(QColor("#4CAF50"))
        self.reminders_table.setItem(row, 4, status_item)

        complete_btn = create_table_action_button(
            "complete",
            tr("reminder_reopen_tooltip") if is_completed else tr("reminder_complete_tooltip"),
            active=is_completed,
            is_dark=is_dark,
            on_click=lambda checked=False, target_id=rid: self.toggle_complete_reminder(target_id),
        )
        snooze_btn = create_table_action_button(
            "snooze",
            tr("reminder_snooze_tooltip"),
            is_dark=is_dark,
        )
        snooze_btn.clicked.connect(
            lambda checked=False, target_id=rid, btn=snooze_btn: self.show_snooze_menu(target_id, btn)
        )
        edit_btn = create_table_action_button(
            "edit",
            tr("reminder_edit_tooltip"),
            is_dark=is_dark,
            on_click=lambda checked=False, target_id=rid: self.edit_reminder(target_id),
        )

        self.reminders_table.setCellWidget(
            row,
            self.ACTIONS_COL,
            create_table_actions_container([complete_btn, snooze_btn, edit_btn]),
        )

    @Slot()
    def apply_filters(self):
        query = (self.search_input.text() or "").strip().lower()
        active_filter = self._active_filter

        for row in range(self.reminders_table.rowCount()):
            title_item = self.reminders_table.item(row, 1)
            due_item = self.reminders_table.item(row, 2)
            title_text = title_item.text().lower() if title_item else ""
            notes_text = (title_item.toolTip() or "").lower() if title_item else ""
            due_text = due_item.text().lower() if due_item else ""
            status = title_item.data(Qt.UserRole + 1) if title_item else "pending"

            text_match = (not query) or (
                query in title_text or query in notes_text or query in due_text
            )
            filter_match = active_filter == "all" or status == active_filter

            if text_match and filter_match:
                self.reminders_table.showRow(row)
            else:
                cb = self._get_row_checkbox(row)
                if cb is not None and cb.isChecked():
                    cb.blockSignals(True)
                    cb.setChecked(False)
                    cb.blockSignals(False)
                self.reminders_table.hideRow(row)

        if self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    def _notify(self, message: str, duration_ms: int = 2500):
        if hasattr(self.main_window, "show_snackbar"):
            self.main_window.show_snackbar(message, duration_ms)
        elif hasattr(self.main_window, "statusBar") and self.main_window.statusBar():
            self.main_window.statusBar().showMessage(message, duration_ms)

    @Slot()
    def create_new_reminder(self):
        if not self._has_valid_project():
            self._notify(tr("reminder_select_project"), 2500)
            return

        dialog = ReminderDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return

        payload = dialog.get_payload()
        now_iso = format_due_iso(datetime.now())
        doc = {
            "project_id": str(self.project_id),
            "title": payload["title"],
            "notes": payload["notes"],
            "due_at": payload["due_at"],
            "recurrence": payload["recurrence"],
            "completed": payload["completed"],
            "completed_at": now_iso if payload["completed"] else None,
            "last_notified_due_at": None,
            "created_at": now_iso,
            "updated_at": now_iso,
        }
        res = self._reminders_collection().insert_one(doc)
        self.load_reminders()
        self.focus_reminder_by_id(str(res.inserted_id))
        self._notify(tr("reminder_saved").format(title=payload["title"]), 2500)

    def edit_reminder(self, reminder_id: str):
        doc = self._find_by_id(self._reminders_collection(), reminder_id)
        if not doc:
            return

        dialog = ReminderDialog(self, reminder=doc)
        if dialog.exec() != QDialog.Accepted:
            return

        payload = dialog.get_payload()
        now_iso = format_due_iso(datetime.now())
        updates = {
            "title": payload["title"],
            "notes": payload["notes"],
            "due_at": payload["due_at"],
            "recurrence": payload["recurrence"],
            "completed": payload["completed"],
            "updated_at": now_iso,
        }
        if payload["completed"]:
            updates["completed_at"] = doc.get("completed_at") or now_iso
        else:
            updates["completed_at"] = None
            if payload["due_at"] != doc.get("due_at"):
                updates["last_notified_due_at"] = None

        self._update_by_id(self._reminders_collection(), reminder_id, updates)
        self.load_reminders()
        self.focus_reminder_by_id(str(doc["_id"]))
        self._notify(tr("reminder_saved").format(title=payload["title"]), 2500)

    def toggle_complete_reminder(self, reminder_id: str):
        collection = self._reminders_collection()
        doc = self._find_by_id(collection, reminder_id)
        if not doc:
            return

        title = doc.get("title", "")
        now = datetime.now()
        now_iso = format_due_iso(now)
        currently_completed = bool(doc.get("completed", False))

        if not currently_completed:
            recurrence = doc.get("recurrence", "none")
            parsed_due = parse_due_iso(doc.get("due_at"))
            if recurrence in ("daily", "weekly", "monthly") and parsed_due is not None:
                next_due = advance_due_datetime(parsed_due, recurrence, reference=now)
                next_due_iso = format_due_iso(next_due)
                self._update_by_id(
                    collection,
                    reminder_id,
                    {
                        "due_at": next_due_iso,
                        "completed": False,
                        "completed_at": None,
                        "last_notified_due_at": None,
                        "updated_at": now_iso,
                    },
                )
                msg = tr("reminder_rescheduled_msg").format(
                    title=title, due=format_due_display(next_due)
                )
            else:
                self._update_by_id(
                    collection,
                    reminder_id,
                    {
                        "completed": True,
                        "completed_at": now_iso,
                        "updated_at": now_iso,
                    },
                )
                msg = tr("reminder_completed_msg").format(title=title)
        else:
            self._update_by_id(
                collection,
                reminder_id,
                {
                    "completed": False,
                    "completed_at": None,
                    "last_notified_due_at": None,
                    "updated_at": now_iso,
                },
            )
            msg = tr("reminder_reopened_msg").format(title=title)

        self.load_reminders()
        self._notify(msg, 2500)

    def show_snooze_menu(self, reminder_id: str, anchor_btn: QPushButton | None = None):
        menu = QMenu(self)
        act_15m = menu.addAction(tr("snooze_15m"))
        act_1h = menu.addAction(tr("snooze_1h"))
        act_1d = menu.addAction(tr("snooze_1d"))

        act_15m.triggered.connect(lambda: self.snooze_reminder(reminder_id, 15))
        act_1h.triggered.connect(lambda: self.snooze_reminder(reminder_id, 60))
        act_1d.triggered.connect(lambda: self.snooze_reminder(reminder_id, 1440))

        if anchor_btn is not None:
            pos = anchor_btn.mapToGlobal(anchor_btn.rect().bottomLeft())
        else:
            pos = self.cursor().pos()
        menu.exec(pos)

    def snooze_reminder(self, reminder_id: str, minutes: int):
        collection = self._reminders_collection()
        doc = self._find_by_id(collection, reminder_id)
        if not doc:
            return

        now = datetime.now()
        new_due = compute_snooze_datetime(doc.get("due_at"), minutes, reference=now)
        self._update_by_id(
            collection,
            reminder_id,
            {
                "due_at": format_due_iso(new_due),
                "completed": False,
                "completed_at": None,
                "last_notified_due_at": None,
                "updated_at": format_due_iso(now),
            },
        )
        self.load_reminders()
        self.focus_reminder_by_id(str(doc["_id"]))
        self._notify(
            tr("reminder_snoozed_msg").format(
                title=doc.get("title", ""), due=format_due_display(new_due)
            ),
            2500,
        )

    def focus_reminder_by_id(self, reminder_id: str):
        if not reminder_id:
            return
        if self._active_filter != "all":
            self.set_filter("all")
        if self.search_input.text():
            self.search_input.clear()

        target = str(reminder_id)
        for row in range(self.reminders_table.rowCount()):
            title_item = self.reminders_table.item(row, 1)
            if title_item is not None and str(title_item.data(Qt.UserRole)) == target:
                self.reminders_table.selectRow(row)
                self.reminders_table.scrollToItem(title_item)
                break

    def _update_confirm_label(self):
        if self._confirm_mode == "single":
            self.confirm_label.setText(
                tr("confirm_delete_reminder").format(title=self._confirm_title_text)
            )
        elif self._confirm_mode == "bulk":
            self.confirm_label.setText(
                tr("confirm_delete_selected_reminders").format(count=self._confirm_count)
            )

    def _prompt_delete_rows(self, rows: list[int]):
        valid_rows = [r for r in rows if 0 <= r < self.reminders_table.rowCount()]
        if not valid_rows:
            return
        ids: list[str] = []
        titles: list[str] = []
        for row in valid_rows:
            item = self.reminders_table.item(row, 1)
            if item is not None and item.data(Qt.UserRole):
                ids.append(str(item.data(Qt.UserRole)))
                titles.append(item.text())
        if not ids:
            return

        self._reminders_to_delete = ids
        if len(ids) == 1:
            self._confirm_mode = "single"
            self._confirm_title_text = titles[0]
            self._confirm_count = 1
        else:
            self._confirm_mode = "bulk"
            self._confirm_title_text = ""
            self._confirm_count = len(ids)

        self._update_confirm_label()
        self.confirmation_widget.setVisible(True)

    @Slot()
    def on_delete_selected_clicked(self):
        checked_rows = self._get_checked_rows(visible_only=True)
        if checked_rows:
            self._prompt_delete_rows(checked_rows)

    @Slot()
    def confirm_deletion(self):
        ids_to_delete = list(self._reminders_to_delete)
        single_title = self._confirm_title_text
        if ids_to_delete:
            collection = self._reminders_collection()
            for rid in ids_to_delete:
                self._delete_by_id(collection, rid)
            self.load_reminders()
            if len(ids_to_delete) == 1:
                self._notify(tr("reminder_deleted_title").format(title=single_title), 2500)
            else:
                self._notify(
                    tr("reminders_deleted_count").format(count=len(ids_to_delete)), 2500
                )
        self.cancel_deletion()

    @Slot()
    def cancel_deletion(self):
        self._reminders_to_delete = []
        self._confirm_mode = None
        self._confirm_title_text = ""
        self._confirm_count = 0
        self.confirmation_widget.setVisible(False)

    def eventFilter(self, source, event):
        if source is self.reminders_table and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Delete:
                checked_rows = self._get_checked_rows(visible_only=True)
                if checked_rows:
                    self._prompt_delete_rows(checked_rows)
                    return True
                current_row = self.reminders_table.currentRow()
                if current_row >= 0 and not self.reminders_table.isRowHidden(current_row):
                    self._prompt_delete_rows([current_row])
                    return True
        return super().eventFilter(source, event)

    def _refresh_action_buttons(self):
        refresh_table_action_buttons(self.reminders_table, self.ACTIONS_COL, self)

    def changeEvent(self, event):
        if event.type() in (
            QEvent.PaletteChange,
            QEvent.ApplicationPaletteChange,
            QEvent.StyleChange,
        ):
            self._refresh_action_buttons()
            QTimer.singleShot(0, self._refresh_action_buttons)
        super().changeEvent(event)

    def retranslate_ui(self):
        self.update_project_name(self.current_project_name)
        self.search_input.setPlaceholderText(tr("search_reminders_placeholder"))
        for fkey, btn in self.filter_buttons.items():
            btn.setText(tr(f"reminder_filter_{fkey}"))
        self._update_filter_buttons()
        self.new_reminder_btn.setText(tr("new_reminder"))
        self.select_all_checkbox.setText(tr("select_all"))
        self._update_selection_controls()
        if self.confirmation_widget.isVisible():
            self._update_confirm_label()
        self.confirm_yes_btn.setText(tr("btn_yes_delete"))
        self.confirm_no_btn.setText(tr("btn_cancel"))
        self._apply_table_headers()
        self.empty_label.setText(tr("reminders_empty"))

        for row in range(self.reminders_table.rowCount()):
            title_item = self.reminders_table.item(row, 1)
            rec_item = self.reminders_table.item(row, 3)
            status_item = self.reminders_table.item(row, 4)
            actions_widget = self.reminders_table.cellWidget(row, self.ACTIONS_COL)

            if rec_item is not None:
                rec_key = rec_item.data(Qt.UserRole) or "none"
                rec_item.setText(tr(f"recurrence_{rec_key}"))
            if status_item is not None:
                status_key = status_item.data(Qt.UserRole) or "pending"
                status_item.setText(tr(f"reminder_status_{status_key}"))
            if actions_widget is not None and title_item is not None:
                is_completed = title_item.data(Qt.UserRole + 1) == "completed"
                for btn in actions_widget.findChildren(QPushButton):
                    role = btn.property("mau_role")
                    if role == "complete":
                        btn.setToolTip(
                            tr("reminder_reopen_tooltip")
                            if is_completed
                            else tr("reminder_complete_tooltip")
                        )
                    elif role == "snooze":
                        btn.setToolTip(tr("reminder_snooze_tooltip"))
                    elif role == "edit":
                        btn.setToolTip(tr("reminder_edit_tooltip"))


class ReminderMonitor(QObject):
    """Background monitor polling due reminders without duplicate notifications."""

    POLL_INTERVAL_MS = 15000
    INITIAL_DELAY_MS = 2000

    def __init__(self, main_window):
        super().__init__(main_window)
        self.main_window = main_window
        self._notified_keys: set[tuple[str, str]] = set()
        self._dbus_targets: dict[int, dict] = {}
        self._dbus_connected = False
        self.last_notified_target: dict | None = None

        self.timer = QTimer(self)
        self.timer.setInterval(self.POLL_INTERVAL_MS)
        self.timer.timeout.connect(self.check_due_reminders)

    def _resolve_notification_icon_path(self) -> str:
        for rel in ("assets/banner/mau-logo-alpha.png", "assets/app/mau.png"):
            cand = get_resource_path(rel)
            if cand and os.path.exists(cand):
                return cand
        return "gnu-mau"

    def _ensure_dbus_listeners(self) -> bool:
        if self._dbus_connected:
            return True
        if not is_linux():
            return False
        try:
            from PySide6.QtDBus import QDBusConnection

            bus = QDBusConnection.sessionBus()
            if not bus.isConnected():
                return False
            bus.connect(
                "org.freedesktop.Notifications",
                "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications",
                "ActionInvoked",
                self,
                SLOT("on_dbus_action_invoked(unsigned int, QString)"),
            )
            self._dbus_connected = True
            return True
        except Exception:
            return False

    @Slot("uint", str)
    def on_dbus_action_invoked(self, notif_id: int, action_key: str):
        target = self._dbus_targets.get(int(notif_id)) or self.last_notified_target
        if isinstance(target, dict) and hasattr(self.main_window, "focus_reminder_from_notification"):
            self.main_window.focus_reminder_from_notification(
                target.get("project_id"), target.get("reminder_id")
            )
        elif hasattr(self.main_window, "focus_reminder_from_notification"):
            self.main_window.focus_reminder_from_notification()

    def _record_dbus_target(self, notif_id: int, target: dict):
        if notif_id <= 0:
            return
        self._dbus_targets[notif_id] = dict(target)
        while len(self._dbus_targets) > 50:
            oldest_key = next(iter(self._dbus_targets))
            self._dbus_targets.pop(oldest_key, None)

    def _send_linux_freedesktop_notification(self, title: str, body: str, target: dict) -> str | None:
        self._ensure_dbus_listeners()
        icon_path = self._resolve_notification_icon_path()
        open_label = tr("reminder_open_action", "Open")

        # 1. Intentar vía QtDBus (sin subproceso; timeout=-1 permite que KDE lo guarde en la campanita)
        try:
            from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage

            bus = QDBusConnection.sessionBus()
            if bus.isConnected():
                iface = QDBusInterface(
                    "org.freedesktop.Notifications",
                    "/org/freedesktop/Notifications",
                    "org.freedesktop.Notifications",
                    bus,
                )
                if iface.isValid():
                    hints = {
                        "desktop-entry": "gnu-mau",
                        "x-kde-display-appname": "GNU Mau",
                        "transient": False,
                    }
                    reply = iface.call(
                        "Notify",
                        "GNU Mau",
                        0,
                        icon_path,
                        title,
                        body,
                        ["default", open_label],
                        hints,
                        -1,
                    )
                    if reply.type() != QDBusMessage.ErrorMessage and reply.arguments():
                        self._record_dbus_target(int(reply.arguments()[0]), target)
                        return "linux_dbus"
        except Exception:
            pass

        # 2. Fallback con gdbus (tipos D-Bus explícitos uint32 y byte para Plasma)
        gdbus_bin = shutil.which("gdbus")
        if gdbus_bin:
            def _gv(text: str) -> str:
                escaped = str(text).replace("\\", "\\\\").replace("'", "\\'")
                return f"'{escaped}'"

            actions_gv = f"['default', {_gv(open_label)}]"
            hints_gv = (
                f"{{'desktop-entry': <'gnu-mau'>, "
                f"'x-kde-display-appname': <'GNU Mau'>, "
                f"'transient': <false>, "
                f"'urgency': <byte 1>}}"
            )
            try:
                proc = subprocess.run(
                    [
                        gdbus_bin,
                        "call",
                        "--session",
                        "--dest",
                        "org.freedesktop.Notifications",
                        "--object-path",
                        "/org/freedesktop/Notifications",
                        "--method",
                        "org.freedesktop.Notifications.Notify",
                        "GNU Mau",
                        "0",
                        icon_path,
                        title,
                        body,
                        actions_gv,
                        hints_gv,
                        "-1",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=2,
                )
                if proc.returncode == 0:
                    match = re.search(r"(\d+)", proc.stdout or "")
                    if match:
                        self._record_dbus_target(int(match.group(1)), target)
                    return "linux_gdbus"
            except Exception:
                pass

        # 3. Fallback con notify-send estándar (persistente en historial sin --transient)
        notify_bin = shutil.which("notify-send")
        if notify_bin:
            try:
                proc = subprocess.run(
                    [
                        notify_bin,
                        "-a",
                        "GNU Mau",
                        "-u",
                        "normal",
                        "-i",
                        icon_path,
                        "-h",
                        "string:desktop-entry:gnu-mau",
                        "-h",
                        "string:x-kde-display-appname:GNU Mau",
                        "-h",
                        "boolean:transient:false",
                        title,
                        body,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=2,
                )
                if proc.returncode == 0:
                    return "linux_notify_send"
            except Exception:
                pass

        return None

    def _dispatch_system_notification(self, title: str, body: str, target: dict) -> str:
        if is_linux():
            channel = self._send_linux_freedesktop_notification(title, body, target)
            if channel:
                return channel

        tray_icon = getattr(self.main_window, "tray_icon", None)
        if tray_icon is not None and getattr(self.main_window, "tray_available", False):
            if not tray_icon.isVisible():
                tray_icon.show()
            win_icon = self.main_window.windowIcon() if hasattr(self.main_window, "windowIcon") else None
            msg_icon = (
                win_icon
                if (win_icon is not None and not win_icon.isNull())
                else QSystemTrayIcon.Information
            )
            tray_icon.showMessage(title, body, msg_icon, 10000)
            return "tray"
        return "none"

    def start(self):
        self.timer.start()
        QTimer.singleShot(self.INITIAL_DELAY_MS, self.check_due_reminders)

    def stop(self):
        self.timer.stop()

    @Slot()
    def check_due_reminders(self, now: datetime | None = None):
        ref = now if now is not None else datetime.now()
        db = getattr(self.main_window, "db", None)
        if db is None:
            return []

        proj_names = {str(p["_id"]): p.get("name", "") for p in db.projects.find()}
        due_items: list[dict] = []

        for doc in db.reminders.find({"completed": False}):
            pid = str(doc.get("project_id", ""))
            if pid not in proj_names:
                continue

            due_str = str(doc.get("due_at") or "")
            due_dt = parse_due_iso(due_str)
            if due_dt is None or due_dt > ref:
                continue

            if doc.get("last_notified_due_at") == due_str:
                continue

            rid = str(doc["_id"])
            mem_key = (rid, due_str)
            if mem_key in self._notified_keys:
                continue

            # Persist and record deduplication before emitting UI notifications
            db.reminders.update_one(
                {"_id": doc["_id"]},
                {"$set": {"last_notified_due_at": due_str}},
            )
            self._notified_keys.add(mem_key)

            due_items.append(
                {
                    "reminder_id": rid,
                    "project_id": pid,
                    "project_name": proj_names[pid],
                    "title": doc.get("title", ""),
                    "due_at": due_str,
                }
            )

        if not due_items:
            return []

        first = due_items[0]
        self.last_notified_target = {
            "project_id": first["project_id"],
            "reminder_id": first["reminder_id"],
        }

        tray_title = tr("reminder_alert_title").format(project=first["project_name"])
        tray_body = (
            first["title"]
            if len(due_items) == 1
            else tr("reminder_alert_snackbar_multi").format(
                count=len(due_items), title=first["title"]
            )
        )
        self._dispatch_system_notification(tray_title, tray_body, self.last_notified_target)

        if hasattr(self.main_window, "show_snackbar"):
            if len(due_items) == 1:
                snack_msg = tr("reminder_alert_snackbar").format(
                    project=first["project_name"], title=first["title"]
                )
            else:
                snack_msg = tr("reminder_alert_snackbar_multi").format(
                    count=len(due_items), title=first["title"]
                )
            self.main_window.show_snackbar(snack_msg, 4000)

        current_pid = str(getattr(self.main_window, "current_project_id", "") or "")
        if current_pid in {item["project_id"] for item in due_items}:
            reminder_tab = getattr(self.main_window, "project_reminder_tab", None)
            if reminder_tab is not None:
                reminder_tab.load_reminders()

        return due_items
