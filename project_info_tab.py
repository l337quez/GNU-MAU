from PySide6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QLineEdit, QHBoxLayout, QPushButton, QScrollArea, 
                               QCompleter, QTableWidget, QTableWidgetItem, QHeaderView, QFrame, QApplication, QFileDialog, QAbstractItemView, QCheckBox, QComboBox,
                               QStyledItemDelegate, QStyle)
from PySide6.QtCore import Slot, Qt, QSize, QEvent, QRect, QTimer
from PySide6.QtGui import QIcon, QClipboard, QColor
import json, sys, os
from bson.objectid import ObjectId
from utils import (SECRET_MASK, VisibleCheckBox, format_project_header, get_fa_icon,
                   get_resource_path, make_relative_path, open_system_terminal,
                   open_browser, is_windows)
from i18n import tr


class _SortableInfoKeyItem(QTableWidgetItem):
    """QTableWidgetItem que mantiene las filas fijadas siempre al inicio."""

    def __init__(self, text: str, sort_order_getter):
        super().__init__(text)
        self._sort_order_getter = sort_order_getter

    def __lt__(self, other):
        if not isinstance(other, QTableWidgetItem):
            return super().__lt__(other)
        self_pinned = bool(self.data(Qt.UserRole + 2))
        other_pinned = bool(other.data(Qt.UserRole + 2))
        if self_pinned != other_pinned:
            return self_pinned

        order = self._sort_order_getter() if self._sort_order_getter else Qt.AscendingOrder
        self_key = ((self.text() or "").casefold(), self.text() or "")
        other_key = ((other.text() or "").casefold(), other.text() or "")
        if order == Qt.DescendingOrder:
            return self_key > other_key
        return self_key < other_key


class _PinnedInfoRowDelegate(QStyledItemDelegate):
    """Pinta el acento azul de fila fijada sobre el fondo definido por QSS."""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        is_pinned = bool(index.sibling(index.row(), 1).data(Qt.UserRole + 2))
        if not is_pinned:
            return

        painter.save()
        if not (option.state & QStyle.State_Selected):
            painter.fillRect(option.rect, QColor(59, 130, 246, 22))
        if index.column() == 0:
            bar_rect = QRect(option.rect.x(), option.rect.y(), 3, option.rect.height())
            painter.fillRect(bar_rect, QColor("#3b82f6"))
        painter.restore()

class ProjectInfoTab(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.current_project_name = ""
        self.info_layout = QVBoxLayout()
        self.info_layout.setContentsMargins(15, 15, 15, 15)
        self.info_layout.setSpacing(8)

        self.project_name_label = QLabel()
        self.project_name_label.setFixedHeight(26)
        self.project_name_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.project_name_label.setStyleSheet("margin: 0px; padding: 0px;")
        self.info_layout.addWidget(self.project_name_label)


        buttons_layout = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("search_by_key"))
        self.search_input.addAction(
            get_fa_icon("magnifying-glass", color="#9cdcfe", size=14),
            QLineEdit.LeadingPosition,
        )
        self.search_input.returnPressed.connect(self.search_info)
        buttons_layout.addWidget(self.search_input)

        self.category_filter = QComboBox()
        self.category_filter.addItem(tr("all_categories"))
        self.category_filter.setMinimumWidth(185)
        self.category_filter.currentIndexChanged.connect(self.search_info)
        buttons_layout.addWidget(self.category_filter)

        self.info_layout.addLayout(buttons_layout)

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

        self.info_layout.addWidget(self.selection_bar)

        self.confirmation_widget = QWidget()
        self.confirmation_widget.setVisible(False)
        confirm_layout = QHBoxLayout(self.confirmation_widget)
        confirm_layout.setContentsMargins(0, 5, 0, 5)
        
        self.confirm_label = QLabel("")
        self.confirm_label.setStyleSheet("color: #e74c3c; font-weight: bold;")
        
        self.confirm_yes_btn = QPushButton(tr("btn_yes_delete"))
        self.confirm_yes_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_yes_btn.setStyleSheet("background-color: #e74c3c; color: white; padding: 5px 12px; border: none; border-radius: 4px; font-weight: bold;")
        self.confirm_yes_btn.clicked.connect(self.confirm_deletion)
        
        self.confirm_no_btn = QPushButton(tr("btn_cancel"))
        self.confirm_no_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_no_btn.setStyleSheet("padding: 5px 12px;")
        self.confirm_no_btn.clicked.connect(self.cancel_deletion)
        
        confirm_layout.addWidget(self.confirm_label)
        confirm_layout.addWidget(self.confirm_yes_btn)
        confirm_layout.addWidget(self.confirm_no_btn)
        confirm_layout.addStretch()
        
        self.info_layout.addWidget(self.confirmation_widget)
        
        self.row_to_delete = -1
        self.rows_to_delete = []
        self._confirm_mode = None
        self._confirm_key_text = ""
        self._confirm_count = 0

        self.info_form_layout = QHBoxLayout()
        self.info_name_input = QLineEdit()
        self.info_name_input.setPlaceholderText("key")
        self.info_value_input = QLineEdit()
        self.info_value_input.setPlaceholderText("value")
        
        self.action_selector = QComboBox()
        self.action_selector.setIconSize(QSize(14, 14))
        self.action_selector.addItem(get_fa_icon("ban", color="#9cdcfe", size=14), tr("action_none"))
        self.action_selector.addItem(get_fa_icon("terminal", color="#9cdcfe", size=14), tr("action_terminal"))
        self.action_selector.addItem(get_fa_icon("globe", color="#9cdcfe", size=14), tr("action_browser"))
        self.action_selector.setMinimumWidth(155)

        self.add_info_button = QPushButton("Add")
        self.add_info_button.clicked.connect(self.add_project_info)
        
        self.info_form_layout.addWidget(self.info_name_input)
        self.info_form_layout.addWidget(self.info_value_input)
        self.info_form_layout.addWidget(self.action_selector)
        self.info_form_layout.addWidget(self.add_info_button)
        self.info_layout.addLayout(self.info_form_layout)

        self._sort_order = Qt.AscendingOrder
        self.additional_info_table = QTableWidget(0, 4)
        self.additional_info_table.setHorizontalHeaderLabels(["", tr("table_key"), tr("table_value"), tr("table_actions")])
        header = self.additional_info_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        self.additional_info_table.setColumnWidth(0, 38)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        self.additional_info_table.setAlternatingRowColors(True)
        self.additional_info_table.verticalHeader().setVisible(False)
        self.additional_info_table.setEditTriggers(QAbstractItemView.AllEditTriggers)
        self.additional_info_table.setSortingEnabled(False)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setSortIndicator(1, Qt.AscendingOrder)
        header.sectionClicked.connect(self._on_header_section_clicked)
        self.additional_info_table.setItemDelegate(_PinnedInfoRowDelegate(self.additional_info_table))
        
        self.additional_info_table.cellClicked.connect(self._on_table_cell_clicked)
        
        # Sort indicator shown by default on Key column
        self.update_sort_indicator(1, Qt.AscendingOrder)

        self.info_layout.addWidget(self.additional_info_table)

        self.setLayout(self.info_layout)
        self.set_editing_enabled(False)


    def update_project_name(self, name):
        """Actualiza el encabezado contextual con el nombre del proyecto."""
        self.current_project_name = name or ""
        self.project_name_label.setText(format_project_header(self.current_project_name))

    def retranslate_ui(self):
        self.update_project_name(self.current_project_name)
        self.search_input.setPlaceholderText(tr("search_by_key"))
        if self.category_filter.count() > 0:
            self.category_filter.setItemText(0, tr("all_categories"))

        self.select_all_checkbox.setText(tr("select_all"))
        self.confirm_yes_btn.setText(tr("btn_yes_delete"))
        self.confirm_no_btn.setText(tr("btn_cancel"))
        self._update_selection_controls()
        if self.confirmation_widget.isVisible():
            self._update_confirm_label()

        header = self.additional_info_table.horizontalHeader()
        self.update_sort_indicator(
            header.sortIndicatorSection(), header.sortIndicatorOrder()
        )

        current_idx = self.action_selector.currentIndex()
        self.action_selector.blockSignals(True)
        self.action_selector.clear()
        self.action_selector.addItem(get_fa_icon("ban", color="#9cdcfe", size=14), tr("action_none"))
        self.action_selector.addItem(get_fa_icon("terminal", color="#9cdcfe", size=14), tr("action_terminal"))
        self.action_selector.addItem(get_fa_icon("globe", color="#9cdcfe", size=14), tr("action_browser"))
        self.action_selector.setCurrentIndex(max(0, min(current_idx, 2)))
        self.action_selector.blockSignals(False)

        for row in range(self.additional_info_table.rowCount()):
            key_item = self.additional_info_table.item(row, 1)
            value_item = self.additional_info_table.item(row, 2)
            actions_widget = self.additional_info_table.cellWidget(row, 3)
            if not actions_widget:
                continue
            pinned = bool(key_item.data(Qt.UserRole + 2)) if key_item else False
            revealed = bool(value_item.data(Qt.UserRole + 2)) if value_item else False
            for btn in actions_widget.findChildren(QPushButton):
                role = btn.property("mau_role")
                if role == "pin":
                    btn.setToolTip(tr("unpin_info") if pinned else tr("pin_info"))
                elif role == "copy":
                    btn.setToolTip(tr("copy_tooltip"))
                elif role == "reveal":
                    btn.setToolTip(tr("hide_secret") if revealed else tr("reveal_secret"))

    def _get_sort_order(self):
        return self._sort_order

    @Slot(int)
    def _on_header_section_clicked(self, logical_index):
        header = self.additional_info_table.horizontalHeader()
        if logical_index != 1:
            header.setSortIndicator(1, self._sort_order)
            self.update_sort_indicator(1, self._sort_order)
            return

        self._sort_order = (
            Qt.DescendingOrder
            if self._sort_order == Qt.AscendingOrder
            else Qt.AscendingOrder
        )
        header.setSortIndicator(1, self._sort_order)
        self.update_sort_indicator(1, self._sort_order)
        self._sort_info_table()
        self.search_info()

    def _sort_info_table(self):
        if self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self.additional_info_table.sortItems(1, Qt.AscendingOrder)
        header = self.additional_info_table.horizontalHeader()
        header.setSortIndicator(1, self._sort_order)
        self.update_sort_indicator(1, self._sort_order)
        self._update_selection_controls()

    def update_project_info(self, name, description, info):
        self.update_project_name(name)
        self.cancel_deletion()
        self.clear_table()
        info_dict = info if isinstance(info, dict) else {}
        for key, info_item in info_dict.items():
            value = info_item["value"] if isinstance(info_item, dict) else info_item
            category = ""
            action = "none"
            is_secret = False
            pinned = False
            if isinstance(info_item, dict):
                category = info_item.get("category", "")
                action = info_item.get("action")
                if not action and info_item.get("terminal"):
                    action = "terminal"
                is_secret = bool(info_item.get("is_secret", False))
                pinned = bool(info_item.get("pinned", False))
            self.add_info_item(key, value, action, category, is_secret=is_secret, pinned=pinned)
        
        self._sort_info_table()
        self._update_selection_controls()

    @Slot(int, Qt.SortOrder)
    def update_sort_indicator(self, logicalIndex, order):
        if logicalIndex == 1:
            arrow = "   ▲" if order == Qt.AscendingOrder else "   ▼"
            self.additional_info_table.setHorizontalHeaderLabels([
                "", f"{tr('table_key')}{arrow}", tr("table_value"), tr("table_actions")
            ])
        else:
            self.additional_info_table.setHorizontalHeaderLabels([
                "", tr("table_key"), tr("table_value"), tr("table_actions")
            ])

    def clear_table(self):
        self.cancel_deletion()
        self.additional_info_table.setRowCount(0)
        self._update_selection_controls()

    def _create_row_checkbox(self):
        container = QWidget()
        container.setStyleSheet("background: transparent;")
        cb_layout = QHBoxLayout(container)
        cb_layout.setContentsMargins(0, 0, 0, 0)
        cb_layout.setAlignment(Qt.AlignCenter)
        checkbox = VisibleCheckBox()
        checkbox.setCursor(Qt.PointingHandCursor)
        checkbox.toggled.connect(self._on_row_checkbox_toggled)
        cb_layout.addWidget(checkbox)
        return container

    def _get_row_checkbox(self, row):
        container = self.additional_info_table.cellWidget(row, 0)
        if container is None:
            return None
        return container.findChild(QCheckBox)

    def _get_checked_rows(self, visible_only=True):
        checked = []
        for row in range(self.additional_info_table.rowCount()):
            if visible_only and self.additional_info_table.isRowHidden(row):
                continue
            cb = self._get_row_checkbox(row)
            if cb is not None and cb.isChecked():
                checked.append(row)
        return checked

    def _update_selection_controls(self):
        visible_count = 0
        checked_count = 0
        for row in range(self.additional_info_table.rowCount()):
            if self.additional_info_table.isRowHidden(row):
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
        self.delete_selected_btn.setIcon(
            get_fa_icon("trash", color="#e74c3c", size=13)
        )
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

    @Slot(bool)
    def _on_row_checkbox_toggled(self, _checked):
        if self._confirm_mode == "bulk" and self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    @Slot(bool)
    def _on_select_all_clicked(self, checked):
        for row in range(self.additional_info_table.rowCount()):
            if self.additional_info_table.isRowHidden(row):
                continue
            cb = self._get_row_checkbox(row)
            if cb is not None:
                cb.blockSignals(True)
                cb.setChecked(checked)
                cb.blockSignals(False)
        if self._confirm_mode == "bulk" and self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    def _apply_key_pin_style(self, key_item, pinned):
        is_pinned = bool(pinned)
        font = key_item.font()
        font.setBold(is_pinned)
        key_item.setFont(font)
        key_item.setIcon(
            get_fa_icon("thumbtack", color="#3b82f6", size=13) if is_pinned else QIcon()
        )

    def _update_pin_button(self, pin_btn, pinned):
        is_pinned = bool(pinned)
        if is_pinned:
            color = "#3b82f6"
        else:
            is_dark = getattr(self.main_window, "_dark_theme", True)
            color = "#94a3b8" if is_dark else "#64748b"
        pin_btn.setIcon(get_fa_icon("thumbtack", color=color, size=14))
        pin_btn.setToolTip(tr("unpin_info") if is_pinned else tr("pin_info"))

    def _refresh_pin_buttons(self):
        try:
            row_count = self.additional_info_table.rowCount()
        except RuntimeError:
            return
        for row in range(row_count):
            key_item = self.additional_info_table.item(row, 1)
            actions_widget = self.additional_info_table.cellWidget(row, 3)
            if not key_item or not actions_widget:
                continue
            pinned = bool(key_item.data(Qt.UserRole + 2))
            for btn in actions_widget.findChildren(QPushButton):
                if btn.property("mau_role") == "pin":
                    self._update_pin_button(btn, pinned)

    def changeEvent(self, event):
        if event.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange, QEvent.StyleChange):
            self._refresh_pin_buttons()
            QTimer.singleShot(0, self._refresh_pin_buttons)
        super().changeEvent(event)

    def _toggle_pin_row(self, key_item, pin_btn):
        if key_item is None:
            return
        new_pinned = not bool(key_item.data(Qt.UserRole + 2))
        key_item.setData(Qt.UserRole + 2, new_pinned)

        if not hasattr(self.main_window, "current_project_info") or not isinstance(self.main_window.current_project_info, dict):
            self.main_window.current_project_info = {}
        info = self.main_window.current_project_info

        display_key = key_item.text()
        orig_key = key_item.data(Qt.UserRole)
        if orig_key in info:
            target_key = orig_key
        elif display_key in info:
            target_key = display_key
        else:
            target_key = display_key or orig_key

        if target_key:
            existing = info.get(target_key)
            if isinstance(existing, dict):
                existing["pinned"] = new_pinned
            elif existing is not None:
                info[target_key] = {
                    "value": existing,
                    "action": "none",
                    "category": key_item.data(Qt.UserRole + 1) or "",
                    "is_secret": False,
                    "pinned": new_pinned,
                }
            else:
                row = self.additional_info_table.row(key_item)
                value_item = self.additional_info_table.item(row, 2) if row >= 0 else None
                val = value_item.data(Qt.UserRole) if value_item is not None else ""
                is_sec = bool(value_item.data(Qt.UserRole + 1)) if value_item is not None else False
                info[target_key] = {
                    "value": val,
                    "action": "none",
                    "category": key_item.data(Qt.UserRole + 1) or "",
                    "is_secret": is_sec,
                    "pinned": new_pinned,
                }

        if hasattr(self.main_window, "db") and getattr(self.main_window, "current_project_id", None) is not None:
            p_id = self.main_window.current_project_id
            if isinstance(p_id, str):
                p_id = ObjectId(p_id)
            self.main_window.db.projects.update_one(
                {"_id": p_id},
                {"$set": {"info": info}},
            )

        self._apply_key_pin_style(key_item, new_pinned)
        self._update_pin_button(pin_btn, new_pinned)
        self._sort_info_table()
        self.search_info()
        self.additional_info_table.viewport().update()

        if hasattr(self.main_window, "statusBar"):
            shown_key = display_key or str(orig_key or "")
            status_key = "info_pinned_status" if new_pinned else "info_unpinned_status"
            self.main_window.statusBar().showMessage(
                tr(status_key).format(key=shown_key), 2500
            )

    def add_info_item(self, key, value, action=None, category="", is_secret=False, pinned=False):
        row_position = self.additional_info_table.rowCount()
        self.additional_info_table.insertRow(row_position)

        select_item = QTableWidgetItem("")
        select_item.setFlags(Qt.ItemIsEnabled)
        self.additional_info_table.setItem(row_position, 0, select_item)
        self.additional_info_table.setCellWidget(row_position, 0, self._create_row_checkbox())
        
        key_item = _SortableInfoKeyItem(key, self._get_sort_order)
        key_item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
        key_item.setData(Qt.UserRole, key)            # key original (para edición)
        key_item.setData(Qt.UserRole + 1, category)  # categoría asignada
        key_item.setData(Qt.UserRole + 2, bool(pinned))
        self._apply_key_pin_style(key_item, bool(pinned))
        self.additional_info_table.setItem(row_position, 1, key_item)
        
        value_item = QTableWidgetItem(SECRET_MASK if is_secret else value)
        value_item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
        value_item.setData(Qt.UserRole, value)
        value_item.setData(Qt.UserRole + 1, bool(is_secret))
        value_item.setData(Qt.UserRole + 2, False)
        self.additional_info_table.setItem(row_position, 2, value_item)
        
        actions_widget = QWidget()
        actions_layout = QHBoxLayout()
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(1)
        actions_widget.setLayout(actions_layout)

        pin_btn = QPushButton()
        pin_btn.setProperty("mau_role", "pin")
        pin_btn.setMaximumSize(24, 24)
        pin_btn.setIconSize(QSize(14, 14))
        pin_btn.setCursor(Qt.PointingHandCursor)
        pin_btn.setFocusPolicy(Qt.NoFocus)
        self._update_pin_button(pin_btn, bool(pinned))
        pin_btn.clicked.connect(
            lambda checked=False, item=key_item, btn=pin_btn: self._toggle_pin_row(item, btn)
        )
        actions_layout.addWidget(pin_btn)

        if is_secret:
            reveal_btn = QPushButton()
            reveal_btn.setProperty("mau_role", "reveal")
            reveal_btn.setIcon(get_fa_icon("eye", color="#9cdcfe", size=14))
            reveal_btn.setIconSize(QSize(14, 14))
            reveal_btn.setMaximumSize(24, 24)
            reveal_btn.setCursor(Qt.PointingHandCursor)
            reveal_btn.setToolTip(tr("reveal_secret"))
            reveal_btn.clicked.connect(
                lambda checked=False, item=value_item, btn=reveal_btn: self._toggle_secret_row(item, btn)
            )
            actions_layout.addWidget(reveal_btn)

        copy_button = QPushButton()
        copy_button.setProperty("mau_role", "copy")
        copy_button.setIcon(QIcon(get_resource_path("assets/icons/icon_copy.png")))
        copy_button.setMaximumSize(24, 24)
        copy_button.setCursor(Qt.PointingHandCursor)
        copy_button.setToolTip(tr("copy_tooltip"))
        copy_button.clicked.connect(
            lambda checked=False, k_item=key_item, item=value_item: self.copy_to_clipboard(
                k_item.text(), item.data(Qt.UserRole)
            )
        )
        actions_layout.addWidget(copy_button)

        save_button = QPushButton()
        save_button.setIcon(QIcon(get_resource_path("assets/icons/save.png")))
        save_button.setMaximumSize(24, 24)
        save_button.clicked.connect(self.on_save_clicked)
        actions_layout.addWidget(save_button)

        if action == "terminal":
            term_btn = QPushButton()
            term_btn.setIcon(QIcon(get_resource_path("assets/icons/terminal.png")))
            if not os.path.exists(get_resource_path("assets/icons/terminal.png")):
                term_btn.setText(">_")
            term_btn.setMaximumSize(24, 24)
            term_btn.setToolTip("Run Terminal")
            term_btn.clicked.connect(lambda v=value: open_system_terminal(v))
            actions_layout.addWidget(term_btn)
        elif action == "browser":
            web_btn = QPushButton()
            web_btn.setIcon(QIcon(get_resource_path("assets/icons/browser.png")))
            if not os.path.exists(get_resource_path("assets/icons/browser.png")):
                web_btn.setIcon(get_fa_icon("globe", color="#9cdcfe", size=14))
            web_btn.setMaximumSize(24, 24)
            web_btn.setToolTip("Open Browser")
            web_btn.clicked.connect(lambda v=value: open_browser(v))
            actions_layout.addWidget(web_btn)

        self.additional_info_table.setCellWidget(row_position, 3, actions_widget)

    def _toggle_secret_row(self, value_item, reveal_btn):
        """Muestra u oculta el valor real de una fila secreta."""
        if not value_item.data(Qt.UserRole + 1):
            return

        is_revealed = bool(value_item.data(Qt.UserRole + 2))
        real_value = value_item.data(Qt.UserRole) or ""

        if is_revealed:
            value_item.setText(SECRET_MASK)
            value_item.setData(Qt.UserRole + 2, False)
            reveal_btn.setIcon(get_fa_icon("eye", color="#9cdcfe", size=14))
            reveal_btn.setToolTip(tr("reveal_secret"))
        else:
            value_item.setText(real_value)
            value_item.setData(Qt.UserRole + 2, True)
            reveal_btn.setIcon(get_fa_icon("eye-slash", color="#9cdcfe", size=14))
            reveal_btn.setToolTip(tr("hide_secret"))

    def _update_confirm_label(self):
        if self._confirm_mode == "single":
            self.confirm_label.setText(
                tr("confirm_delete_record").format(key=self._confirm_key_text)
            )
        elif self._confirm_mode == "bulk":
            self.confirm_label.setText(
                tr("confirm_delete_selected_records").format(count=self._confirm_count)
            )

    @Slot()
    def on_delete_selected_clicked(self):
        checked_rows = self._get_checked_rows(visible_only=True)
        if not checked_rows:
            return
        self.row_to_delete = -1
        self.rows_to_delete = checked_rows
        if len(checked_rows) == 1:
            key_item = self.additional_info_table.item(checked_rows[0], 1)
            self._confirm_mode = "single"
            self._confirm_key_text = key_item.text() if key_item else ""
            self._confirm_count = 1
        else:
            self._confirm_mode = "bulk"
            self._confirm_key_text = ""
            self._confirm_count = len(checked_rows)
        self._update_confirm_label()
        self.confirmation_widget.setVisible(True)

    @Slot()
    def confirm_deletion(self):
        if self.rows_to_delete:
            self.delete_rows(self.rows_to_delete)
        elif self.row_to_delete >= 0:
            self.delete_rows([self.row_to_delete])
        self.cancel_deletion()

    @Slot()
    def cancel_deletion(self):
        self.row_to_delete = -1
        self.rows_to_delete = []
        self._confirm_mode = None
        self._confirm_key_text = ""
        self._confirm_count = 0
        self.confirmation_widget.setVisible(False)

    @Slot()
    def on_save_clicked(self):
        button = self.sender()
        if button:
            from PySide6.QtCore import QPoint
            pos = button.mapTo(self.additional_info_table.viewport(), QPoint(0, 0))
            index = self.additional_info_table.indexAt(pos)
            if index.isValid():
                self.save_row(index.row())

    @Slot()
    def save_row(self, row_position):
        key_item = self.additional_info_table.item(row_position, 1)
        value_item = self.additional_info_table.item(row_position, 2)
        
        if key_item and value_item:
            old_key = key_item.data(Qt.UserRole)  # Get the original key before editing
            new_key = key_item.text()
            pinned = bool(key_item.data(Qt.UserRole + 2))
            is_secret = bool(value_item.data(Qt.UserRole + 1))
            is_revealed = bool(value_item.data(Qt.UserRole + 2))
            if is_secret and not is_revealed:
                # No sobrescribir el secreto con la máscara visible
                value = value_item.data(Qt.UserRole) or ""
            else:
                value = value_item.text()
                value_item.setData(Qt.UserRole, value)

            # Ensure that current_project_info exists
            if not hasattr(self.main_window, 'current_project_info') or not isinstance(self.main_window.current_project_info, dict):
                self.main_window.current_project_info = {}

            if old_key != new_key:  # If the key has changed
                # Update the project dictionary
                if old_key in self.main_window.current_project_info:
                    info_item = self.main_window.current_project_info.pop(old_key)
                    if isinstance(info_item, dict):
                        info_item["value"] = value
                        info_item["pinned"] = pinned
                        self.main_window.current_project_info[new_key] = info_item
                    else:
                        self.main_window.current_project_info[new_key] = {
                            "value": value,
                            "action": "none",
                            "category": key_item.data(Qt.UserRole + 1) or "",
                            "is_secret": is_secret,
                            "pinned": pinned,
                        }
                else:
                    self.main_window.current_project_info[new_key] = {
                        "value": value,
                        "action": "none",
                        "category": key_item.data(Qt.UserRole + 1) or "",
                        "is_secret": is_secret,
                        "pinned": pinned,
                    }
            else:
                # Si el key no ha cambiado, solo actualiza el valor
                info_item = self.main_window.current_project_info.get(new_key)
                if isinstance(info_item, dict):
                    info_item["value"] = value
                    info_item["pinned"] = pinned
                else:
                    self.main_window.current_project_info[new_key] = {
                        "value": value,
                        "action": "none",
                        "category": key_item.data(Qt.UserRole + 1) or "",
                        "is_secret": is_secret,
                        "pinned": pinned,
                    }

            if hasattr(self.main_window, "db") and getattr(self.main_window, "current_project_id", None) is not None:
                projects_collection = self.main_window.db.projects
                p_id = self.main_window.current_project_id
                if isinstance(p_id, str):
                    p_id = ObjectId(p_id)

                projects_collection.update_one(
                    {"_id": p_id},
                    {"$set": {
                        "info": self.main_window.current_project_info
                    }}
                )

            key_item.setData(Qt.UserRole, new_key)
            if old_key != new_key:
                self._sort_info_table()
                self.search_info()
            if hasattr(self.main_window, "statusBar"):
                self.main_window.statusBar().showMessage(f"Key '{new_key}' saved successfully!", 2000)

    @Slot()
    def enable_editing(self):
        self.set_editing_enabled(True)

    def set_editing_enabled(self, enabled):
        self.info_name_input.setVisible(enabled)
        self.info_value_input.setVisible(enabled)
        self.action_selector.setVisible(enabled)
        self.add_info_button.setVisible(enabled)

    @Slot()
    def search_info(self):
        search_key = self.search_input.text().lower()
        filter_by_cat = self.category_filter.currentIndex() > 0
        selected_cat = self.category_filter.currentText() if filter_by_cat else ""

        for row in range(self.additional_info_table.rowCount()):
            key_item = self.additional_info_table.item(row, 1)
            key_match = (not search_key) or (key_item and search_key in key_item.text().lower())

            if filter_by_cat:
                stored_cat = key_item.data(Qt.UserRole + 1) if key_item else ""
                cat_match = (stored_cat == selected_cat)
            else:
                cat_match = True

            if key_match and cat_match:
                self.additional_info_table.showRow(row)
            else:
                cb = self._get_row_checkbox(row)
                if cb is not None and cb.isChecked():
                    cb.blockSignals(True)
                    cb.setChecked(False)
                    cb.blockSignals(False)
                self.additional_info_table.hideRow(row)

        if self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    @Slot()
    def clear_search(self):
        self.search_input.clear()
        self.category_filter.setCurrentIndex(0)
        for row in range(self.additional_info_table.rowCount()):
            self.additional_info_table.showRow(row)
        self._update_selection_controls()

    def update_categories_filter(self, categories: list):
        """
        Update the combo filter with the project categories.
        """
        prev_cat = self.category_filter.currentText()
        was_filtered = self.category_filter.currentIndex() > 0

        self.category_filter.blockSignals(True)
        self.category_filter.clear()
        self.category_filter.addItem(tr("all_categories"))
        sorted_cats = sorted(categories)
        for cat in sorted_cats:
            self.category_filter.addItem(cat)
        if was_filtered and prev_cat in sorted_cats:
            self.category_filter.setCurrentText(prev_cat)
        else:
            self.category_filter.setCurrentIndex(0)
        self.category_filter.blockSignals(False)

    @Slot()
    def change_icon(self):
        icon_path, _ = QFileDialog.getOpenFileName(self, "Seleccionar Icono", "", "Imágenes PNG (*.png);;Imágenes GIF (*.gif);;Imágenes WebP (*.webp)")
        if icon_path:
            stored_path = make_relative_path(icon_path)
            self.main_window.current_project_item.setIcon(QIcon(icon_path))
            projects_collection = self.main_window.db.projects
            
            p_id = self.main_window.current_project_id
            if isinstance(p_id, str): p_id = ObjectId(p_id)

            result = projects_collection.update_one(
                {"_id": p_id},
                {"$set": {"icon_path": stored_path}}
            )
            print(f"Icon path updated: {result.modified_count} document(s) modified.")     

    @Slot()
    def add_project_info(self):
        name = self.info_name_input.text()
        value = self.info_value_input.text()

        if name and value:
            idx = self.action_selector.currentIndex()
            action_type = [None, "terminal", "browser"][idx]
            
            info_data = {"value": value, "action": action_type, "category": "", "pinned": False}
            if not hasattr(self.main_window, "current_project_info") or not isinstance(self.main_window.current_project_info, dict):
                self.main_window.current_project_info = {}
            self.main_window.current_project_info[name] = info_data
            
            self.add_info_item(name, value, action_type, "", pinned=False)
            self._sort_info_table()
            self.search_info()
            self._update_selection_controls()

            if hasattr(self.main_window, "db") and getattr(self.main_window, "current_project_id", None) is not None:
                projects_collection = self.main_window.db.projects
                p_id = self.main_window.current_project_id
                if isinstance(p_id, str):
                    p_id = ObjectId(p_id)

                projects_collection.update_one(
                    {"_id": p_id},
                    {"$set": {
                        "info": self.main_window.current_project_info
                    }}
                )

            self.info_name_input.clear()
            self.info_value_input.clear()
            self.action_selector.setCurrentIndex(0)

    @Slot(str, str)
    def copy_to_clipboard(self, key, value):
        clipboard = QApplication.clipboard()
        clipboard.setText(value)
        message = tr("copied_key_success").format(key=key)
        if hasattr(self.main_window, "show_snackbar"):
            self.main_window.show_snackbar(message, 2500)
        elif hasattr(self.main_window, 'statusBar'):
            self.main_window.statusBar().showMessage(message, 2000)

    @Slot()
    def delete_row(self, row_position):
        self.delete_rows([row_position])

    def delete_rows(self, row_positions):
        rows = sorted(
            {r for r in row_positions if 0 <= r < self.additional_info_table.rowCount()},
            reverse=True,
        )
        if not rows:
            return

        info = getattr(self.main_window, "current_project_info", {})
        if not isinstance(info, dict):
            info = {}

        deleted_keys = []
        for row in rows:
            key_item = self.additional_info_table.item(row, 1)
            if key_item:
                display_key = key_item.text()
                orig_key = key_item.data(Qt.UserRole)
                if display_key in info:
                    del info[display_key]
                elif orig_key in info:
                    del info[orig_key]
                deleted_keys.append(display_key or str(orig_key or ""))
            self.additional_info_table.removeRow(row)

        if hasattr(self.main_window, "db") and getattr(self.main_window, "current_project_id", None) is not None:
            projects_collection = self.main_window.db.projects
            p_id = self.main_window.current_project_id
            if isinstance(p_id, str):
                p_id = ObjectId(p_id)
            projects_collection.update_one(
                {"_id": p_id},
                {"$set": {"info": info}},
            )

        categories = sorted({
            v.get("category", "")
            for v in info.values()
            if isinstance(v, dict) and v.get("category", "")
        })
        self.update_categories_filter(categories)
        self.search_info()

        if hasattr(self.main_window, "project_tab"):
            self.main_window.project_tab.update_additional_info_table()
            self.main_window.project_tab._refresh_category_selector()

        self._update_selection_controls()

        if hasattr(self.main_window, "statusBar"):
            if len(deleted_keys) == 1:
                msg = tr("record_deleted_key").format(key=deleted_keys[0])
            else:
                msg = tr("records_deleted_count").format(count=len(deleted_keys))
            self.main_window.statusBar().showMessage(msg, 2500)
