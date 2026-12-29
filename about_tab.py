from PySide6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QHBoxLayout, QFrame, QPushButton)
from PySide6.QtGui import QPixmap
from PySide6.QtCore import Qt, QSize, QEvent
import os
from utils import get_fa_icon, get_resource_path, get_app_dir, get_back_button_stylesheet, get_theme_tokens
from i18n import tr


LANDING_URL = "https://l337quez.github.io/GNU-MAU/"


def _read_app_version(default="v0.3.2"):
    """Lee la versión desde version.txt usando el fallback si no existe."""
    for candidate in (
        os.path.join(get_app_dir(), "version.txt"),
        get_resource_path("version.txt"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "version.txt"),
    ):
        if os.path.exists(candidate):
            try:
                with open(candidate, "r", encoding="utf-8") as fh:
                    text = fh.read().strip()
                    if text:
                        return text
            except OSError:
                pass
    return default

class AboutTab(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        
        main_layout = QVBoxLayout(self)
        main_layout.setAlignment(Qt.AlignCenter)
        main_layout.setSpacing(20)
        main_layout.setContentsMargins(20, 20, 20, 20)

        # Barra superior con botón Volver
        top_bar = QHBoxLayout()
        self.back_button = QPushButton(tr("back_to_projects"))
        self.back_button.setIcon(get_fa_icon("arrow-left", color="#ffffff", size=14))
        self.back_button.setIconSize(QSize(14, 14))
        self.back_button.setCursor(Qt.PointingHandCursor)
        self.back_button.setStyleSheet(get_back_button_stylesheet(self))
        self.back_button.clicked.connect(self.main_window.show_project_tabs_view)
        top_bar.addWidget(self.back_button)
        top_bar.addStretch()
        main_layout.addLayout(top_bar)

        header_frame = QFrame()
        header_layout = QVBoxLayout(header_frame)
        
        self.logo_label = QLabel()
        self.logo_label.setFixedSize(120, 120)
        self.logo_label.setAlignment(Qt.AlignCenter)
        
        base_path = os.path.dirname(__file__) 
        image_path = os.path.join(base_path, "assets", "banner", "mau-banner.png")
        
        pixmap = QPixmap(image_path)
        if not pixmap.isNull():
            self.logo_label.setPixmap(pixmap.scaled(120, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.logo_label.setText("LOGO")
            self.logo_label.setStyleSheet("border: 1px solid #ccc; border-radius: 60px; background-color: #eee;")
        
        header_layout.addWidget(self.logo_label, alignment=Qt.AlignCenter)

        app_name = QLabel("Modular Application Utility")
        app_name.setStyleSheet("font-size: 12px; font-weight: bold;")
        header_layout.addWidget(app_name, alignment=Qt.AlignCenter)

        main_layout.addWidget(header_frame)

        self.version_label = QLabel(tr("about_description"))
        self.version_label.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(self.version_label)

        # Labels Data Section
        labels_frame = QFrame()
        labels_frame.setStyleSheet("""
            QFrame {
                border: 1px solid rgba(128, 128, 128, 0.3);
                border-radius: 8px;
                background-color: rgba(128, 128, 128, 0.05);
            }
            QLabel {
                border: none;
                background-color: transparent;
            }
        """)
        labels_layout = QVBoxLayout(labels_frame)
        labels_layout.setSpacing(12)
        labels_layout.setContentsMargins(20, 20, 20, 20)

        labels_data = [
            ("version:", _read_app_version("v0.3.2")),
            ("license:", "GPL V3"),
            ("packaged:", "Ronal Forero"),
            ("translated:", "Ronal Forero"),
            ("tested:", "Kelly Gomez"),
            ("designer:", "Ronal Forero"),
            ("development by:", "Ronal Forero")
        ]

        for title, value in labels_data:
            lbl = QLabel(f"<b>{title}</b> {value}")
            lbl.setAlignment(Qt.AlignCenter)
            labels_layout.addWidget(lbl)

        self.website_label = QLabel()
        self.website_label.setAlignment(Qt.AlignCenter)
        self.website_label.setOpenExternalLinks(True)
        self.website_label.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.website_label.setCursor(Qt.PointingHandCursor)
        self._update_website_label()
        labels_layout.addWidget(self.website_label)
        
        main_layout.addWidget(labels_frame)

        self.copyright_label = QLabel("Copyright © 2024 Ronal Forero. Licensed under GPL v3.")
        self.copyright_label.setStyleSheet("color: #95a5a6; font-size: 11px; margin-top: 20px;")
       
        self.copyright_label.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(self.copyright_label)

        main_layout.addStretch()

        self.setLayout(main_layout)

    def _update_website_label(self):
        link_color = get_theme_tokens(self)["link_fg"]
        self.website_label.setText(
            f'<b>{tr("about_website")}</b> '
            f'<a href="{LANDING_URL}" style="color: {link_color}; text-decoration: none;">{LANDING_URL}</a>'
        )

    def _apply_theme_styles(self):
        if hasattr(self, "back_button"):
            self.back_button.setStyleSheet(get_back_button_stylesheet(self))
            self.back_button.setIcon(
                get_fa_icon("arrow-left", color=get_theme_tokens(self)["back_btn_fg"], size=14)
            )
        if hasattr(self, "website_label"):
            self._update_website_label()

    def changeEvent(self, event):
        if event.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange, QEvent.StyleChange):
            self._apply_theme_styles()
        super().changeEvent(event)

    def retranslate_ui(self):
        self.back_button.setText(tr("back_to_projects"))
        self.back_button.setIcon(get_fa_icon("arrow-left", color=get_theme_tokens(self)["back_btn_fg"], size=14))
        self.back_button.setIconSize(QSize(14, 14))
        self.version_label.setText(tr("about_description"))
        self._update_website_label()
