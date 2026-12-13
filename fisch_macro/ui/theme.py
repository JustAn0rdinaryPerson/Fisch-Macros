"""Colors, fonts and the Qt style sheet for the ocean theme."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QFont, QFontDatabase

from fisch_macro.paths import resource_dir


@dataclass(frozen=True)
class Palette:
    abyss: str        # window background
    deep: str         # top bar, page background
    deep_low: str     # bottom of the page gradient
    sidebar: str
    panel: str        # cards
    panel_soft: str   # inputs, tips
    border: str
    border_hi: str
    seafoam: str      # start, highlights, charts
    seafoam_text: str
    coral: str        # stop, failures
    coral_text: str
    sand: str
    sand_dark: str
    kelp: str
    kelp_light: str
    sunfish: str
    pink: str
    text: str
    mist: str         # labels
    faint: str
    on_accent: str    # text on seafoam/coral buttons
    nav_active: str
    grid: str
    dark: bool


DEEP_SEA = Palette(
    abyss="#041A2E", deep="#06243D", deep_low="#031628", sidebar="#052038", panel="#0A3355",
    panel_soft="#062A47", border="#145079", border_hi="#1D6496", seafoam="#4FE3C8", seafoam_text="#7FF0DC",
    coral="#FF9F6B", coral_text="#FFC48F", sand="#B8925A", sand_dark="#9C7744", kelp="#2F9E6E",
    kelp_light="#3FB87F", sunfish="#FFD166", pink="#FF9FB2", text="#E8F7FF", mist="#9CC7E0",
    faint="#85B4D1", on_accent="#032033", nav_active="#0F4C6E", grid="#0D3A5E", dark=True,
)

SHALLOW_WATER = Palette(
    abyss="#CFEFF2", deep="#E3F8F9", deep_low="#BFE7EC", sidebar="#D4F1F3", panel="#F6FEFF",
    panel_soft="#E6F7F9", border="#93CDD6", border_hi="#5FB3C0", seafoam="#13A98F", seafoam_text="#0B7F6C",
    coral="#E8743F", coral_text="#B9531F", sand="#D9B57A", sand_dark="#BF975A", kelp="#2F9E6E",
    kelp_light="#3FB87F", sunfish="#F2B53A", pink="#F27F98", text="#0B3445", mist="#3E6B7C",
    faint="#55808F", on_accent="#FFFFFF", nav_active="#B5E8EC", grid="#C9E8EC", dark=False,
)

PALETTES = {"deep_sea": DEEP_SEA, "shallow_water": SHALLOW_WATER}
HEADING_FAMILY = "Fredoka"
BODY_FAMILY = "Inter"


def load_fonts() -> None:
    """Registers the bundled fonts; falls back to the system UI font if one is missing."""
    fonts = resource_dir() / "assets" / "fonts"
    for file, attr in (("Fredoka.ttf", "HEADING_FAMILY"), ("Inter.ttf", "BODY_FAMILY")):
        fid = QFontDatabase.addApplicationFont(str(fonts / file))
        fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        globals()[attr] = fams[0] if fams else "Segoe UI"


def heading_font(size: int, weight: QFont.Weight = QFont.DemiBold) -> QFont:
    f = QFont(HEADING_FAMILY)
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


def stylesheet(p: Palette) -> str:
    chevron = (resource_dir() / "assets" / f"chevron_{'light' if p.dark else 'dark'}.svg").as_posix()
    return f"""
* {{ font-family: "{BODY_FAMILY}", "Segoe UI", sans-serif; font-size: 13px; color: {p.text}; }}
QMainWindow, QDialog {{ background: {p.abyss}; }}
QToolTip {{ background: {p.panel_soft}; color: {p.text}; border: 1px solid {p.border_hi}; padding: 6px; border-radius: 6px; }}

#TopBar {{ background: {p.deep}; }}
#Sidebar {{ background: {p.sidebar}; border-right: 1px solid {p.border}; }}
#Transparent, #PageBody, QScrollArea#PageScroll, QScrollArea#PageScroll > QWidget > QWidget {{ background: transparent; }}
QScrollArea {{ border: none; background: transparent; }}

QLabel#H1 {{ font-family: "{HEADING_FAMILY}"; font-size: 22px; font-weight: 600; }}
QLabel#H2 {{ font-family: "{HEADING_FAMILY}"; font-size: 15px; font-weight: 600; color: {p.seafoam_text}; }}
QLabel#CardTitle {{ font-family: "{HEADING_FAMILY}"; font-size: 14px; font-weight: 600; }}
QLabel#Muted {{ color: {p.mist}; font-size: 12px; }}
QLabel#Faint {{ color: {p.faint}; font-size: 12px; }}
QLabel#StatLabel {{ color: {p.mist}; font-size: 12px; }}
QLabel#StatValue {{ font-size: 26px; font-weight: 700; }}
QLabel#StatSub {{ color: {p.seafoam_text}; font-size: 12px; }}
QLabel#TimerValue {{ font-size: 18px; font-weight: 600; }}
QLabel#Tip {{ color: {p.text}; background: {p.panel_soft}; border-radius: 8px; padding: 8px 10px; font-size: 12px; }}
QLabel#Banner {{ background: {p.coral}; color: {p.on_accent}; padding: 8px 14px; font-weight: 600; }}
QLabel#DemoBadge {{ background: transparent; color: {p.sunfish}; border: 1px solid {p.sunfish}; border-radius: 10px; padding: 2px 8px; font-size: 11px; font-weight: 600; }}
QLabel#Chip {{ border-radius: 13px; padding: 5px 12px; font-weight: 600; background: {p.grid}; color: {p.mist}; }}
QLabel#Chip[active="true"] {{ background: {p.nav_active}; color: {p.seafoam_text}; }}
QLabel#Chip[failed="true"] {{ background: {p.nav_active}; color: {p.coral_text}; }}
QLabel#LogView, QPlainTextEdit#LogView {{ font-family: Consolas, "Cascadia Mono", monospace; font-size: 12px; color: {p.mist}; }}
QLabel a {{ color: {p.seafoam_text}; }}

QFrame#Card {{ background: {p.panel}; border: 1px solid {p.border}; border-radius: 14px; }}
QFrame#SettingRow {{ background: {p.panel}; border: 1px solid {p.border}; border-radius: 12px; }}
QFrame#Preview {{ background: {p.abyss}; border: 1px dashed {p.border_hi}; border-radius: 10px; }}

QPushButton {{ background: transparent; border: 1px solid {p.border_hi}; border-radius: 8px; padding: 7px 14px; color: {p.text}; }}
QPushButton:hover {{ border-color: {p.seafoam}; }}
QPushButton:disabled {{ color: {p.faint}; border-color: {p.border}; }}
QPushButton#Primary {{ background: {p.seafoam}; color: {p.on_accent}; border: none; font-weight: 700; }}
QPushButton#Primary:hover {{ background: {p.seafoam_text}; }}
QPushButton#Primary:disabled {{ background: {p.border}; color: {p.faint}; }}
QPushButton#Outline {{ border: 1px solid {p.seafoam}; color: {p.seafoam_text}; }}
QPushButton#Danger {{ border: 1px solid {p.coral}; color: {p.coral_text}; }}
QPushButton#Run {{ background: {p.seafoam}; color: {p.on_accent}; border: none; border-radius: 8px; font-weight: 700; font-size: 15px; min-height: 44px; min-width: 110px; }}
QPushButton#Run[running="true"] {{ background: {p.coral}; }}
QPushButton#TopButton {{ min-height: 42px; padding: 0 14px; }}
QPushButton#Info {{ min-width: 20px; max-width: 20px; min-height: 20px; max-height: 20px; padding: 0; border-radius: 10px; background: {p.panel_soft}; color: {p.seafoam_text}; font-size: 11px; font-weight: 700; }}
QPushButton#Link {{ border: none; padding: 0 4px; color: {p.seafoam_text}; text-decoration: underline; font-size: 12px; }}
QPushButton#Nav {{ text-align: left; border: none; border-radius: 20px; padding: 0 14px; min-height: 40px; color: {p.text}; font-size: 14px; }}
QPushButton#Nav:hover {{ background: {p.grid}; }}
QPushButton#Nav:checked {{ background: {p.nav_active}; color: {p.seafoam_text}; font-weight: 600; }}
QPushButton#Hotkey {{ min-width: 90px; min-height: 30px; background: {p.panel_soft}; color: {p.seafoam_text}; font-weight: 600; }}
QPushButton#Hotkey[listening="true"] {{ border: 2px solid {p.sunfish}; color: {p.sunfish}; }}

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{ background: {p.panel_soft}; border: 1px solid {p.border_hi}; border-radius: 6px; padding: 5px 8px; min-height: 20px; selection-background-color: {p.seafoam}; selection-color: {p.on_accent}; }}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{ border-color: {p.seafoam}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 12px; }}
QPushButton::menu-indicator {{ image: url("{chevron}"); subcontrol-position: right center; right: 8px; width: 10px; }}
QPushButton#TopButton[hasMenu="true"] {{ padding-right: 26px; }}
QComboBox QAbstractItemView {{ background: {p.panel_soft}; border: 1px solid {p.border_hi}; selection-background-color: {p.nav_active}; selection-color: {p.seafoam_text}; outline: none; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: none; }}

QSlider::groove:horizontal {{ height: 6px; background: {p.grid}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {p.seafoam}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {p.seafoam}; border: 2px solid {p.on_accent}; width: 14px; margin: -6px 0; border-radius: 9px; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 38px; height: 20px; border-radius: 10px; background: {p.grid}; border: 1px solid {p.border_hi}; image: none; }}
QCheckBox::indicator:checked {{ background: {p.seafoam}; border-color: {p.seafoam}; }}

QTableWidget {{ background: transparent; border: none; gridline-color: {p.border}; alternate-background-color: {p.panel_soft}; }}
QTableWidget::item {{ padding: 4px; }}
QTableWidget::item:selected {{ background: {p.nav_active}; color: {p.seafoam_text}; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: transparent; color: {p.mist}; border: none; border-bottom: 1px solid {p.border}; padding: 6px 4px; font-weight: 600; }}
QTableCornerButton::section {{ background: transparent; border: none; }}
QListWidget {{ background: {p.panel}; border: 1px solid {p.border}; border-radius: 10px; padding: 4px; }}
QListWidget::item {{ padding: 8px; border-radius: 6px; }}
QListWidget::item:selected {{ background: {p.nav_active}; color: {p.seafoam_text}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {p.border_hi}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p.border}; border-radius: 4px; min-width: 30px; }}
QMessageBox QLabel {{ color: {p.text}; }}
"""
