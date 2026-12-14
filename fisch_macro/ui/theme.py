"""Colors, fonts and the Qt style sheet for every theme."""
from __future__ import annotations

from dataclasses import dataclass, replace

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
    scene: str = "ocean"          # which background painter draws this theme (ui/backgrounds.py)
    particles: str = "bubbles"    # what drifts over the background: bubbles, motes, stars or none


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

AURORA = Palette(
    abyss="#071A26", deep="#0B2433", deep_low="#050F1C", sidebar="#0B2433", panel="#12324A",
    panel_soft="#0E2A3E", border="#2F6680", border_hi="#58A3B8", seafoam="#6CF5C2", seafoam_text="#B4FFE3",
    coral="#FF8FA3", coral_text="#FFC2CD", sand="#3B4D5C", sand_dark="#2A3946", kelp="#2E8C6A",
    kelp_light="#47B98C", sunfish="#FFE08A", pink="#C79BFF", text="#F1FBFF", mist="#D4E9F2",
    faint="#B5D0DC", on_accent="#05271E", nav_active="#1D5A66", grid="#2F6680", dark=True,
    water_top="#060F26", water_mid="#0B2140", water_low="#0F3448", water_floor="#040A14",
    glass_tint="rgba(255, 255, 255, 0.09)", glass_shade="rgba(4, 14, 30, 0.34)",
    glass_border="rgba(255, 255, 255, 0.24)", glass_hover="rgba(255, 255, 255, 0.15)",
    glow="#8CFFD6", scene="aurora", particles="stars",
)

SUNSET = Palette(
    abyss="#2A1636", deep="#3A1D40", deep_low="#22102C", sidebar="#3A1D40", panel="#4A2547",
    panel_soft="#3F2042", border="#9A5A7A", border_hi="#D48A8F", seafoam="#FFC46B", seafoam_text="#FFE0A8",
    coral="#FF6B8B", coral_text="#FFB3C3", sand="#7A3F4F", sand_dark="#5C2C40", kelp="#3E7F78",
    kelp_light="#55A39A", sunfish="#FFE27A", pink="#FF9FC0", text="#FFF8F2", mist="#FFE6D8",
    faint="#F5D2C2", on_accent="#3A1A08", nav_active="#7A3A5A", grid="#9A5A7A", dark=True,
    water_top="#25214F", water_mid="#A8457A", water_low="#F08A5D", water_floor="#2A1636",
    glass_tint="rgba(255, 240, 230, 0.10)", glass_shade="rgba(40, 14, 40, 0.30)",
    glass_border="rgba(255, 236, 224, 0.30)", glass_hover="rgba(255, 240, 230, 0.17)",
    glow="#FFD79A", scene="sunset", particles="none",
)

ABYSS = Palette(
    abyss="#030A18", deep="#06122A", deep_low="#02060F", sidebar="#06122A", panel="#0D1A36",
    panel_soft="#0A1630", border="#33407A", border_hi="#6A62B8", seafoam="#C08BFF", seafoam_text="#E4D0FF",
    coral="#FF7A9C", coral_text="#FFC0D0", sand="#1A2140", sand_dark="#111733", kelp="#2BC7C9",
    kelp_light="#5CF2E6", sunfish="#7DF9FF", pink="#FF7AD9", text="#F4F1FF", mist="#DAD4F4",
    faint="#BDB5DE", on_accent="#1C0A33", nav_active="#2C2A66", grid="#33407A", dark=True,
    water_top="#0A1D3A", water_mid="#06122A", water_low="#040B1D", water_floor="#02050D",
    glass_tint="rgba(220, 210, 255, 0.08)", glass_shade="rgba(4, 6, 22, 0.36)",
    glass_border="rgba(230, 220, 255, 0.24)", glass_hover="rgba(230, 220, 255, 0.14)",
    glow="#D9A8FF", scene="abyss", particles="motes",
)

PEARL = Palette(
    abyss="#ECEAF6", deep="#F4F2FA", deep_low="#E3E4F3", sidebar="#F1EFF8", panel="#FFFFFF",
    panel_soft="#F4F3FA", border="#C9CBE4", border_hi="#9AA0D6", seafoam="#5B6CFF", seafoam_text="#3442D0",
    coral="#E2554F", coral_text="#B83A35", sand="#E9D3C2", sand_dark="#D9BBA6", kelp="#4FA58A",
    kelp_light="#6CC2A6", sunfish="#B97E0E", pink="#EE8FB4", text="#1B2232", mist="#465166",
    faint="#566076", on_accent="#FFFFFF", nav_active="#DCDDF5", grid="#D5D7EC", dark=False,
    water_top="#F7E8F1", water_mid="#E4E4FA", water_low="#D4ECF4", water_floor="#F1E4D8",
    glass_tint="rgba(255, 255, 255, 0.42)", glass_shade="rgba(255, 255, 255, 0.16)",
    glass_border="rgba(255, 255, 255, 0.85)", glass_hover="rgba(255, 255, 255, 0.66)",
    field="rgba(255, 255, 255, 0.55)", glow="#6F7DFF", scene="pearl", particles="none",
)

PALETTES = {
    "deep_sea": DEEP_SEA, "shallow_water": SHALLOW_WATER, "aurora": AURORA,
    "sunset": SUNSET, "abyss": ABYSS, "pearl": PEARL,
}


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))


def build_palette(theme_key: str, accent: str = "") -> Palette:
    """The palette for a theme, with its accent color swapped for `accent` ("#RRGGBB") if one is given."""
    pal = PALETTES.get(theme_key, DEEP_SEA)
    c = QColor(accent) if accent else QColor()
    if not c.isValid():
        return pal
    white, black = QColor("#FFFFFF"), QColor("#000000")
    light = (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) > 140
    text = _mix(c, white, 0.45) if pal.dark else _mix(c, black, 0.25)
    return replace(
        pal, seafoam=c.name().upper(), seafoam_text=text.name().upper(),
        glow=_mix(c, white, 0.25).name().upper(),
        on_accent=_mix(c, black, 0.78).name().upper() if light else "#FFFFFF",
    )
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


def _rgba(color: str, factor: float = 1.0, alpha: float | None = None) -> str:
    """A CSS rgba() string for a "#RRGGBB" or "rgba(...)" color, with its alpha scaled or replaced."""
    text = color.strip()
    if text.startswith("rgba("):
        r, g, b, a = (v.strip() for v in text[5:-1].split(","))
        r, g, b, a = int(r), int(g), int(b), float(a)
    else:
        c = QColor(text)
        r, g, b, a = c.red(), c.green(), c.blue(), 1.0
    a = alpha if alpha is not None else a * factor
    return f"rgba({r}, {g}, {b}, {max(0.0, min(1.0, a)):.3f})"


def stylesheet(p: Palette) -> str:
    chevron = (resource_dir() / "assets" / f"chevron_{'light' if p.dark else 'dark'}.svg").as_posix()
    # liquid glass controls: a lighter top, a bright top edge and a softer bottom edge
    f_top, f_bot = _rgba(p.field, 1.9), _rgba(p.field, 0.8)
    h_top, h_bot = _rgba(p.glass_hover, 1.7), _rgba(p.glass_hover, 0.9)
    e_hi, e_lo = _rgba(p.glass_border, 1.9), _rgba(p.glass_border, 0.55)
    glass = (f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {f_top}, stop:1 {f_bot}); "
             f"border: 1px solid {p.glass_border}; border-top-color: {e_hi}; border-bottom-color: {e_lo};")
    glass_hover = f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {h_top}, stop:1 {h_bot});"
    accent = (f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p.seafoam_text}, stop:0.55 {p.seafoam}, "
              f"stop:1 {p.seafoam}); border: 1px solid {p.seafoam}; border-top-color: rgba(255, 255, 255, 0.75);")
    danger = (f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p.coral_text}, stop:0.55 {p.coral}, "
              f"stop:1 {p.coral}); border: 1px solid {p.coral}; border-top-color: rgba(255, 255, 255, 0.7);")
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

QPushButton {{ {glass} border-radius: 16px; padding: 7px 16px; color: {p.text}; }}
QPushButton:hover {{ {glass_hover} border-color: {p.seafoam}; }}
QPushButton:pressed {{ background: {f_bot}; }}
QPushButton:disabled {{ color: {p.faint}; background: transparent; }}
QPushButton#Primary {{ {accent} color: {p.on_accent}; font-weight: 700; }}
QPushButton#Primary:hover {{ background: {p.seafoam_text}; }}
QPushButton#Primary:disabled {{ background: {p.field}; color: {p.faint}; border-color: {p.glass_border}; }}
QPushButton#Outline {{ border: 1px solid {p.seafoam}; color: {p.seafoam_text}; }}
QPushButton#Danger {{ border: 1px solid {p.coral}; color: {p.coral_text}; }}
QPushButton#Run {{ {accent} color: {p.on_accent}; border-radius: 21px; font-weight: 700; font-size: 15px; min-height: 42px; max-height: 42px; min-width: 120px; padding: 0 18px; }}
QPushButton#Run:hover {{ background: {p.seafoam_text}; }}
QPushButton#Run[running="true"] {{ {danger} }}
QPushButton#TopButton {{ min-height: 42px; max-height: 42px; padding: 0 18px; border-radius: 21px; }}
QComboBox#TopCombo {{ min-height: 30px; max-height: 30px; border-radius: 16px; }}
QPushButton#Info {{ min-width: 20px; max-width: 20px; min-height: 20px; max-height: 20px; padding: 0; border-radius: 10px; color: {p.seafoam_text}; font-size: 11px; font-weight: 700; }}
QPushButton#Link {{ background: transparent; border: none; padding: 0 4px; color: {p.seafoam_text}; text-decoration: underline; font-size: 12px; }}
QPushButton#Nav {{ text-align: left; background: transparent; border: 1px solid transparent; border-radius: 21px; padding: 0 14px; min-height: 42px; color: {p.text}; font-size: 14px; }}
QPushButton#Nav:hover {{ background: {p.field}; }}
QPushButton#Nav:checked {{ {glass} {glass_hover} color: {p.text}; font-weight: 600; }}
QPushButton#Hotkey {{ min-width: 90px; min-height: 30px; background: {p.field}; color: {p.seafoam_text}; font-weight: 600; }}
QPushButton#Hotkey[listening="true"] {{ border: 2px solid {p.sunfish}; color: {p.sunfish}; }}

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{ {glass} border-radius: 12px; padding: 5px 10px; min-height: 20px; selection-background-color: {p.seafoam}; selection-color: {p.on_accent}; }}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{ border-color: {p.seafoam}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 12px; }}
QPushButton::menu-indicator {{ image: url("{chevron}"); subcontrol-position: right center; right: 8px; width: 10px; }}
QPushButton#TopButton[hasMenu="true"] {{ padding-right: 26px; }}
QComboBox QAbstractItemView {{ background: {p.panel}; border: 1px solid {p.border_hi}; border-radius: 10px; padding: 4px; selection-background-color: {p.nav_active}; selection-color: {p.seafoam_text}; outline: none; }}
QMenu {{ background: {p.panel}; border: 1px solid {p.border_hi}; border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 8px; }}
QMenu::item:selected {{ background: {p.nav_active}; color: {p.seafoam_text}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: none; }}

QSlider::groove:horizontal {{ height: 6px; background: {p.field}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {p.seafoam}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFFFFF, stop:1 #E4ECF2); border: 1px solid rgba(0, 0, 0, 0.18); width: 18px; margin: -7px 0; border-radius: 10px; }}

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
QTreeWidget {{ background: {p.field}; border: 1px solid {p.glass_border}; border-radius: 14px; padding: 4px; }}
QTreeWidget::item {{ padding: 3px; }}
QTreeWidget::item:selected {{ background: {p.glass_hover}; color: {p.seafoam_text}; }}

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
