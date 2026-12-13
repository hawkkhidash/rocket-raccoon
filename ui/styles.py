"""ROCKET AI — Futuristic Tactical Command Centre Stylesheet (#00D9FF Cyan / #087BFF Blue / #FF304F Red)."""

from __future__ import annotations

THEMES: dict[str, dict[str, str]] = {
    "rocket_cyber_cyan": {
        "label": "Rocket Tactical Cyan (Default)",
        "bg_root": "#020812",
        "bg_panel": "rgba(5, 17, 36, 0.78)",
        "bg_card": "rgba(7, 22, 46, 0.76)",
        "bg_input": "rgba(4, 14, 30, 0.88)",
        "border": "#0C4B78",
        "border_cyan": "#00D9FF",
        "accent_primary": "#00D9FF",
        "accent_secondary": "#087BFF",
        "accent_red": "#FF304F",
        "text_main": "#F4FAFF",
        "text_muted": "#9BE8FF",
        "success": "#00F5C4",
        "warning": "#FFB830",
        "danger": "#FF304F",
    },
    "nebula_blue": {
        "label": "Electric Blue Ops",
        "bg_root": "#020914",
        "bg_panel": "rgba(7, 20, 44, 0.78)",
        "bg_card": "rgba(10, 26, 56, 0.76)",
        "bg_input": "rgba(5, 16, 36, 0.88)",
        "border": "#165A96",
        "border_cyan": "#00D9FF",
        "accent_primary": "#00D9FF",
        "accent_secondary": "#087BFF",
        "accent_red": "#FF304F",
        "text_main": "#F4FAFF",
        "text_muted": "#9AD8FF",
        "success": "#00F5C4",
        "warning": "#FFB830",
        "danger": "#FF304F",
    },
    "goat_crimson": {
        "label": "Rocket Crimson Alert",
        "bg_root": "#050712",
        "bg_panel": "rgba(14, 15, 32, 0.80)",
        "bg_card": "rgba(19, 20, 40, 0.78)",
        "bg_input": "rgba(9, 12, 26, 0.90)",
        "border": "#48213A",
        "border_cyan": "#00D9FF",
        "accent_primary": "#FF304F",
        "accent_secondary": "#00D9FF",
        "accent_red": "#FF304F",
        "text_main": "#F7FBFF",
        "text_muted": "#A9C8E8",
        "success": "#00F5C4",
        "warning": "#FFB830",
        "danger": "#FF304F",
    },
}


def get_palette(theme_name: str) -> dict[str, str]:
    # Support legacy saved setting values seamlessly
    if theme_name in ("stealth_dark",):
        return THEMES["goat_crimson"]
    return THEMES.get(theme_name, THEMES["rocket_cyber_cyan"])


def build_stylesheet(theme_name: str = "rocket_cyber_cyan") -> str:
    p = get_palette(theme_name)
    return f"""
    QWidget {{
        background-color: transparent;
        color: {p['text_main']};
        font-family: "Segoe UI", "Bahnschrift", sans-serif;
        font-size: 13px;
    }}

    QMainWindow, QDialog {{
        background-color: {p['bg_root']};
        border: 1.5px solid {p['border_cyan']};
    }}

    QFrame#Card, QFrame#OverlaySurface {{
        background-color: {p['bg_card']};
        border: 1.2px solid rgba(0, 217, 255, 0.50);
        border-radius: 12px;
    }}

    QGroupBox {{
        background-color: {p['bg_card']};
        border: 1px solid rgba(0, 217, 255, 0.38);
        border-radius: 10px;
        margin-top: 12px;
        padding-top: 10px;
        font-weight: 700;
        color: #00D9FF;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 6px;
    }}

    QLineEdit, QPlainTextEdit, QComboBox, QListWidget, QTableWidget {{
        background-color: {p['bg_input']};
        color: {p['text_main']};
        border: 1px solid rgba(0, 217, 255, 0.36);
        border-radius: 8px;
        padding: 6px 10px;
        selection-background-color: rgba(0, 217, 255, 0.32);
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
        border: 1.5px solid #00D9FF;
    }}

    QHeaderView::section {{
        background-color: rgba(8, 123, 255, 0.18);
        color: #9BE8FF;
        border: none;
        border-bottom: 1px solid rgba(0, 217, 255, 0.35);
        padding: 6px 8px;
        font-weight: 700;
    }}

    QPushButton {{
        background-color: rgba(8, 36, 70, 0.78);
        color: #EAF7FF;
        border: 1px solid rgba(0, 217, 255, 0.45);
        border-radius: 8px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QPushButton:hover {{
        background-color: rgba(0, 217, 255, 0.20);
        border-color: #00D9FF;
        color: #FFFFFF;
    }}
    QPushButton:pressed {{
        background-color: rgba(8, 123, 255, 0.35);
    }}

    QPushButton#PrimaryButton {{
        background-color: rgba(0, 185, 235, 0.25);
        border: 1.4px solid #00D9FF;
        color: #FFFFFF;
        font-weight: 700;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: rgba(0, 217, 255, 0.42);
    }}

    QPushButton#AccentBlueButton {{
        background-color: rgba(8, 123, 255, 0.25);
        border: 1.4px solid #087BFF;
        color: #E8F6FF;
        font-weight: 700;
    }}
    QPushButton#AccentBlueButton:hover {{
        background-color: rgba(8, 123, 255, 0.45);
        border-color: #00D9FF;
    }}

    QPushButton#DangerButton {{
        background-color: rgba(255, 48, 79, 0.20);
        border: 1.4px solid #FF304F;
        color: #FFD6DE;
        font-weight: 700;
    }}
    QPushButton#DangerButton:hover {{
        background-color: rgba(255, 48, 79, 0.42);
        color: #FFFFFF;
    }}

    QTabWidget::pane {{
        border: 1px solid rgba(0, 217, 255, 0.36);
        border-radius: 10px;
        background-color: rgba(4, 15, 32, 0.85);
        top: -1px;
    }}
    QTabBar::tab {{
        background-color: rgba(6, 20, 44, 0.80);
        color: #9BE8FF;
        border: 1px solid rgba(0, 217, 255, 0.28);
        border-top-left-radius: 8px;
        border-top-right-radius: 8px;
        padding: 7px 14px;
        margin-right: 4px;
        font-weight: 600;
    }}
    QTabBar::tab:selected {{
        background-color: rgba(0, 217, 255, 0.22);
        color: #FFFFFF;
        border-color: #00D9FF;
    }}

    QProgressBar {{
        background-color: rgba(8, 123, 255, 0.16);
        border: 1px solid rgba(0, 217, 255, 0.35);
        border-radius: 5px;
        text-align: center;
        color: #FFFFFF;
        font-weight: 700;
        min-height: 16px;
    }}
    QProgressBar::chunk {{
        background-color: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #087BFF, stop:1 #00D9FF);
        border-radius: 4px;
    }}

    QSlider::groove:horizontal {{
        height: 6px;
        background: rgba(8, 123, 255, 0.25);
        border-radius: 3px;
    }}
    QSlider::handle:horizontal {{
        background: #00D9FF;
        border: 1px solid #FFFFFF;
        width: 14px;
        margin: -5px 0;
        border-radius: 7px;
    }}

    QScrollBar:vertical {{
        background: rgba(2, 8, 18, 0.55);
        width: 8px;
        border-radius: 4px;
    }}
    QScrollBar::handle:vertical {{
        background: rgba(0, 217, 255, 0.45);
        border-radius: 4px;
        min-height: 24px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """
