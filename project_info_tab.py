from PySide6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QLineEdit, QHBoxLayout, QPushButton, QScrollArea, 
                               QCompleter, QTableWidget, QTableWidgetItem, QHeaderView, QFrame, QApplication, QFileDialog, QAbstractItemView, QCheckBox, QComboBox)
from PySide6.QtCore import Slot, Qt, QSize
from PySide6.QtGui import QIcon, QClipboard
import json, sys, os
from bson.objectid import ObjectId
from utils import (SECRET_MASK, format_project_header, get_fa_icon, get_resource_path,
                   make_relative_path, open_system_terminal, open_browser, is_windows)
from i18n import tr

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

        self.confirmation_widget = QWidget()
        self.confirmation_widget.setVisible(False)
        confirm_layout = QHBoxLayout(self.confirmation_widget)
        confirm_layout.setContentsMargins(0, 5, 0, 5)
        
        self.confirm_label = QLabel("Are you sure delete this record?")
        self.confirm_label.setStyleSheet("color: #e74c3c; font-weight: bold;")
        
        self.confirm_yes_btn = QPushButton("Delete")
        self.confirm_yes_btn.setStyleSheet("background-color: #e74c3c; color: white; padding: 5px 10px;")
        self.confirm_yes_btn.clicked.connect(self.confirm_deletion)
        
        self.confirm_no_btn = QPushButton("Cancel")
        self.confirm_no_btn.setStyleSheet("padding: 5px 10px;")
        self.confirm_no_btn.clicked.connect(self.cancel_deletion)
        
        confirm_layout.addWidget(self.confirm_label)
        confirm_layout.addWidget(self.confirm_yes_btn)
        confirm_layout.addWidget(self.confirm_no_btn)
        confirm_layout.addStretch()
        
        self.info_layout.addWidget(self.confirmation_widget)
        
        self.row_to_delete = -1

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

        self.additional_info_table = QTableWidget(0, 3)
        self.additional_info_table.setHorizontalHeaderLabels(["Key", "Value", "Actions"])
        self.additional_info_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.additional_info_table.setAlternatingRowColors(True)
        self.additional_info_table.verticalHeader().setVisible(False)
        self.additional_info_table.setEditTriggers(QAbstractItemView.AllEditTriggers)
        self.additional_info_table.setSortingEnabled(True)
        
        self.additional_info_table.horizontalHeader().sortIndicatorChanged.connect(self.update_sort_indicator)
        
        # Sort indicator shown by default
        self.update_sort_indicator(0, Qt.AscendingOrder)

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

    def update_project_info(self, name, description, info):
        self.update_project_name(name)
        self.additional_info_table.setSortingEnabled(False)
        self.clear_table()
        info_dict = info if isinstance(info, dict) else {}
        for key, info_item in info_dict.items():
            value = info_item["value"] if isinstance(info_item, dict) else info_item
            category = ""
            action = "none"
            is_secret = False
            if isinstance(info_item, dict):
                category = info_item.get("category", "")
                action = info_item.get("action")
                if not action and info_item.get("terminal"):
                    action = "terminal"
                is_secret = bool(info_item.get("is_secret", False))
            self.add_info_item(key, value, action, category, is_secret=is_secret)
        
        self.additional_info_table.setSortingEnabled(True)
        self.additional_info_table.sortItems(0, Qt.AscendingOrder)

    @Slot(int, Qt.SortOrder)
    def update_sort_indicator(self, logicalIndex, order):
        if logicalIndex == 0:
            arrow = "   ▲" if order == Qt.AscendingOrder else "   ▼"
            self.additional_info_table.setHorizontalHeaderLabels([
                f"{tr('table_key')}{arrow}", tr("table_value"), tr("table_actions")
            ])
        else:
            self.additional_info_table.setHorizontalHeaderLabels([
                tr("table_key"), tr("table_value"), tr("table_actions")
            ])

    def clear_table(self):
        self.additional_info_table.setRowCount(0)

    def add_info_item(self, key, value, action=None, category="", is_secret=False):
        row_position = self.additional_info_table.rowCount()
        self.additional_info_table.insertRow(row_position)
        
        key_item = QTableWidgetItem(key)
        key_item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
        key_item.setData(Qt.UserRole, key)            # key original (para edición)
        key_item.setData(Qt.UserRole + 1, category)  # categoría asignada
        self.additional_info_table.setItem(row_position, 0, key_item)
        
        value_item = QTableWidgetItem(SECRET_MASK if is_secret else value)
        value_item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
        value_item.setData(Qt.UserRole, value)
        value_item.setData(Qt.UserRole + 1, bool(is_secret))
        value_item.setData(Qt.UserRole + 2, False)
        self.additional_info_table.setItem(row_position, 1, value_item)
        
        actions_widget = QWidget()
        actions_layout = QHBoxLayout()
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(1)
        actions_widget.setLayout(actions_layout)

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
            lambda checked=False, k=key, item=value_item: self.copy_to_clipboard(
                k, item.data(Qt.UserRole)
            )
        )
        actions_layout.addWidget(copy_button)

        delete_button = QPushButton()
        delete_button.setIcon(QIcon(get_resource_path("assets/icons/delete.png")))
        delete_button.setMaximumSize(24, 24)
        delete_button.clicked.connect(self.on_delete_clicked)
        actions_layout.addWidget(delete_button)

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

        self.additional_info_table.setCellWidget(row_position, 2, actions_widget)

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

    @Slot()
    def on_delete_clicked(self):
        button = self.sender()
        if button:
            from PySide6.QtCore import QPoint
            # Map point to the table's viewport for accurate index detection
            pos = button.mapTo(self.additional_info_table.viewport(), QPoint(0, 0))
            index = self.additional_info_table.indexAt(pos)
            if index.isValid():
                self.row_to_delete = index.row()
                key_item = self.additional_info_table.item(self.row_to_delete, 0)
                key_text = key_item.text() if key_item else "this record"
                self.confirm_label.setText(f"Are you sure delete {key_text}?")
                self.confirmation_widget.setVisible(True)

    @Slot()
    def confirm_deletion(self):
        if self.row_to_delete >= 0:
            self.delete_row(self.row_to_delete)
        self.cancel_deletion()

    @Slot()
    def cancel_deletion(self):
        self.row_to_delete = -1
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
        key_item = self.additional_info_table.item(row_position, 0)
        value_item = self.additional_info_table.item(row_position, 1)
        
        if key_item and value_item:
            old_key = key_item.data(Qt.UserRole)  # Get the original key before editing
            new_key = key_item.text()
            is_secret = bool(value_item.data(Qt.UserRole + 1))
            is_revealed = bool(value_item.data(Qt.UserRole + 2))
            if is_secret and not is_revealed:
                # No sobrescribir el secreto con la máscara visible
                value = value_item.data(Qt.UserRole) or ""
            else:
                value = value_item.text()
                value_item.setData(Qt.UserRole, value)

            # Ensure that current_project_info exists
            if not hasattr(self.main_window, 'current_project_info'):
                self.main_window.current_project_info = {}

            if old_key != new_key:  # If the key has changed
                # Update the project dictionary
                if old_key in self.main_window.current_project_info:
                    info_item = self.main_window.current_project_info.pop(old_key)
                    if isinstance(info_item, dict):
                        info_item["value"] = value
                        self.main_window.current_project_info[new_key] = info_item
                    else:
                        self.main_window.current_project_info[new_key] = {
                            "value": value, "action": "none", "is_secret": is_secret
                        }
                else:
                    self.main_window.current_project_info[new_key] = {
                        "value": value, "action": "none", "is_secret": is_secret
                    }
            else:
                # Si el key no ha cambiado, solo actualiza el valor
                info_item = self.main_window.current_project_info.get(new_key)
                if isinstance(info_item, dict):
                    info_item["value"] = value
                else:
                    self.main_window.current_project_info[new_key] = {
                        "value": value, "action": "none", "is_secret": is_secret
                    }

            projects_collection = self.main_window.db.projects
            p_id = self.main_window.current_project_id
            if isinstance(p_id, str): p_id = ObjectId(p_id)

            projects_collection.update_one(
                {"_id": p_id},
                {"$set": {
                    "info": self.main_window.current_project_info
                }}
            )

            key_item.setData(Qt.UserRole, new_key)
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
            key_item = self.additional_info_table.item(row, 0)
            key_match = (not search_key) or (key_item and search_key in key_item.text().lower())

            if filter_by_cat:
                stored_cat = key_item.data(Qt.UserRole + 1) if key_item else ""
                cat_match = (stored_cat == selected_cat)
            else:
                cat_match = True

            if key_match and cat_match:
                self.additional_info_table.showRow(row)
            else:
                self.additional_info_table.hideRow(row)

    @Slot()
    def clear_search(self):
        self.search_input.clear()
        self.category_filter.setCurrentIndex(0)
        for row in range(self.additional_info_table.rowCount()):
            self.additional_info_table.showRow(row)

    def update_categories_filter(self, categories: list):
        """
        Update the combo filter with the project categories.
        """
        self.category_filter.blockSignals(True)
        self.category_filter.clear()
        self.category_filter.addItem(tr("all_categories"))
        for cat in sorted(categories):
            self.category_filter.addItem(cat)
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
            
            info_data = {"value": value, "action": action_type, "category": ""}
            self.main_window.current_project_info[name] = info_data
            
            self.additional_info_table.setSortingEnabled(False)
            self.add_info_item(name, value, action_type, "")
            self.additional_info_table.setSortingEnabled(True)

            projects_collection = self.main_window.db.projects
            p_id = self.main_window.current_project_id
            if isinstance(p_id, str): p_id = ObjectId(p_id)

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
        key_item = self.additional_info_table.item(row_position, 0)
        if key_item:
            key = key_item.text()
            if key in self.main_window.current_project_info:
                del self.main_window.current_project_info[key]
            
            projects_collection = self.main_window.db.projects
            p_id = self.main_window.current_project_id
            if isinstance(p_id, str): p_id = ObjectId(p_id)

            projects_collection.update_one(
                {"_id": p_id},
                {"$set": {
                    "info": self.main_window.current_project_info
                }}
            )
            self.additional_info_table.removeRow(row_position)
            self.main_window.statusBar().showMessage(f"Key '{key}' deleted.", 2000)
