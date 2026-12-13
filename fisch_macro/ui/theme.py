"""Colors, fonts and the Qt style sheet for the ocean theme."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPalette
from PySide6.QtWidgets import QProxyStyle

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
    # Underwater background and frosted glass
    water_top: str = "#8AD8EE"     # sunlit surface
    water_mid: str = "#2B8EC2"
    water_low: str = "#0B4F7E"
    water_floor: str = "#062E4E"
    glass_tint: str = "rgba(255, 255, 255, 0.10)"
    glass_shade: str = "rgba(4, 28, 52, 0.30)"   # darkens the frosted background so text stays readable
    glass_border: str = "rgba(255, 255, 255, 0.26)"
    glass_hover: str = "rgba(255, 255, 255, 0.16)"
    field: str = "rgba(255, 255, 255, 0.10)"
    glow: str = "#7DEBFF"


DEEP_SEA = Palette(
    abyss="#06365A", deep="#0A4670", deep_low="#062E4E", sidebar="#0A4670", panel="#10527E",
    panel_soft="#0C4A74", border="#3E86B0", border_hi="#6AA9CF", seafoam="#5FE3F5", seafoam_text="#9EF2FF",
    coral="#FF9F6B", coral_text="#FFC9A3", sand="#B8925A", sand_dark="#9C7744", kelp="#2F9E6E",
    kelp_light="#3FB87F", sunfish="#FFD166", pink="#FF9FB2", text="#F2FBFF", mist="#D3EDF8",
    faint="#C0E0EF", on_accent="#04263F", nav_active="#2A79A6", grid="#3E7EA6", dark=True,
)

SHALLOW_WATER = Palette(
    abyss="#CFEFF2", deep="#E3F8F9", deep_low="#BFE7EC", sidebar="#D4F1F3", panel="#F6FEFF",
    panel_soft="#E6F7F9", border="#93CDD6", border_hi="#5FB3C0", seafoam="#13A98F", seafoam_text="#0B7F6C",
    coral="#E8743F", coral_text="#B9531F", sand="#D9B57A", sand_dark="#BF975A", kelp="#2F9E6E",
    kelp_light="#3FB87F", sunfish="#F2B53A", pink="#F27F98", text="#0B3445", mist="#3E6B7C",
    faint="#4B7584", on_accent="#FFFFFF", nav_active="#B5E8EC", grid="#C9E8EC", dark=False,
    water_top="#D2F4FA", water_mid="#8ED6EA", water_low="#4FAFD2", water_floor="#2E8AB5",
    glass_tint="rgba(255, 255, 255, 0.55)", glass_shade="rgba(255, 255, 255, 0.10)",
    glass_border="rgba(255, 255, 255, 0.75)", glass_hover="rgba(255, 255, 255, 0.70)",
    field="rgba(255, 255, 255, 0.60)", glow="#13A98F",
)

PALETTES = {"deep_sea": DEEP_SEA, "shallow_water": SHALLOW_WATER}
HEADING_FAMILY = "Fredoka"
BODY_FAMILY = "Inter"


def load_fonts() -> None:
    """Registers the bundled fonts; falls back to the system UI font if one is missing."""
    fonts = resource_dir() / "assets" / "fonts"
    for file, attr in (("Fredoka-SemiBold.ttf", "HEADING_FAMILY"), ("Inter.ttf", "BODY_FAMILY")):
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
QMainWindow {{ background: {p.water_floor}; }}
QDialog {{ background: {p.abyss}; }}
QToolTip {{ background: {p.panel_soft}; color: {p.text}; border: 1px solid {p.border_hi}; padding: 6px; border-radius: 6px; }}

#TopBar, #Sidebar {{ background: transparent; }}
QLabel#Brand {{ font-family: "{HEADING_FAMILY}"; font-size: 19px; font-weight: 600; }}
QLabel#Tagline {{ color: {p.mist}; font-size: 11px; }}
#Transparent, #PageBody, QScrollArea#PageScroll, QScrollArea#PageScroll > QWidget > QWidget {{ background: transparent; }}
QScrollArea {{ border: none; background: transparent; }}

QLabel#H1 {{ font-family: "{HEADING_FAMILY}"; font-size: 26px; font-weight: 600; }}
QLabel#H2 {{ font-family: "{HEADING_FAMILY}"; font-size: 15px; font-weight: 600; color: {p.seafoam_text}; }}
QLabel#CardTitle {{ font-family: "{HEADING_FAMILY}"; font-size: 14px; font-weight: 600; }}
QLabel#Muted {{ color: {p.mist}; font-size: 12px; }}
QLabel#Faint {{ color: {p.faint}; font-size: 12px; }}
QLabel#StatLabel {{ color: {p.mist}; font-size: 12px; }}
QLabel#StatValue {{ font-family: "{HEADING_FAMILY}"; font-size: 26px; font-weight: 600; }}
QLabel#BigValue {{ font-family: "{HEADING_FAMILY}"; font-size: 22px; font-weight: 600; }}
QLabel#StatSub {{ color: {p.seafoam_text}; font-size: 12px; }}
QLabel#TimerValue {{ font-size: 18px; font-weight: 600; }}
QLabel#Tip {{ color: {p.text}; background: {p.field}; border-radius: 10px; padding: 8px 10px; font-size: 12px; }}
QLabel#Banner {{ background: {p.coral}; color: {p.on_accent}; padding: 8px 14px; font-weight: 600; border-radius: 12px; }}
QLabel#DemoBadge {{ background: transparent; color: {p.sunfish}; border: 1px solid {p.sunfish}; border-radius: 10px; padding: 2px 8px; font-size: 11px; font-weight: 600; }}
QLabel#Chip {{ border-radius: 15px; padding: 0 14px; min-height: 30px; max-height: 30px; font-weight: 600; background: {p.field}; border: 1px solid {p.glass_border}; color: {p.mist}; }}
QLabel#Chip[active="true"] {{ color: {p.seafoam_text}; border-color: {p.seafoam}; }}
QLabel#Chip[failed="true"] {{ color: {p.coral_text}; border-color: {p.coral}; }}
QLabel#LogView, QPlainTextEdit#LogView {{ font-family: Consolas, "Cascadia Mono", monospace; font-size: 12px; color: {p.mist}; }}
QLabel a {{ color: {p.seafoam_text}; }}

QFrame#Card, QFrame#SettingRow {{ background: transparent; border: none; }}
QFrame#Preview {{ background: {p.glass_shade}; border: 1px dashed {p.glass_border}; border-radius: 12px; }}

QPushButton {{ background: {p.field}; border: 1px solid {p.glass_border}; border-radius: 12px; padding: 7px 14px; color: {p.text}; }}
QPushButton:hover {{ background: {p.glass_hover}; border-color: {p.seafoam}; }}
QPushButton:disabled {{ color: {p.faint}; background: transparent; }}
QPushButton#Primary {{ background: {p.seafoam}; color: {p.on_accent}; border: none; font-weight: 700; }}
QPushButton#Primary:hover {{ background: {p.seafoam_text}; }}
QPushButton#Primary:disabled {{ background: {p.field}; color: {p.faint}; }}
QPushButton#Outline {{ border: 1px solid {p.seafoam}; color: {p.seafoam_text}; }}
QPushButton#Danger {{ border: 1px solid {p.coral}; color: {p.coral_text}; }}
QPushButton#Run {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p.seafoam_text}, stop:1 {p.seafoam}); color: {p.on_accent}; border: 1px solid {p.glow}; border-radius: 14px; font-weight: 700; font-size: 15px; min-height: 42px; max-height: 42px; min-width: 120px; padding: 0 18px; }}
QPushButton#Run[running="true"] {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p.coral_text}, stop:1 {p.coral}); border-color: {p.coral_text}; }}
QPushButton#TopButton {{ min-height: 42px; max-height: 42px; padding: 0 16px; }}
QComboBox#TopCombo {{ min-height: 30px; max-height: 30px; }}
QPushButton#Info {{ min-width: 20px; max-width: 20px; min-height: 20px; max-height: 20px; padding: 0; border-radius: 10px; background: {p.field}; color: {p.seafoam_text}; font-size: 11px; font-weight: 700; }}
QPushButton#Link {{ background: transparent; border: none; padding: 0 4px; color: {p.seafoam_text}; text-decoration: underline; font-size: 12px; }}
QPushButton#Nav {{ text-align: left; background: transparent; border: 1px solid transparent; border-radius: 14px; padding: 0 14px; min-height: 42px; color: {p.text}; font-size: 14px; }}
QPushButton#Nav:hover {{ background: {p.field}; }}
QPushButton#Nav:checked {{ background: {p.glass_hover}; border: 1px solid {p.glass_border}; color: {p.text}; font-weight: 600; }}
QPushButton#Hotkey {{ min-width: 90px; min-height: 30px; background: {p.field}; color: {p.seafoam_text}; font-weight: 600; }}
QPushButton#Hotkey[listening="true"] {{ border: 2px solid {p.sunfish}; color: {p.sunfish}; }}

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{ background: {p.field}; border: 1px solid {p.glass_border}; border-radius: 10px; padding: 5px 10px; min-height: 20px; selection-background-color: {p.seafoam}; selection-color: {p.on_accent}; }}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{ border-color: {p.seafoam}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 12px; }}
QPushButton::menu-indicator {{ image: url("{chevron}"); subcontrol-position: right center; right: 8px; width: 10px; }}
QPushButton#TopButton[hasMenu="true"] {{ padding-right: 26px; }}
QComboBox QAbstractItemView {{ background: {p.panel}; border: 1px solid {p.border_hi}; selection-background-color: {p.nav_active}; selection-color: {p.seafoam_text}; outline: none; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: none; }}

QSlider::groove:horizontal {{ height: 6px; background: {p.field}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {p.seafoam}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {p.seafoam}; border: 2px solid {p.on_accent}; width: 14px; margin: -6px 0; border-radius: 9px; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 38px; height: 20px; border-radius: 10px; background: {p.field}; border: 1px solid {p.glass_border}; image: none; }}
QCheckBox::indicator:checked {{ background: {p.seafoam}; border-color: {p.seafoam}; }}

QTableWidget {{ background: transparent; border: none; gridline-color: {p.glass_border}; alternate-background-color: {p.field}; }}
QTableWidget::item {{ padding: 4px; }}
QTableWidget::item:selected {{ background: {p.glass_hover}; color: {p.seafoam_text}; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: transparent; color: {p.mist}; border: none; border-bottom: 1px solid {p.glass_border}; padding: 6px 4px; font-weight: 600; }}
QTableCornerButton::section {{ background: transparent; border: none; }}
QListWidget {{ background: {p.field}; border: 1px solid {p.glass_border}; border-radius: 14px; padding: 4px; }}
QListWidget::item {{ padding: 8px; border-radius: 6px; }}
QListWidget::item:selected {{ background: {p.glass_hover}; color: {p.seafoam_text}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.glass_border}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {p.glass_hover}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p.glass_border}; border-radius: 4px; min-width: 30px; }}
QMessageBox QLabel {{ color: {p.text}; }}
"""


OUTLINE_OFFSETS = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]


def is_light(color: QColor) -> bool:
    return color.alpha() > 0 and (0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()) > 170


def outline_pen_color() -> QColor:
    c = QColor("#000000")
    c.setAlphaF(0.85)
    return c


def draw_outlined_text(p: QPainter, rect, flags, text: str) -> None:
    """Draws text with the painter's current pen, with a thin black outline if that pen is light."""
    pen = p.pen()
    if OUTLINE["on"] and is_light(pen.color()):
        p.save()
        p.setPen(outline_pen_color())
        for dx, dy in OUTLINE_OFFSETS:
            p.drawText(rect.translated(dx, dy), flags, text)
        p.restore()
    p.drawText(rect, flags, text)


OUTLINE = {"on": True}


class OutlineStyle(QProxyStyle):
    """Gives light text in labels, buttons and menus a thin black outline so it reads over the water."""

    def drawItemText(self, p: QPainter, rect, flags, pal: QPalette, enabled: bool, text: str,
                     role=QPalette.NoRole) -> None:
        if OUTLINE["on"] and text:
            color = p.pen().color() if role == QPalette.NoRole else pal.color(
                QPalette.Active if enabled else QPalette.Disabled, role)
            if is_light(color):
                p.save()
                p.setPen(outline_pen_color())
                for dx, dy in OUTLINE_OFFSETS:
                    p.drawText(rect.translated(QPoint(dx, dy)), flags, text)
                p.restore()
        super().drawItemText(p, rect, flags, pal, enabled, text, role)
