"""
GNU Mau - Notes Cards View module.
Provides a responsive card grid view and clean editor dialog for quick notes
stored in Mongita (db.notes), with theme-adaptive styling for light and dark themes.
"""

from datetime import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QScrollArea,
    QLabel, QPushButton, QFrame, QDialog, QLineEdit, QApplication,
    QSizePolicy
)
from PySide6.QtCore import Qt, QSize, QRectF, Signal, QEvent
from PySide6.QtGui import (
    QPainter, QPainterPath, QColor, QFont, QFontMetrics, QPen, QBrush,
    QTextLayout, QTextOption,
)
from bson.objectid import ObjectId

from todo_text_editor import TodoTextEditor
from utils import VisibleCheckBox, get_fa_icon, get_theme_tokens, is_monochrome_dark_theme
from i18n import tr


CARD_ACCENT_COLORS = ["", "#3b82f6", "#10b981", "#f59e0b", "#ef4444", "#ec4899", "#8b5cf6"]


def _get_effective_window_color(widget) -> QColor:
    """Returns the active window's theme background color (ignoring transparent containers)."""
    if widget is not None:
        win = widget.window()
        # For a dialog whose own palette isn't resolved yet, prefer parent's window if available
        if isinstance(win, QDialog) and widget.parentWidget() is not None:
            win = widget.parentWidget().window()
        if win is not None:
            col = win.palette().window().color()
            if col.isValid() and col.alpha() > 0:
                return col
    app = QApplication.instance()
    if app is not None:
        return app.palette().window().color()
    return QColor("#f5f5f5")


def _is_dark_widget(widget) -> bool:
    """Detects dark mode from the active theme's window color luminance."""
    win_color = _get_effective_window_color(widget)
    lum = 0.299 * win_color.red() + 0.587 * win_color.green() + 0.114 * win_color.blue()
    return lum < 128


def _blend_colors(c1: QColor, c2: QColor, t: float) -> QColor:
    """Linearly blends two QColors by factor t in [0.0, 1.0]."""
    t = max(0.0, min(1.0, t))
    return QColor(
        int(c1.red() + (c2.red() - c1.red()) * t),
        int(c1.green() + (c2.green() - c1.green()) * t),
        int(c1.blue() + (c2.blue() - c1.blue()) * t),
        int(c1.alpha() + (c2.alpha() - c1.alpha()) * t),
    )


def _get_card_palette(widget) -> dict:
    """Builds theme-adaptive colors derived from the active theme's window palette."""
    win_color = _get_effective_window_color(widget)
    is_dark = _is_dark_widget(widget)

    mono = is_monochrome_dark_theme(widget)
    tokens = get_theme_tokens(widget)
    if is_dark:
        card_bg = _blend_colors(win_color, QColor("#ffffff"), 0.07)
        card_bg.setAlpha(255)
        hover_bg = _blend_colors(win_color, QColor("#ffffff"), 0.115)
        hover_bg.setAlpha(255)
        selected_bg = _blend_colors(card_bg, QColor(tokens["accent"]), 0.16 if mono else 0.18)
        selected_bg.setAlpha(255)
        return {
            "is_dark": True,
            "card_bg": card_bg,
            "hover_bg": hover_bg,
            "selected_bg": selected_bg,
            "border": QColor(255, 255, 255, 34),
            "hover_border": QColor(255, 255, 255, 72),
            "shadow": QColor(0, 0, 0, 80),
            "divider": QColor(255, 255, 255, 22),
            "title_fg": "#f3f4f6",
            "body_fg": "#e2e2e2" if mono else "#cbd5e1",
            "meta_fg": tokens["icon_muted"],
            "icon_fg": tokens["icon_muted"],
            "icon_hover_bg": "rgba(255, 255, 255, 0.10)",
            "pill_bg": "rgba(255, 255, 255, 0.12)" if mono else "rgba(148, 163, 184, 0.15)",
            "pill_fg": "#e5e5e5" if mono else "#cbd5e1",
            "pin_pill_bg": tokens["accent_soft_bg"],
            "pin_pill_fg": tokens["accent_soft_fg"],
        }

    card_bg = _blend_colors(win_color, QColor("#ffffff"), 0.88)
    card_bg.setAlpha(255)
    hover_bg = _blend_colors(card_bg, QColor("#3b82f6"), 0.03)
    hover_bg.setAlpha(255)
    selected_bg = _blend_colors(card_bg, QColor("#3b82f6"), 0.08)
    selected_bg.setAlpha(255)
    return {
        "is_dark": False,
        "card_bg": card_bg,
        "hover_bg": hover_bg,
        "selected_bg": selected_bg,
        "border": QColor(15, 23, 42, 30),
        "hover_border": QColor(59, 130, 246, 115),
        "shadow": QColor(15, 23, 42, 18),
        "divider": QColor(15, 23, 42, 16),
        "title_fg": "#0f172a",
        "body_fg": "#475569",
        "meta_fg": "#64748b",
        "icon_fg": "#64748b",
        "icon_hover_bg": "rgba(15, 23, 42, 0.07)",
        "pill_bg": "rgba(15, 23, 42, 0.06)",
        "pill_fg": "#475569",
        "pin_pill_bg": "rgba(59, 130, 246, 0.12)",
        "pin_pill_fg": "#1d4ed8",
    }


def _format_body_snippet(content: str, max_chars: int = 800, max_lines: int = 14) -> str:
    """Normalizes note content into a clean, compact preview for pixel-accurate wrapping."""
    if not content:
        return ""
    lines = [line.rstrip() for line in content.replace("\r\n", "\n").split("\n")]
    compact_lines = []
    blank_streak = 0
    for line in lines:
        if not line.strip():
            blank_streak += 1
            if blank_streak <= 1 and compact_lines:
                compact_lines.append("")
        else:
            blank_streak = 0
            compact_lines.append(line.strip())

    while compact_lines and not compact_lines[-1]:
        compact_lines.pop()

    truncated = False
    if len(compact_lines) > max_lines:
        compact_lines = compact_lines[:max_lines]
        truncated = True

    text = "\n".join(compact_lines).strip()
    if len(text) > max_chars:
        cut = text[:max_chars].rsplit(" ", 1)[0].rstrip()
        if len(cut) < max_chars * 0.6:
            cut = text[:max_chars].rstrip()
        text = cut
        truncated = True

    if truncated and text and not text.endswith("..."):
        text = f"{text}..."
    return text


class _CardBodyPreview(QWidget):
    """Paints wrapped multi-line note preview clipped cleanly to whole lines with ellipsis."""

    def __init__(self, font: QFont, parent=None):
        super().__init__(parent)
        self._text = ""
        self._text_color = QColor("#e5e7eb")
        self.setFont(font)
        self.setMinimumSize(0, 0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def setText(self, text: str):
        self._text = text or ""
        self.update()

    def text(self) -> str:
        return self._text

    def setTextColor(self, color: str | QColor):
        self._text_color = QColor(color)
        self.update()

    def paintEvent(self, _event):
        if not self._text:
            return
        w = self.width()
        h = self.height()
        if w <= 4 or h <= 4:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.setFont(self.font())
        painter.setPen(self._text_color)

        metrics = QFontMetrics(self.font())
        line_h = max(1, metrics.lineSpacing())
        max_lines = max(1, h // line_h)

        opt = QTextOption(Qt.AlignLeft | Qt.AlignTop)
        opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)

        rendered_lines: list[str] = []
        paragraphs = self._text.split("\n")
        overflow = False

        for p_idx, para in enumerate(paragraphs):
            if not para:
                if len(rendered_lines) < max_lines:
                    rendered_lines.append("")
                    continue
                overflow = True
                break

            layout = QTextLayout(para, self.font())
            layout.setTextOption(opt)
            layout.beginLayout()
            while True:
                line = layout.createLine()
                if not line.isValid():
                    break
                line.setLineWidth(w)
                start = line.textStart()
                length = line.textLength()
                if len(rendered_lines) < max_lines:
                    rendered_lines.append((para, start, length))
                else:
                    overflow = True
                    break
            layout.endLayout()

            if overflow:
                break
            if len(rendered_lines) >= max_lines and p_idx < len(paragraphs) - 1:
                overflow = True
                break

        if not rendered_lines:
            painter.end()
            return

        final_lines: list[str] = []
        for idx, entry in enumerate(rendered_lines):
            is_last = idx == len(rendered_lines) - 1
            if isinstance(entry, str):
                line_text = entry
                if is_last and overflow:
                    line_text = "..."
            else:
                para, start, length = entry
                if is_last and overflow:
                    tail = para[start:].strip()
                    if len(tail) > length:
                        line_text = metrics.elidedText(tail, Qt.ElideRight, w)
                    else:
                        base = tail.rstrip(". ")
                        line_text = metrics.elidedText(f"{base}..." if base else "...", Qt.ElideRight, w)
                else:
                    line_text = para[start:start + length].rstrip()
            final_lines.append(line_text)

        for row, line_text in enumerate(final_lines):
            y = row * line_h
            if line_text:
                painter.drawText(QRectF(0, y, w, line_h), Qt.AlignLeft | Qt.AlignVCenter, line_text)

        painter.end()


def _format_short_date(iso_str: str) -> str:
    """Formats an ISO timestamp as a compact YYYY-MM-DD string."""
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return str(iso_str)[:10]


class NoteCardWidget(QFrame):
    """Modern theme-adaptive card widget representing a single Mongita quick note."""

    edit_requested = Signal(str)
    pin_toggled = Signal(str)
    copy_requested = Signal(str)
    selection_changed = Signal()

    def __init__(self, note_data: dict, parent=None):
        super().__init__(parent)
        self.note_data = dict(note_data)
        self.note_id = str(note_data.get("_id", ""))
        self._hovered = False
        self._full_title = (note_data.get("title") or "").strip() or tr("note_untitled", "Untitled Note")

        self.setObjectName("NoteCard")
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(196)
        self.setCursor(Qt.PointingHandCursor)

        self._init_ui()
        self.setStyleSheet("#NoteCard { background: transparent; border: none; }")
        self._apply_theme_styles()
        self.update_from_data(self.note_data)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        # Header: checkbox + bold title + pin/copy/edit actions
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(6)

        self.checkbox = VisibleCheckBox()
        self.checkbox.setCursor(Qt.PointingHandCursor)
        self.checkbox.setStyleSheet("background: transparent;")
        self.checkbox.toggled.connect(self._on_checked_changed)
        header_layout.addWidget(self.checkbox)

        self.title_label = QLabel()
        title_font = QFont("Segoe UI", 10)
        title_font.setPixelSize(14)
        title_font.setBold(True)
        self.title_label.setFont(title_font)
        self.title_label.setMinimumWidth(0)
        self.title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        header_layout.addWidget(self.title_label, stretch=1)

        self.pin_btn = self._make_action_button()
        self.pin_btn.clicked.connect(lambda: self.pin_toggled.emit(self.note_id))
        header_layout.addWidget(self.pin_btn)

        self.copy_btn = self._make_action_button()
        self.copy_btn.clicked.connect(lambda: self.copy_requested.emit(self.note_id))
        header_layout.addWidget(self.copy_btn)

        self.edit_btn = self._make_action_button()
        self.edit_btn.clicked.connect(lambda: self.edit_requested.emit(self.note_id))
        header_layout.addWidget(self.edit_btn)

        layout.addLayout(header_layout)

        # Body snippet (fixed-height card safe preview with pixel-accurate ellipsis)
        body_font = QFont("Segoe UI", 10)
        body_font.setPixelSize(13)
        self.body_label = _CardBodyPreview(body_font, self)
        layout.addWidget(self.body_label, stretch=1)

        # Footer: short updated date + badges
        footer_layout = QHBoxLayout()
        footer_layout.setContentsMargins(0, 6, 0, 0)
        footer_layout.setSpacing(6)

        self.date_label = QLabel()
        date_font = QFont("Segoe UI", 8)
        date_font.setPixelSize(11)
        self.date_label.setFont(date_font)
        footer_layout.addWidget(self.date_label)

        footer_layout.addStretch()

        self.pinned_badge = QLabel()
        badge_font = QFont("Segoe UI", 8)
        badge_font.setPixelSize(11)
        badge_font.setBold(True)
        self.pinned_badge.setFont(badge_font)
        footer_layout.addWidget(self.pinned_badge)

        layout.addLayout(footer_layout)

    def _make_action_button(self) -> QPushButton:
        btn = QPushButton()
        btn.setFixedSize(26, 26)
        btn.setIconSize(QSize(13, 13))
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFocusPolicy(Qt.NoFocus)
        return btn

    def _on_checked_changed(self, _checked):
        self.update()
        self.selection_changed.emit()

    def update_from_data(self, note_data: dict):
        self.note_data = dict(note_data)
        self.note_id = str(note_data.get("_id", ""))
        self._full_title = (note_data.get("title") or "").strip() or tr("note_untitled", "Untitled Note")

        snippet = _format_body_snippet(note_data.get("content", ""))
        self.body_label.setText(snippet)

        ts = note_data.get("updated_at") or note_data.get("created_at") or ""
        self.date_label.setText(_format_short_date(ts))
        self.date_label.setToolTip(str(ts).replace("T", " ")[:19])

        is_pinned = bool(note_data.get("pinned", False))
        self.pinned_badge.setText(tr("pinned_badge", "Pinned"))
        self.pinned_badge.setVisible(is_pinned)

        self._update_elided_title()
        self._apply_theme_styles()
        self.update()

    def _update_elided_title(self):
        avail = max(80, self.title_label.width())
        metrics = QFontMetrics(self.title_label.font())
        elided = metrics.elidedText(self._full_title, Qt.ElideRight, avail)
        if self.title_label.text() != elided:
            self.title_label.setText(elided)
        if self.title_label.toolTip() != self._full_title:
            self.title_label.setToolTip(self._full_title)

    def _apply_theme_styles(self):
        if not hasattr(self, "title_label"):
            return
        pal = _get_card_palette(self)
        is_pinned = bool(self.note_data.get("pinned", False))

        self.title_label.setStyleSheet(f"background: transparent; border: none; color: {pal['title_fg']};")
        self.body_label.setTextColor(pal["body_fg"])
        self.date_label.setStyleSheet(f"background: transparent; border: none; color: {pal['meta_fg']};")
        self.pinned_badge.setStyleSheet(
            f"background-color: {pal['pin_pill_bg']}; color: {pal['pin_pill_fg']}; "
            "border: none; border-radius: 5px; padding: 2px 7px;"
        )

        action_qss = (
            "QPushButton { background: transparent; border: none; border-radius: 6px; padding: 0px; min-width: 24px; }"
            f"QPushButton:hover {{ background-color: {pal['icon_hover_bg']}; border: none; }}"
            "QPushButton:pressed { padding: 0px; }"
        )
        for btn in (self.pin_btn, self.copy_btn, self.edit_btn):
            btn.setStyleSheet(action_qss)

        tokens = get_theme_tokens(self)
        pin_color = tokens["accent"] if is_pinned else pal["icon_fg"]
        self.pin_btn.setIcon(get_fa_icon("thumbtack", color=pin_color, size=13))
        self.pin_btn.setToolTip(tr("unpin_note", "Unpin note") if is_pinned else tr("pin_note", "Pin note"))

        self.copy_btn.setIcon(get_fa_icon("copy", color=pal["icon_fg"], size=13))
        self.copy_btn.setToolTip(tr("copy_note", "Copy note"))

        self.edit_btn.setIcon(get_fa_icon("pen-to-square", color=pal["icon_fg"], size=13))
        self.edit_btn.setToolTip(tr("edit_note", "Edit note"))

    def is_checked(self) -> bool:
        return self.checkbox.isChecked()

    def set_checked(self, checked: bool, emit_signal: bool = True):
        if not emit_signal:
            self.checkbox.blockSignals(True)
        self.checkbox.setChecked(bool(checked))
        if not emit_signal:
            self.checkbox.blockSignals(False)
            self.update()

    def changeEvent(self, event):
        if event.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange, QEvent.StyleChange):
            self._apply_theme_styles()
            self.update()
        super().changeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_elided_title()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            child = self.childAt(event.position().toPoint())
            if child not in (self.checkbox, self.pin_btn, self.copy_btn, self.edit_btn):
                self.edit_requested.emit(self.note_id)
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            child = self.childAt(event.position().toPoint())
            if child not in (self.checkbox, self.pin_btn, self.copy_btn, self.edit_btn):
                self.edit_requested.emit(self.note_id)
                return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        pal = _get_card_palette(self)
        card_rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -2.5)
        radius = 10.0

        # Subtle bottom shadow
        shadow_rect = card_rect.translated(0.0, 1.5)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(pal["shadow"]))
        painter.drawRoundedRect(shadow_rect, radius, radius)

        # Card surface
        tokens = get_theme_tokens(self)
        is_checked = self.checkbox.isChecked()
        if is_checked:
            bg_color = pal["selected_bg"]
            border_color = QColor(tokens["accent"])
            border_width = 1.6
        elif self._hovered:
            bg_color = pal["hover_bg"]
            border_color = pal["hover_border"]
            border_width = 1.2
        else:
            bg_color = pal["card_bg"]
            border_color = pal["border"]
            border_width = 1.0

        card_path = QPainterPath()
        card_path.addRoundedRect(card_rect, radius, radius)

        painter.fillPath(card_path, QBrush(bg_color))

        # Top accent stripe (explicit color, or theme accent when pinned)
        raw_color = (self.note_data.get("color") or "").strip()
        accent_hex = raw_color if raw_color else (tokens["accent"] if self.note_data.get("pinned") else "")
        if accent_hex:
            painter.save()
            painter.setClipPath(card_path)
            accent_rect = QRectF(card_rect.left(), card_rect.top(), card_rect.width(), 4.5)
            painter.fillRect(accent_rect, QBrush(QColor(accent_hex)))
            painter.restore()

        # Subtle divider above footer
        footer_top = self.date_label.geometry().top()
        if footer_top > 30 and footer_top - 6 < card_rect.bottom() - 12:
            painter.setPen(QPen(pal["divider"], 1.0))
            painter.drawLine(
                int(card_rect.left() + 14),
                int(footer_top - 6),
                int(card_rect.right() - 14),
                int(footer_top - 6),
            )

        # Crisp border
        painter.setPen(QPen(border_color, border_width))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(card_path)

        painter.end()


class NoteCardDialog(QDialog):
    """Clean dialog for creating or editing a Mongita quick note."""

    def __init__(self, note_data: dict = None, parent=None):
        super().__init__(parent)
        self.note_data = dict(note_data) if note_data else {}
        self.is_edit = bool(self.note_data.get("_id"))
        self.selected_color = (self.note_data.get("color") or "").strip()
        self._is_pinned = bool(self.note_data.get("pinned", False))
        self._color_buttons = {}

        self.setWindowTitle(tr("edit_note", "Edit note") if self.is_edit else tr("new_note_title", "New Note"))
        self.resize(580, 480)
        self._init_ui()
        self._refresh_theme_styles()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        # Header: Title + Pin toggle
        header_row = QHBoxLayout()
        header_row.setSpacing(10)

        self.title_input = QLineEdit()
        self.title_input.setText(self.note_data.get("title", ""))
        self.title_input.setPlaceholderText(tr("note_title_placeholder", "Note title..."))
        title_font = QFont("Segoe UI", 11)
        title_font.setPixelSize(15)
        title_font.setBold(True)
        self.title_input.setFont(title_font)
        self.title_input.setMinimumHeight(36)
        header_row.addWidget(self.title_input, stretch=1)

        self.pin_toggle_btn = QPushButton()
        self.pin_toggle_btn.setCheckable(True)
        self.pin_toggle_btn.setChecked(self._is_pinned)
        self.pin_toggle_btn.setCursor(Qt.PointingHandCursor)
        self.pin_toggle_btn.setFixedHeight(36)
        self.pin_toggle_btn.setIconSize(QSize(14, 14))
        self.pin_toggle_btn.toggled.connect(self._on_pin_toggled)
        header_row.addWidget(self.pin_toggle_btn)

        layout.addLayout(header_row)

        # Accent color picker bar
        color_row = QHBoxLayout()
        color_row.setSpacing(8)
        self.color_label = QLabel(tr("note_color", "Card accent") + ":")
        color_font = QFont("Segoe UI", 9)
        color_font.setPixelSize(12)
        color_font.setBold(True)
        self.color_label.setFont(color_font)
        color_row.addWidget(self.color_label)

        for hex_color in CARD_ACCENT_COLORS:
            btn = QPushButton()
            btn.setFixedSize(24, 24)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setToolTip(tr("note_no_accent", "None") if not hex_color else hex_color)
            btn.clicked.connect(lambda _=False, c=hex_color: self._select_color(c))
            self._color_buttons[hex_color] = btn
            color_row.addWidget(btn)

        color_row.addStretch()
        layout.addLayout(color_row)

        # Readable editor
        self.editor = TodoTextEditor()
        editor_font = QFont("Segoe UI", 10)
        editor_font.setPixelSize(14)
        self.editor.setFont(editor_font)
        self.editor.setPlaceholderText(tr("note_card_content_placeholder", "Write your note here..."))
        self.editor.setPlainText(self.note_data.get("content", ""))
        layout.addWidget(self.editor, stretch=1)

        # Footer buttons
        footer = QHBoxLayout()
        footer.setSpacing(10)

        self.copy_btn = QPushButton(tr("copy_note", "Copy note"))
        self.copy_btn.setIcon(get_fa_icon("copy", color="#9cdcfe", size=14))
        self.copy_btn.setIconSize(QSize(14, 14))
        self.copy_btn.setCursor(Qt.PointingHandCursor)
        self.copy_btn.setFixedHeight(34)
        self.copy_btn.clicked.connect(self._copy_content)
        footer.addWidget(self.copy_btn)

        footer.addStretch()

        self.cancel_btn = QPushButton(tr("btn_cancel", "Cancel"))
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.setFixedHeight(34)
        self.cancel_btn.clicked.connect(self.reject)
        footer.addWidget(self.cancel_btn)

        self.save_btn = QPushButton(tr("btn_save", "Save"))
        self.save_btn.setIcon(get_fa_icon("floppy-disk", color="#ffffff", size=14))
        self.save_btn.setIconSize(QSize(14, 14))
        self.save_btn.setCursor(Qt.PointingHandCursor)
        self.save_btn.setFixedHeight(34)
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self.accept)
        footer.addWidget(self.save_btn)

        layout.addLayout(footer)

    def _on_pin_toggled(self, checked: bool):
        self._is_pinned = bool(checked)
        self._update_pin_button_style()

    def _select_color(self, hex_color: str):
        self.selected_color = hex_color
        self._update_color_buttons_style()

    def _update_pin_button_style(self):
        ref = self.parentWidget() or self
        is_dark = _is_dark_widget(ref)
        tokens = get_theme_tokens(ref)
        if self._is_pinned:
            self.pin_toggle_btn.setText(tr("unpin_note", "Unpin note"))
            self.pin_toggle_btn.setIcon(get_fa_icon("thumbtack", color=tokens["accent_fg"], size=13))
            self.pin_toggle_btn.setStyleSheet(
                f"QPushButton {{ background-color: {tokens['accent']}; color: {tokens['accent_fg']}; "
                f"border: 1px solid {tokens['accent_border']}; "
                "border-radius: 8px; padding: 4px 12px; font-weight: 600; font-size: 12px; }"
                f"QPushButton:hover {{ background-color: {tokens['accent_hover']}; }}"
                "QPushButton:pressed { padding: 4px 12px; }"
            )
        else:
            fg = "#d4d4d4" if is_monochrome_dark_theme(ref) else ("#cbd5e1" if is_dark else "#475569")
            border = "#4a4a4a" if is_monochrome_dark_theme(ref) else ("#475569" if is_dark else "#cbd5e1")
            bg = "#282828" if is_monochrome_dark_theme(ref) else ("#2b303b" if is_dark else "#f1f5f9")
            self.pin_toggle_btn.setText(tr("pin_note", "Pin note"))
            self.pin_toggle_btn.setIcon(get_fa_icon("thumbtack", color=fg, size=13))
            self.pin_toggle_btn.setStyleSheet(
                f"QPushButton {{ background-color: {bg}; color: {fg}; border: 1px solid {border}; "
                "border-radius: 8px; padding: 4px 12px; font-weight: 600; font-size: 12px; }"
                "QPushButton:pressed { padding: 4px 12px; }"
            )

    def _update_color_buttons_style(self):
        is_dark = _is_dark_widget(self.parentWidget() or self)
        ring = "#f8fafc" if is_dark else "#0f172a"
        neutral_bg = "#334155" if is_dark else "#e2e8f0"
        neutral_border = "#64748b" if is_dark else "#94a3b8"

        for hex_color, btn in self._color_buttons.items():
            is_active = (hex_color == self.selected_color)
            if not hex_color:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {neutral_bg}; "
                    f"border: {'2px solid ' + ring if is_active else '1px solid ' + neutral_border}; "
                    "border-radius: 12px; padding: 0px; min-width: 24px; }"
                    "QPushButton:pressed { padding: 0px; }"
                )
                btn.setIcon(get_fa_icon("ban", color=neutral_border, size=11))
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {hex_color}; "
                    f"border: {'2px solid ' + ring if is_active else '1px solid rgba(0, 0, 0, 0.2)'}; "
                    "border-radius: 12px; padding: 0px; min-width: 24px; }"
                    "QPushButton:pressed { padding: 0px; }"
                )
                btn.setIcon(get_fa_icon("check", color="#ffffff", size=11) if is_active else get_fa_icon("", size=11))

    def _refresh_theme_styles(self):
        ref = self.parentWidget() or self
        win_col = _get_effective_window_color(ref)
        is_dark = _is_dark_widget(ref)
        mono = is_monochrome_dark_theme(ref)
        tokens = get_theme_tokens(ref)
        if is_dark:
            input_bg = _blend_colors(win_col, QColor("#ffffff"), 0.06).name()
            input_border = "#484848" if mono else "#475569"
            fg = "#f0f0f0" if mono else "#f1f5f9"
            muted = tokens["icon_muted"]
        else:
            input_bg = "#ffffff"
            input_border = "#cbd5e1"
            fg = "#0f172a"
            muted = "#475569"

        self.title_input.setStyleSheet(
            f"QLineEdit {{ background-color: {input_bg}; color: {fg}; "
            f"border: 1px solid {input_border}; border-radius: 8px; padding: 6px 12px; }}"
            f"QLineEdit:focus {{ border: 2px solid {tokens['accent']}; }}"
        )
        self.editor.setStyleSheet(
            f"QTextEdit {{ background-color: {input_bg}; color: {fg}; "
            f"border: 1px solid {input_border}; border-radius: 8px; padding: 10px; "
            "font-family: 'Segoe UI', 'Inter', sans-serif; font-size: 14px; }"
        )
        self.color_label.setStyleSheet(f"color: {muted}; background: transparent;")
        self.save_btn.setStyleSheet(
            f"QPushButton {{ background-color: {tokens['accent']}; color: {tokens['accent_fg']}; font-weight: bold; "
            f"border: 1px solid {tokens['accent_border']}; border-radius: 7px; padding: 6px 18px; }}"
            f"QPushButton:hover {{ background-color: {tokens['accent_hover']}; }}"
            "QPushButton:pressed { padding: 6px 18px; }"
        )
        self.cancel_btn.setStyleSheet(
            f"QPushButton {{ border-radius: 7px; padding: 6px 14px; border: 1px solid {input_border}; }}"
            "QPushButton:pressed { padding: 6px 14px; }"
        )
        self.copy_btn.setStyleSheet(
            f"QPushButton {{ border-radius: 7px; padding: 6px 12px; border: 1px solid {input_border}; }}"
            "QPushButton:pressed { padding: 6px 12px; }"
        )
        self._update_pin_button_style()
        self._update_color_buttons_style()

    def _copy_content(self):
        title = self.title_input.text().strip()
        content = self.editor.toPlainText()
        payload = f"{title}\n\n{content}".strip() if title and content else (content or title)
        if payload:
            QApplication.clipboard().setText(payload)
            parent_win = self.parent()
            main_win = getattr(parent_win, "main_window", None)
            if main_win and hasattr(main_win, "show_snackbar"):
                main_win.show_snackbar(tr("copied_to_clipboard"), 2000)

    def get_data(self) -> dict:
        title = self.title_input.text().strip() or tr("note_untitled", "Untitled Note")
        content = self.editor.toPlainText()
        return {
            "title": title,
            "content": content,
            "pinned": bool(self._is_pinned),
            "color": self.selected_color,
        }


class NotesCardGridWidget(QWidget):
    """Responsive card grid view for Mongita quick notes (Option A)."""

    cards_updated = Signal()

    def __init__(self, main_window, project_id=None, parent=None):
        super().__init__(parent)
        self.main_window = main_window
        self.project_id = str(project_id) if project_id else None
        self.notes_collection = self.main_window.db.notes

        self._card_widgets = []
        self._filtered_widgets = []
        self._current_query = ""
        self._current_cols = 0
        self._notes_to_delete = []
        self._confirm_mode = None
        self._confirm_title_text = ""
        self._confirm_count = 0

        self._init_ui()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(8)

        # Inline delete confirmation bar (top)
        self.confirmation_widget = QWidget()
        self.confirmation_widget.setVisible(False)
        confirm_layout = QHBoxLayout(self.confirmation_widget)
        confirm_layout.setContentsMargins(0, 4, 0, 4)
        confirm_layout.setSpacing(8)

        self.confirm_label = QLabel("")
        self.confirm_label.setStyleSheet("color: #e74c3c; font-weight: bold;")
        confirm_layout.addWidget(self.confirm_label)

        self.confirm_yes_btn = QPushButton(tr("btn_yes_delete"))
        self.confirm_yes_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_yes_btn.setStyleSheet(
            "background-color: #e74c3c; color: white; padding: 5px 12px; "
            "border: none; border-radius: 5px; font-weight: bold;"
        )
        self.confirm_yes_btn.clicked.connect(self.confirm_deletion)
        confirm_layout.addWidget(self.confirm_yes_btn)

        self.confirm_no_btn = QPushButton(tr("btn_cancel"))
        self.confirm_no_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_no_btn.setStyleSheet("padding: 5px 12px; border-radius: 5px;")
        self.confirm_no_btn.clicked.connect(self.cancel_deletion)
        confirm_layout.addWidget(self.confirm_no_btn)

        confirm_layout.addStretch()
        main_layout.addWidget(self.confirmation_widget)

        # Bulk selection bar (hidden until >= 1 card is checked)
        self.selection_bar = QWidget()
        self.selection_bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.selection_bar.setVisible(False)
        selection_layout = QHBoxLayout(self.selection_bar)
        selection_layout.setContentsMargins(2, 2, 2, 2)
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
                border-radius: 5px;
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

        main_layout.addWidget(self.selection_bar)

        # Scroll area for responsive grid
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        self.grid_container = QWidget()
        self.grid_container.setStyleSheet("background: transparent;")
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(2, 4, 4, 12)
        self.grid_layout.setSpacing(14)

        self.scroll_area.setWidget(self.grid_container)
        main_layout.addWidget(self.scroll_area, stretch=1)

        # Centered empty state
        self.empty_widget = QWidget()
        self.empty_widget.setStyleSheet("background: transparent;")
        empty_layout = QVBoxLayout(self.empty_widget)
        empty_layout.setAlignment(Qt.AlignCenter)
        empty_layout.setSpacing(12)

        muted_empty = get_theme_tokens(self)["icon_muted"]
        self.empty_icon_label = QLabel()
        self.empty_icon_label.setAlignment(Qt.AlignCenter)
        self.empty_icon_label.setPixmap(get_fa_icon("note-sticky", color=muted_empty, size=42).pixmap(42, 42))
        empty_layout.addWidget(self.empty_icon_label)

        self.empty_text_label = QLabel(tr("note_cards_empty", "No quick notes yet. Click 'New note' to create one."))
        self.empty_text_label.setAlignment(Qt.AlignCenter)
        self.empty_text_label.setWordWrap(True)
        empty_font = QFont("Segoe UI", 11)
        empty_font.setPixelSize(14)
        self.empty_text_label.setFont(empty_font)
        self.empty_text_label.setStyleSheet(f"color: {muted_empty}; background: transparent;")
        empty_layout.addWidget(self.empty_text_label)

        self.empty_widget.setVisible(False)
        main_layout.addWidget(self.empty_widget, stretch=1)

    def refresh_theme_styles(self):
        muted_empty = get_theme_tokens(self)["icon_muted"]
        if hasattr(self, "empty_icon_label"):
            self.empty_icon_label.setPixmap(get_fa_icon("note-sticky", color=muted_empty, size=42).pixmap(42, 42))
        if hasattr(self, "empty_text_label"):
            self.empty_text_label.setStyleSheet(f"color: {muted_empty}; background: transparent;")
        for card in self._card_widgets:
            card._apply_theme_styles()
            card.update()

    def set_project_id(self, project_id):
        self.project_id = str(project_id) if project_id else None
        self.cancel_deletion()
        self.refresh_cards()

    def _fetch_project_notes(self) -> list:
        if not self.project_id:
            return []
        notes = list(self.notes_collection.find({"project_id": str(self.project_id)}))
        notes.sort(
            key=lambda d: (
                bool(d.get("pinned", False)),
                str(d.get("updated_at") or d.get("created_at") or ""),
            ),
            reverse=True,
        )
        return notes

    def refresh_cards(self):
        self.cancel_deletion()
        checked_ids = {w.note_id for w in self._card_widgets if w.is_checked()}

        # Clear grid and delete old card widgets (keep parent so Shiboken does not double-free with deleteLater)
        self._clear_grid_items()
        for w in self._card_widgets:
            w.hide()
            w.deleteLater()
        self._card_widgets = []

        notes = self._fetch_project_notes()
        for doc in notes:
            card = NoteCardWidget(doc, parent=self.grid_container)
            if card.note_id in checked_ids:
                card.set_checked(True, emit_signal=False)
            card.edit_requested.connect(self.open_edit_card_dialog)
            card.pin_toggled.connect(self.toggle_pin_note)
            card.copy_requested.connect(self.copy_note)
            card.selection_changed.connect(self._on_card_selection_changed)
            self._card_widgets.append(card)

        self._apply_filter_and_layout()

    def _clear_grid_items(self):
        while self.grid_layout.count() > 0:
            item = self.grid_layout.takeAt(0)
            if item.widget():
                item.widget().setParent(self.grid_container)

    def _compute_columns(self) -> int:
        viewport_w = self.scroll_area.viewport().width()
        if viewport_w <= 0:
            viewport_w = max(self.width(), 640)
        spacing = self.grid_layout.spacing()
        min_card_w = 275
        cols = (viewport_w + spacing) // (min_card_w + spacing)
        return max(1, min(4, int(cols)))

    def _apply_filter_and_layout(self):
        q = self._current_query.strip().lower()
        self._filtered_widgets = []
        for card in self._card_widgets:
            title = (card.note_data.get("title") or "").lower()
            content = (card.note_data.get("content") or "").lower()
            matches = (not q) or (q in title) or (q in content)
            if matches:
                self._filtered_widgets.append(card)
                card.setVisible(True)
            else:
                card.setVisible(False)
                if card.is_checked():
                    card.set_checked(False, emit_signal=False)

        has_cards = len(self._filtered_widgets) > 0
        self.scroll_area.setVisible(has_cards)
        self.empty_widget.setVisible(not has_cards)

        if has_cards:
            self._relayout_grid(force=True)

        self._update_selection_controls()

    def _relayout_grid(self, force: bool = False):
        cols = self._compute_columns()
        if not force and cols == self._current_cols:
            return
        self._current_cols = cols
        self._clear_grid_items()

        # Reset column and row stretches
        for c in range(4):
            self.grid_layout.setColumnStretch(c, 1 if c < cols else 0)
        for r in range(self.grid_layout.rowCount() + 1):
            self.grid_layout.setRowStretch(r, 0)

        for idx, card in enumerate(self._filtered_widgets):
            row = idx // cols
            col = idx % cols
            self.grid_layout.addWidget(card, row, col)
            card.setVisible(True)

        if self._filtered_widgets:
            last_row = (len(self._filtered_widgets) - 1) // cols
            self.grid_layout.setRowStretch(last_row + 1, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._filtered_widgets:
            self._relayout_grid(force=False)

    def filter_cards(self, query: str):
        self._current_query = (query or "").strip()
        if self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._apply_filter_and_layout()

    def _on_card_selection_changed(self):
        if self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    def _update_selection_controls(self):
        visible_count = len(self._filtered_widgets)
        checked_count = sum(1 for w in self._filtered_widgets if w.is_checked())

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

    def _on_select_all_clicked(self, checked: bool):
        for card in self._filtered_widgets:
            card.set_checked(checked, emit_signal=False)
        if self.confirmation_widget.isVisible():
            self.cancel_deletion()
        self._update_selection_controls()

    def open_new_card_dialog(self):
        if not self.project_id:
            return
        dialog = NoteCardDialog(parent=self)
        if dialog.exec():
            data = dialog.get_data()
            now = datetime.now().isoformat(timespec="seconds")
            doc = {
                "project_id": str(self.project_id),
                "title": data["title"],
                "content": data["content"],
                "note_type": "card",
                "pinned": data["pinned"],
                "color": data["color"],
                "created_at": now,
                "updated_at": now,
            }
            self.notes_collection.insert_one(doc)
            self.refresh_cards()
            self.cards_updated.emit()
            if hasattr(self.main_window, "show_snackbar"):
                self.main_window.show_snackbar(tr("status_saved"), 2000)

    def _find_note_by_id(self, note_id: str):
        try:
            oid = ObjectId(note_id) if ObjectId.is_valid(str(note_id)) else note_id
            doc = self.notes_collection.find_one({"_id": oid})
            if doc:
                return doc
        except Exception:
            pass
        return self.notes_collection.find_one({"_id": str(note_id)})

    def _update_note_by_id(self, note_id: str, updates: dict):
        try:
            oid = ObjectId(note_id) if ObjectId.is_valid(str(note_id)) else note_id
            res = self.notes_collection.update_one({"_id": oid}, {"$set": updates})
            if getattr(res, "matched_count", 0) > 0:
                return
        except Exception:
            pass
        self.notes_collection.update_one({"_id": str(note_id)}, {"$set": updates})

    def open_edit_card_dialog(self, note_id: str):
        doc = self._find_note_by_id(note_id)
        if not doc:
            return
        dialog = NoteCardDialog(doc, parent=self)
        if dialog.exec():
            data = dialog.get_data()
            now = datetime.now().isoformat(timespec="seconds")
            self._update_note_by_id(
                note_id,
                {
                    "title": data["title"],
                    "content": data["content"],
                    "pinned": data["pinned"],
                    "color": data["color"],
                    "updated_at": now,
                },
            )
            self.refresh_cards()
            self.cards_updated.emit()
            if hasattr(self.main_window, "show_snackbar"):
                self.main_window.show_snackbar(tr("status_saved"), 2000)

    def toggle_pin_note(self, note_id: str):
        doc = self._find_note_by_id(note_id)
        if not doc:
            return
        new_pinned = not bool(doc.get("pinned", False))
        now = datetime.now().isoformat(timespec="seconds")
        self._update_note_by_id(note_id, {"pinned": new_pinned, "updated_at": now})
        self.refresh_cards()
        self.cards_updated.emit()

    def copy_note(self, note_id: str):
        doc = self._find_note_by_id(note_id)
        if not doc:
            return
        title = (doc.get("title") or "").strip()
        content = doc.get("content") or ""
        payload = f"{title}\n\n{content}".strip() if title and content else (content or title)
        if payload:
            QApplication.clipboard().setText(payload)
            if hasattr(self.main_window, "show_snackbar"):
                self.main_window.show_snackbar(tr("copied_to_clipboard"), 2000)
        else:
            if hasattr(self.main_window, "show_snackbar"):
                self.main_window.show_snackbar(tr("nothing_to_copy"), 2000)

    def _update_confirm_label(self):
        if self._confirm_mode == "single":
            self.confirm_label.setText(
                tr("confirm_delete_record").format(key=self._confirm_title_text)
            )
        elif self._confirm_mode == "bulk":
            self.confirm_label.setText(
                tr("confirm_delete_selected_notes").format(count=self._confirm_count)
            )

    def on_delete_selected_clicked(self):
        checked_cards = [w for w in self._filtered_widgets if w.is_checked()]
        if not checked_cards:
            return
        self._notes_to_delete = [w.note_id for w in checked_cards if w.note_id]
        if not self._notes_to_delete:
            return
        if len(checked_cards) == 1:
            self._confirm_mode = "single"
            self._confirm_title_text = checked_cards[0]._full_title
            self._confirm_count = 1
        else:
            self._confirm_mode = "bulk"
            self._confirm_title_text = ""
            self._confirm_count = len(checked_cards)
        self._update_confirm_label()
        self.confirmation_widget.setVisible(True)

    def confirm_deletion(self):
        ids_to_delete = list(self._notes_to_delete)
        deleted_count = 0
        single_title = self._confirm_title_text
        if ids_to_delete:
            for nid in ids_to_delete:
                res = (
                    self.notes_collection.delete_one({"_id": ObjectId(nid)})
                    if ObjectId.is_valid(str(nid))
                    else self.notes_collection.delete_one({"_id": nid})
                )
                if getattr(res, "deleted_count", 0) == 0:
                    self.notes_collection.delete_one({"_id": str(nid)})
            deleted_count = len(ids_to_delete)
            self.refresh_cards()
            self.cards_updated.emit()

        self.cancel_deletion()

        if deleted_count:
            msg = (
                tr("note_deleted_title").format(title=single_title)
                if deleted_count == 1
                else tr("notes_deleted_count").format(count=deleted_count)
            )
            if hasattr(self.main_window, "show_snackbar"):
                self.main_window.show_snackbar(msg, 2500)
            elif hasattr(self.main_window, "statusBar"):
                self.main_window.statusBar().showMessage(msg, 2500)

    def cancel_deletion(self):
        self._notes_to_delete = []
        self._confirm_mode = None
        self._confirm_title_text = ""
        self._confirm_count = 0
        self.confirmation_widget.setVisible(False)

    def focus_card_by_id(self, note_id: str, open_editor: bool = True) -> bool:
        target_id = str(note_id or "")
        if not target_id:
            return False
        card = next((w for w in self._filtered_widgets if w.note_id == target_id), None)
        if card is None and self._current_query:
            self.filter_cards("")
            card = next((w for w in self._filtered_widgets if w.note_id == target_id), None)
        if card is None:
            return False
        self.scroll_area.ensureWidgetVisible(card)
        if open_editor:
            self.open_edit_card_dialog(target_id)
        return True

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Delete:
            checked_cards = [w for w in self._filtered_widgets if w.is_checked()]
            if checked_cards:
                self.on_delete_selected_clicked()
                event.accept()
                return
        super().keyPressEvent(event)

    def retranslate_ui(self):
        self.select_all_checkbox.setText(tr("select_all"))
        self._update_selection_controls()
        if self.confirmation_widget.isVisible():
            self._update_confirm_label()
        self.confirm_yes_btn.setText(tr("btn_yes_delete"))
        self.confirm_no_btn.setText(tr("btn_cancel"))
        self.empty_text_label.setText(tr("note_cards_empty", "No quick notes yet. Click 'New note' to create one."))
        for card in self._card_widgets:
            card.update_from_data(card.note_data)
