from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, 
                               QTextEdit, QLineEdit, QListWidget, QListWidgetItem, 
                               QMessageBox, QSplitter, QInputDialog, QStackedWidget, 
                               QRadioButton, QDialogButtonBox, QLabel, QDialog)
from PySide6.QtGui import (QFont, QTextCursor, Qt, QTextCharFormat)
from PySide6.QtCore import (Qt, Slot, QSize)

import os, markdown2
from utils import get_resource_path, clean_text_format, format_project_header, get_fa_icon
from i18n import tr
from emoji_picker import EmojiPicker
from todo_text_editor import TodoTextEditor

class NewNoteDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New Note")
        self.setFixedWidth(300)
        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("Note Name:"))
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Enter note name...")
        layout.addWidget(self.name_input)

        layout.addWidget(QLabel("Note Type:"))
        self.md_radio = QRadioButton("Markdown (.md)")
        self.txt_radio = QRadioButton("Rich Text (.txt)")
        self.md_radio.setChecked(True)
        layout.addWidget(self.md_radio)
        layout.addWidget(self.txt_radio)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, Qt.Horizontal, self)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def get_data(self):
        return self.name_input.text(), ".txt" if self.txt_radio.isChecked() else ".md"

class ProjectNoteTab(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.setObjectName("ProjectNoteTab")
        self.current_note_file = None
        self.current_project_name = ""
        self.project_id = None
        self.notes_dir = ""
        self.is_rich_text = False 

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

        self.explorer_group = QWidget()
        self.explorer_layout = QVBoxLayout(self.explorer_group)
        self.top_bar = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("search_note", "Search note..."))
        self.search_input.setFixedHeight(28)
        self.search_input.addAction(
            get_fa_icon("magnifying-glass", color="#9cdcfe", size=14),
            QLineEdit.LeadingPosition,
        )
        self.new_note_btn = QPushButton(tr("new_note", "New note"))
        self.new_note_btn.setIcon(get_fa_icon("file-lines", color="#9cdcfe", size=14))
        self.new_note_btn.setIconSize(QSize(14, 14))
        self.new_note_btn.setFixedHeight(28)
        self.top_bar.addWidget(self.search_input)
        self.top_bar.addWidget(self.new_note_btn)
        self.explorer_layout.addLayout(self.top_bar)
        
        self.notes_list_widget = QListWidget()
        self.notes_list_widget.setStyleSheet("QListWidget QLineEdit { padding: 0px; margin: 0px; height: 26px; }")
        self.notes_list_widget.itemClicked.connect(self.open_selected_note)
        self.notes_list_widget.itemChanged.connect(self.on_note_renamed)
        self.explorer_layout.addWidget(self.notes_list_widget)

        # Inline Confirmation Widget
        self.delete_confirm_widget = QWidget()
        self.delete_confirm_layout = QVBoxLayout(self.delete_confirm_widget)
        self.delete_confirm_layout.setContentsMargins(0, 0, 0, 0)
        
        self.delete_confirm_label = QLabel()
        self.delete_confirm_label.setWordWrap(True)
        self.delete_confirm_label.setStyleSheet("color: red; font-weight: bold;")
        self.delete_confirm_layout.addWidget(self.delete_confirm_label)

        button_layout = QHBoxLayout()
        self.confirm_btn = QPushButton("Yes, Delete")
        self.confirm_btn.setStyleSheet("background-color: #c0392b; color: white; font-weight: bold;")
        self.confirm_btn.clicked.connect(self.perform_delete)
        
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.cancel_delete)
        
        button_layout.addWidget(self.confirm_btn)
        button_layout.addWidget(self.cancel_btn)
        self.delete_confirm_layout.addLayout(button_layout)
        
        self.delete_confirm_widget.hide()
        self.explorer_layout.addWidget(self.delete_confirm_widget)

        self.editor_group = QWidget()
        self.editor_layout = QVBoxLayout(self.editor_group)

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
        self.clean_button.setToolTip("Clean Format")
        self.bold_btn = QPushButton("B")
        self.bold_btn.setToolTip("Bold")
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
        
        self.clean_button.setToolTip("Clean Format")

        self.format_btns = [
            self.emoji_btn,  self.clean_button, self.bold_btn, self.italic_btn, self.header_btn, 
            self.list_btn, self.link_btn, self.quote_btn, self.code_btn,
            self.code_btn
        ]

        for btn in self.format_btns: 
            btn.setFixedWidth(35) 
            if btn == self.list_btn: btn.setFixedWidth(40)
            btn.setEnabled(False) 

        # add buttons to toolbar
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

        # Stacked Widget
        self.stack = QStackedWidget()
        self.edit_area = TodoTextEditor() # Usamos TodoTextEditor para tener checkboxes en todas las notas
        self.edit_area.setPlaceholderText("Write your notes here... Use Markdown or formatting buttons!")
        self.edit_area.setStyleSheet("font-family: 'Consolas', 'Monaco', monospace; font-size: 14px; padding: 15px;")
        
        self.view_area = QTextEdit()
        self.view_area.setReadOnly(True)
        
        self.stack.addWidget(self.edit_area) 
        self.stack.addWidget(self.view_area) 
        self.editor_layout.addWidget(self.stack)

        # Splitter
        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.addWidget(self.explorer_group)
        self.splitter.addWidget(self.editor_group)
        self.splitter.setSizes([150, 400])
        self.main_layout.addWidget(self.splitter)
        
        # Connections
        self.new_note_btn.clicked.connect(self.create_new_note)
        self.clean_button.clicked.connect(lambda: clean_text_format(self.edit_area, self.save_current_note))
        self.search_input.textChanged.connect(self.filter_notes)
        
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
        """
        Handle Delete key press to delete selected note
        """
        if event.key() == Qt.Key_Delete:
            # Check if notes list has focus and an item is selected
            if self.notes_list_widget.hasFocus() and self.notes_list_widget.currentItem():
                self.delete_selected_note()
            else:
                super().keyPressEvent(event)
        else:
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
        self.new_note_btn.setIcon(get_fa_icon("file-lines", color="#9cdcfe", size=14))
        self.new_note_btn.setIconSize(QSize(14, 14))
        self.save_btn.setText(tr("btn_save", "Save"))
        self.save_btn.setIcon(get_fa_icon("floppy-disk", color="#9cdcfe", size=14))
        self.save_btn.setIconSize(QSize(14, 14))
        self.clean_button.setIcon(get_fa_icon("broom", color="#9cdcfe", size=14))
        self.clean_button.setIconSize(QSize(14, 14))
        self.link_btn.setIcon(get_fa_icon("link", color="#9cdcfe", size=14))
        self.link_btn.setIconSize(QSize(14, 14))
        self.quote_btn.setIcon(get_fa_icon("quote-left", color="#9cdcfe", size=14))
        self.quote_btn.setIconSize(QSize(14, 14))

    def set_project_id(self, project_id):
        self.project_id = str(project_id)
        self.notes_list_widget.clear()
        self.edit_area.clear()
        self.view_area.clear()
        self.current_note_file = None
        if project_id:
            self.setEnabled(True)
            self.notes_dir = os.path.join(self.main_window.storage_dir, self.project_id)
            if not os.path.exists(self.notes_dir):
                try: os.makedirs(self.notes_dir)
                except OSError: pass
            self.load_notes_from_dir()
        else:
            self.setEnabled(False)

    def load_notes_from_dir(self):
        self.notes_list_widget.clear()
        if os.path.exists(self.notes_dir):
            files = [f for f in os.listdir(self.notes_dir) if f.endswith(('.md', '.txt'))]
            for f in files:
                item = QListWidgetItem(f)
                item.setIcon(get_fa_icon("file-lines", color="#9cdcfe", size=14))
                item.setData(Qt.UserRole, os.path.join(self.notes_dir, f))
                item.setFlags(item.flags() | Qt.ItemIsEditable)
                item.setSizeHint(QSize(0, 30))
                self.notes_list_widget.addItem(item)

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

    @Slot()
    def open_selected_note(self, item):
        self.current_note_file = item.data(Qt.UserRole)
        if os.path.exists(self.current_note_file):
            self.is_rich_text = self.current_note_file.endswith(".txt")
            try:
                with open(self.current_note_file, 'r', encoding='utf-8') as f:
                    content = f.read()
                    
                    self.edit_area.blockSignals(True)
                    if self.is_rich_text:
                        self.edit_area.setHtml(content)
                        self.mode_btn.setVisible(False)
                        self.stack.setCurrentIndex(0)
                        for btn in self.format_btns: btn.setEnabled(True)
                    else:
                        self.edit_area.setPlainText(content)
                        self.mode_btn.setVisible(True)
                        self.mode_btn.setChecked(True)
                        self.render_markdown()
                        self.stack.setCurrentIndex(1)
                    self.edit_area.blockSignals(False)
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Could not open note: {e}")

    @Slot()
    def save_current_note(self):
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
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Could not save: {e}")

    def insert_md(self, prefix, suffix):
        
        if self.stack.currentIndex() != 0: return 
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
        dialog = NewNoteDialog(self)
        if dialog.exec():
            name, ext = dialog.get_data()
            if name:
                if not name.lower().endswith(ext): name += ext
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
                    # Opcional: abrir la nota recién creada
                    for i in range(self.notes_list_widget.count()):
                        item = self.notes_list_widget.item(i)
                        if item.data(Qt.UserRole) == path:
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
            fmt = cursor.blockFormat()
            # Simple simulation of header by increasing font size and bold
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
                # Usamos HTML básico para el link visual si es posible
                cursor.insertHtml(f'<a href="{url}">{text}</a>')
                self.edit_area.setFocus()
        else:
            self.insert_md("[", "](url)")

    def filter_notes(self, text):
        for i in range(self.notes_list_widget.count()):
            item = self.notes_list_widget.item(i)
            item.setHidden(text.lower() not in item.text().lower())

    def open_emoji_picker(self):
            # Solo funciona si estamos en modo edición
            if self.stack.currentIndex() != 0: return

            dialog = EmojiPicker(self)
            if dialog.exec(): 
                if dialog.selected_emoji:
                    self.insert_md(dialog.selected_emoji, "")
    
    @Slot()
    def delete_selected_note(self):
        """
        Show inline confirmation for deleting the currently selected note
        """
        current_item = self.notes_list_widget.currentItem()
        if not current_item:
            return
        
        self.note_to_delete_path = current_item.data(Qt.UserRole)
        note_name = current_item.text()
        
        # Show inline confirmation
        self.delete_confirm_label.setText(f"Are you sure you want to delete '{note_name}'?")
        self.delete_confirm_widget.show()
        
        # Focus on the 'No' option initially to be safe
        self.cancel_btn.setFocus()

    @Slot()
    def perform_delete(self):
        if hasattr(self, 'note_to_delete_path') and self.note_to_delete_path:
            try:
                if os.path.exists(self.note_to_delete_path):
                    os.remove(self.note_to_delete_path)
                
                if self.current_note_file == self.note_to_delete_path:
                    self.current_note_file = None
                    self.edit_area.clear()
                    self.view_area.clear()
                
                self.load_notes_from_dir()
            except Exception as e:
                # Optionally, instead of a popup, we could show this in the UI
                self.delete_confirm_label.setText(f"Error: Could not delete note: {str(e)}")
                return # Don't hide the widget if there's an error so user sees it
        
        self.cancel_delete()

    @Slot()
    def cancel_delete(self):
        self.note_to_delete_path = None
        self.delete_confirm_widget.hide()
        self.notes_list_widget.setFocus()

    @Slot(QListWidgetItem)
    def on_note_renamed(self, item):
        old_path = item.data(Qt.UserRole)
        if not old_path or not os.path.exists(old_path):
            return

        new_name = item.text()
            
        old_dir = os.path.dirname(old_path)
        new_path = os.path.join(old_dir, new_name)

        if old_path != new_path:
            try:
                os.rename(old_path, new_path)
                item.setData(Qt.UserRole, new_path)
                if self.current_note_file == old_path:
                    self.current_note_file = new_path
            except Exception as e:
                self.notes_list_widget.blockSignals(True)
                item.setText(os.path.basename(old_path))
                self.notes_list_widget.blockSignals(False)
                QMessageBox.critical(self, "Error", f"Could not rename note: {e}")