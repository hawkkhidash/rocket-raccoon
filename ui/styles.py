"""G.O.A.T / Rocket Raccoon crimson-red and electric-cyan holographic HUD stylesheet."""

from __future__ import annotations

THEMES: dict[str, dict[str, str]] = {
    "goat_crimson": {
        "label": "G.O.A.T Crimson & Cyan HUD (Default)",
        "bg_root": "#050811",
        "bg_panel": "#090F1D",
        "bg_card": "#0C1426",
        "bg_input": "#060A14",
        "border": "#1B3554",
        "border_cyan": "#00E5FF",
        "accent_primary": "#FF2A4B",
        "accent_secondary": "#00E5FF",
        "text_main": "#EFF6FF",
        "text_muted": "#7F97B8",
        "success": "#2EE59D",
        "warning": "#FFB020",
        "danger": "#FF2A4B",
    },
    "nebula_blue": {
        "label": "Nebula Cyan HUD",
        "bg_root": "#060B14",
        "bg_panel": "#0B1322",
        "bg_card": "#0F1A2E",
        "bg_input": "#080E1A",
        "border": "#1E3A5F",
        "border_cyan": "#00E5FF",
        "accent_primary": "#00E5FF",
        "accent_secondary": "#FF4D6D",
        "text_main": "#F0F6FC",
        "text_muted": "#8AA2C0",
        "success": "#2EE59D",
        "warning": "#FFB020",
        "danger": "#FF2A4B",
    },
    "stealth_dark": {
        "label": "Stealth Crimson",
        "bg_root": "#090A0E",
        "bg_panel": "#101218",
        "bg_card": "#151821",
        "bg_input": "#0C0D12",
        "border": "#2A2E3B",
        "border_cyan": "#38BDF8",
        "accent_primary": "#FF3B5C",
        "accent_secondary": "#38BDF8",
        "text_main": "#E6E8EC",
        "text_muted": "#8B919E",
        "success": "#34D399",
        "warning": "#FBBF24",
        "danger": "#FF3B5C",
    },
}


def get_palette(theme_name: str) -> dict[str, str]:
    return THEMES.get(theme_name, THEMES["goat_crimson"])


def build_stylesheet(theme_name: str = "goat_crimson") -> str:
    p = get_palette(theme_name)
    return f"""
    QWidget {{
        background-color: {p['bg_root']};
        color: {p['text_main']};
        font-family: "Segoe UI", "Inter", sans-serif;
        font-size: 13px;
    }}

    QMainWindow, #MainShell {{
        background-color: qradialgradient(cx:0.48, cy:0.42, radius:0.85,
            stop:0 #0F1830, stop:0.55 #070B16, stop:1 #04060D);
        border: 1.5px solid {p['border_cyan']};
    }}

    #HeaderBar {{
        background-color: rgba(8, 13, 26, 0.92);
        border-bottom: 1px solid rgba(0, 229, 255, 0.25);
    }}

    #FooterBar {{
        background-color: rgba(8, 13, 26, 0.94);
        border-top: 1px solid rgba(0, 229, 255, 0.22);
    }}

    #SidebarHud {{
        background-color: rgba(9, 15, 29, 0.88);
        border: 1.5px solid rgba(0, 229, 255, 0.45);
        border-radius: 16px;
    }}

    QPushButton#NavButton {{
        background-color: transparent;
        color: #CBD9EE;
        border: 1px solid transparent;
        border-radius: 9px;
        padding: 9px 12px;
        text-align: left;
        font-weight: 600;
        font-size: 13px;
    }}
    QPushButton#NavButton:hover {{
        background-color: rgba(0, 229, 255, 0.10);
        color: #FFFFFF;
        border-color: rgba(0, 229, 255, 0.35);
    }}
    QPushButton#NavButton[active="true"] {{
        background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 rgba(255, 42, 66, 0.25), stop:0.65 rgba(255, 36, 60, 0.45), stop:1 rgba(255, 48, 76, 0.65));
        color: #FFFFFF;
        border: 1.5px solid #FF344E;
        font-weight: 700;
    }}

    QPushButton#RoastNavButton {{
        background-color: rgba(255, 36, 60, 0.10);
        color: #E2ECF8;
        border: 1px solid rgba(255, 42, 75, 0.45);
        border-radius: 10px;
        padding: 9px 12px;
        text-align: left;
        font-weight: 700;
    }}
    QPushButton#RoastNavButton:hover {{
        background-color: rgba(255, 36, 60, 0.32);
        color: #FFFFFF;
        border-color: #FF344E;
    }}

    QFrame#Card, QFrame#HudCard, QGroupBox {{
        background-color: rgba(11, 18, 34, 0.86);
        border: 1.5px solid rgba(0, 229, 255, 0.42);
        border-radius: 14px;
    }}

    QFrame#InputPill {{
        background-color: transparent;
        border: none;
    }}

    QGroupBox {{
        margin-top: 12px;
        padding-top: 14px;
        font-weight: 600;
        color: {p['accent_secondary']};
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 6px;
        background-color: {p['bg_card']};
    }}

    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {{
        background-color: {p['bg_input']};
        color: {p['text_main']};
        border: 1px solid {p['border']};
        border-radius: 8px;
        padding: 7px 10px;
        selection-background-color: {p['accent_secondary']};
        selection-color: #050811;
    }}
    QLineEdit#PillInput {{
        background-color: transparent;
        border: none;
        padding: 6px 10px;
        font-size: 14px;
        color: #F0F6FF;
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
        border: 1px solid {p['accent_secondary']};
    }}
    QLineEdit#PillInput:focus {{
        border: none;
    }}

    QComboBox QAbstractItemView {{
        background-color: {p['bg_card']};
        color: {p['text_main']};
        border: 1px solid {p['border_cyan']};
        selection-background-color: {p['accent_secondary']};
        selection-color: #050811;
    }}

    QPushButton {{
        background-color: rgba(14, 22, 42, 0.9);
        color: {p['text_main']};
        border: 1px solid rgba(0, 229, 255, 0.35);
        border-radius: 9px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QPushButton:hover {{
        border-color: {p['accent_secondary']};
        background-color: rgba(0, 229, 255, 0.14);
    }}
    QPushButton:pressed {{
        background-color: {p['bg_input']};
    }}
    QPushButton:disabled {{
        color: #495770;
        border-color: #1A2438;
    }}

    QPushButton#PrimaryButton {{
        background-color: {p['accent_primary']};
        color: #FFFFFF;
        border: 1px solid #FF5C77;
        font-weight: 700;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: #FF4764;
        border-color: #FF7A90;
    }}

    QPushButton#AccentBlueButton {{
        background-color: rgba(0, 229, 255, 0.14);
        color: {p['accent_secondary']};
        border: 1px solid {p['accent_secondary']};
    }}
    QPushButton#AccentBlueButton:hover {{
        background-color: rgba(0, 229, 255, 0.26);
    }}

    QPushButton#DangerButton {{
        background-color: rgba(255, 42, 75, 0.20);
        color: #FF6B81;
        border: 1px solid {p['danger']};
    }}
    QPushButton#DangerButton:hover {{
        background-color: rgba(255, 42, 75, 0.35);
        color: #FFFFFF;
    }}

    QPushButton#QuickTile {{
        background-color: rgba(10, 17, 32, 0.92);
        color: #DDE9FA;
        border: 1px solid rgba(0, 229, 255, 0.42);
        border-radius: 10px;
        padding: 8px 6px;
        font-size: 11px;
        font-weight: 600;
    }}
    QPushButton#QuickTile:hover {{
        border-color: {p['accent_primary']};
        background-color: rgba(255, 42, 75, 0.18);
        color: #FFFFFF;
    }}

    QPushButton#PillMicOff {{
        background-color: rgba(0, 229, 255, 0.18);
        color: #00E5FF;
        border: 1.8px solid #00E5FF;
        border-radius: 20px;
        padding: 0px;
    }}
    QPushButton#PillMicOff:hover {{
        background-color: rgba(0, 229, 255, 0.32);
    }}
    QPushButton#PillMicOn {{
        background-color: #FF243C;
        color: #FFFFFF;
        border: 1.8px solid #FF8A9A;
        border-radius: 20px;
        padding: 0px;
    }}

    QPushButton#PillSend {{
        background-color: rgba(0, 229, 255, 0.18);
        color: #00E5FF;
        border: 1.5px solid #00E5FF;
        border-radius: 18px;
        padding: 4px 14px;
        font-weight: 700;
    }}
    QPushButton#PillSend:hover {{
        background-color: #00E5FF;
        color: #050811;
    }}

    QPushButton#WindowControl {{
        background-color: rgba(12, 20, 38, 0.85);
        border: 1px solid rgba(0, 229, 255, 0.45);
        border-radius: 6px;
        padding: 3px 9px;
        font-weight: 700;
        color: #00E5FF;
    }}
    QPushButton#WindowControl:hover {{
        background-color: rgba(0, 229, 255, 0.2);
        color: #FFFFFF;
    }}
    QPushButton#WindowClose {{
        background-color: rgba(12, 20, 38, 0.85);
        border: 1px solid rgba(255, 42, 75, 0.55);
        border-radius: 6px;
        padding: 3px 9px;
        font-weight: 700;
        color: #FF5C77;
    }}
    QPushButton#WindowClose:hover {{
        background-color: {p['danger']};
        color: #FFFFFF;
    }}

    QLabel#StatusBadgeOnline {{
        background-color: rgba(16, 40, 34, 0.85);
        color: {p['success']};
        border: 1.5px solid {p['success']};
        border-radius: 12px;
        padding: 4px 14px;
        font-size: 11px;
        font-weight: 800;
        letter-spacing: 1px;
    }}
    QLabel#StatusBadgeOffline {{
        background-color: rgba(48, 22, 22, 0.88);
        color: {p['warning']};
        border: 1.5px solid {p['accent_primary']};
        border-radius: 12px;
        padding: 4px 14px;
        font-size: 11px;
        font-weight: 800;
        letter-spacing: 1px;
    }}

    QTableWidget, QListWidget {{
        background-color: {p['bg_input']};
        border: 1px solid {p['border']};
        border-radius: 10px;
        gridline-color: {p['border']};
        alternate-background-color: {p['bg_panel']};
    }}
    QHeaderView::section {{
        background-color: {p['bg_card']};
        color: {p['accent_secondary']};
        border: none;
        border-bottom: 1px solid {p['border']};
        padding: 6px 8px;
        font-weight: 700;
    }}

    QProgressBar {{
        background-color: rgba(6, 10, 20, 0.95);
        border: 1px solid rgba(255, 42, 75, 0.45);
        border-radius: 6px;
        text-align: center;
        height: 14px;
        font-size: 10px;
        color: #FFFFFF;
    }}
    QProgressBar::chunk {{
        background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 #B8112E, stop:1 #FF2A4B);
        border-radius: 5px;
    }}

    QTabWidget::pane {{
        border: 1.5px solid rgba(0, 229, 255, 0.35);
        border-radius: 12px;
        background-color: rgba(9, 15, 29, 0.9);
        padding: 8px;
    }}
    QTabBar::tab {{
        background-color: {p['bg_card']};
        color: {p['text_muted']};
        border: 1px solid {p['border']};
        border-bottom: none;
        border-top-left-radius: 8px;
        border-top-right-radius: 8px;
        padding: 8px 14px;
        margin-right: 4px;
        font-weight: 600;
    }}
    QTabBar::tab:selected {{
        background-color: {p['bg_panel']};
        color: {p['accent_secondary']};
        border-color: {p['accent_secondary']};
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 7px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: rgba(0, 229, 255, 0.35);
        border-radius: 3px;
        min-height: 24px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {p['accent_primary']};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """
