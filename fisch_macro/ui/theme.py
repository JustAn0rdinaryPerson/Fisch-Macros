"""Colors, fonts and the Qt style sheet of the app's look (deep glow: painted bioluminescent art, violet glass)."""
from __future__ import annotations

import re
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
    mote_colors: tuple[str, ...] = ()   # colors of the drifting motes (empty = the glowing abyss colors)
    # Per-theme style
    heading: str = "Fredoka"      # heading font, one of FONT_FILES
    heading_weight: int = 600
    brand_size: int = 19          # the app name in the sidebar (wide fonts need a smaller size to fit)
    corner: float = 1.0           # how round the glass corners and buttons are (1 = the usual roundness)
    neon: str = ""                # if set, glass edges glow in this color
    brackets: str = ""            # if set, glowing corner brackets on the glass (a sci-fi HUD look)
    mosaic: bool = False          # a faint glowing triangle mosaic inside the glass panels
    accent_to: str = ""           # if set, accent buttons fade from `seafoam` to this color


# The app's one look since Dec 2026: painted bioluminescent swirls (assets/art), dark violet glass with a glowing
# triangle mosaic, a blue-to-violet accent and Lexend headings.
DEEP_GLOW = Palette(
    abyss="#0E0A33", deep="#140E44", deep_low="#0B0828", sidebar="#140E44", panel="#1C1458",
    panel_soft="#181150", border="#5A4BC8", border_hi="#9C8CFF", seafoam="#3F6FF0", seafoam_text="#B3C6FF",
    coral="#E8418F", coral_text="#FFB3DA", sand="#B8925A", sand_dark="#9C7744", kelp="#3DE0C4",
    kelp_light="#8EF5E2", sunfish="#FFD166", pink="#FF7AD9", text="#FFFFFF", mist="#DCD5FF",
    faint="#CBC4F4", on_accent="#FFFFFF", nav_active="#3A2C9E", grid="#4A3CA8", dark=True,
    water_top="#1A1256", water_mid="#140E44", water_low="#0E0A33", water_floor="#0B0828",
    glass_tint="rgba(120, 100, 255, 0.08)", glass_shade="rgba(17, 11, 60, 0.82)",
    glass_border="rgba(178, 156, 255, 0.42)", glass_hover="rgba(140, 120, 255, 0.28)",
    field="rgba(46, 32, 132, 0.62)", glow="#7DF1FF", scene="painted", particles="motes",
    mote_colors=("#7DF1FF", "#B79CFF", "#FF7AD9"), heading="Lexend", heading_weight=600, brand_size=18,
    mosaic=True, accent_to="#7B4DFF",
)
LOOK_PALETTE = DEEP_GLOW
DEEP_SEA = DEEP_GLOW   # older name, still used by a few painters as the fallback palette


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))


def build_palette(accent: str = "") -> Palette:
    """The app's palette, with its accent color swapped for `accent` ("#RRGGBB") if one is given."""
    pal = LOOK_PALETTE
    c = QColor(accent) if accent else QColor()
    if not c.isValid():
        return pal
    white, black = QColor("#FFFFFF"), QColor("#000000")
    light = (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) > 140
    text = _mix(c, white, 0.45) if pal.dark else _mix(c, black, 0.25)
    return replace(
        pal, seafoam=c.name().upper(), seafoam_text=text.name().upper(), accent_to="",
        glow=_mix(c, white, 0.25).name().upper(),
        on_accent=_mix(c, black, 0.78).name().upper() if light else "#FFFFFF",
    )
HEADING_FAMILY = "Fredoka"
BODY_FAMILY = "Inter"


HEADING_WEIGHT = 600
# The heading font (SIL Open Font License, see assets/fonts/OFL-Fredoka.txt)
# Lexend headings (SIL Open Font License, see assets/fonts/OFL-Lexend.txt)
FONT_FILES = {"Fredoka": "Fredoka-SemiBold.ttf", "Lexend": "Lexend-SemiBold.ttf"}
FONT_FAMILIES: dict[str, str] = {}   # font name -> the family name Qt registered it under


def load_fonts() -> None:
    """Registers the bundled fonts; falls back to the system UI font if one is missing."""
    global BODY_FAMILY, HEADING_FAMILY
    fonts = resource_dir() / "assets" / "fonts"
    fid = QFontDatabase.addApplicationFont(str(fonts / "Inter.ttf"))
    fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
    BODY_FAMILY = fams[0] if fams else "Segoe UI"
    for name, file in FONT_FILES.items():
        fid = QFontDatabase.addApplicationFont(str(fonts / file))
        fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        if fams:
            FONT_FAMILIES[name] = fams[0]
    HEADING_FAMILY = FONT_FAMILIES.get(LOOK_PALETTE.heading) or FONT_FAMILIES.get("Fredoka", "Segoe UI")


def use_heading(pal: Palette) -> None:
    """Switches the heading font to the theme's own (used by the style sheet and heading_font)."""
    global HEADING_FAMILY, HEADING_WEIGHT
    HEADING_FAMILY = FONT_FAMILIES.get(pal.heading) or FONT_FAMILIES.get("Fredoka") or HEADING_FAMILY
    HEADING_WEIGHT = pal.heading_weight


def heading_font(size: int, weight: QFont.Weight | None = None) -> QFont:
    f = QFont(HEADING_FAMILY)
    f.setPixelSize(size)
    f.setWeight(weight if weight is not None else QFont.Weight(HEADING_WEIGHT))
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


def _lighter(color: str) -> str:
    return QColor(color).lighter(118).name()


def stylesheet(p: Palette) -> str:
    use_heading(p)
    return _scale_corners(_stylesheet(p), p.corner)


def _scale_corners(css: str, k: float) -> str:
    """Makes every rounded corner in the style sheet rounder or sharper for the theme."""
    if k == 1.0:
        return css
    return re.sub(r"border-radius: (\d+)px", lambda m: f"border-radius: {max(2, round(int(m.group(1)) * k))}px", css)


def _stylesheet(p: Palette) -> str:
    chevron = (resource_dir() / "assets" / f"chevron_{'light' if p.dark else 'dark'}.svg").as_posix()
    # liquid glass controls: a lighter top, a bright top edge and a softer bottom edge
    f_top, f_bot = _rgba(p.field, 1.9), _rgba(p.field, 0.8)
    h_top, h_bot = _rgba(p.glass_hover, 1.7), _rgba(p.glass_hover, 0.9)
    e_hi, e_lo = _rgba(p.glass_border, 1.9), _rgba(p.glass_border, 0.55)
    glass = (f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {f_top}, stop:1 {f_bot}); "
             f"border: 1px solid {p.glass_border}; border-top-color: {e_hi}; border-bottom-color: {e_lo};")
    glass_hover = f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {h_top}, stop:1 {h_bot});"
    if p.accent_to:
        accent = (f"background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p.seafoam}, stop:1 {p.accent_to}); "
                  f"border: 1px solid {_rgba(p.seafoam_text, alpha=0.7)}; border-top-color: rgba(255, 255, 255, 0.55);")
    else:
        accent = (f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p.seafoam_text}, stop:0.55 {p.seafoam}, "
                  f"stop:1 {p.seafoam}); border: 1px solid {p.seafoam}; border-top-color: rgba(255, 255, 255, 0.75);")
    nav_on = (f"background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {_rgba(p.seafoam, alpha=0.55)}, "
              f"stop:1 {_rgba(p.accent_to, alpha=0.30)}); border: 1px solid {_rgba(p.border_hi, alpha=0.75)};"
              if p.accent_to else f"{glass} {glass_hover} border: 2px solid {p.glow};")
    accent_hover = (f"background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {_lighter(p.seafoam)}, "
                    f"stop:1 {_lighter(p.accent_to)});" if p.accent_to else f"background: {p.seafoam_text};")
    danger = (f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p.coral_text}, stop:0.55 {p.coral}, "
              f"stop:1 {p.coral}); border: 1px solid {p.coral}; border-top-color: rgba(255, 255, 255, 0.7);")
    return f"""
* {{ font-family: "{BODY_FAMILY}", "Segoe UI", sans-serif; font-size: 13px; color: {p.text}; }}
QMainWindow {{ background: {p.water_floor}; }}
QDialog {{ background: {p.abyss}; }}
QToolTip {{ background: {p.panel_soft}; color: {p.text}; border: 1px solid {p.border_hi}; padding: 6px; border-radius: 6px; }}

#TopBar, #Sidebar {{ background: transparent; }}
QLabel#Brand {{ font-family: "{HEADING_FAMILY}"; font-size: {p.brand_size}px; font-weight: {HEADING_WEIGHT}; }}
QLabel#Tagline {{ color: {p.mist}; font-size: 11px; }}
#Transparent, #PageBody, QScrollArea#PageScroll, QScrollArea#PageScroll > QWidget > QWidget {{ background: transparent; }}
QScrollArea {{ border: none; background: transparent; }}

QLabel#H1 {{ font-family: "{HEADING_FAMILY}"; font-size: 26px; font-weight: {HEADING_WEIGHT}; }}
QLabel#H2 {{ font-family: "{HEADING_FAMILY}"; font-size: 15px; font-weight: {HEADING_WEIGHT}; color: {p.seafoam_text}; }}
QLabel#CardTitle {{ font-family: "{HEADING_FAMILY}"; font-size: 14px; font-weight: {HEADING_WEIGHT}; }}
QLabel#HeroTitle {{ font-family: "{HEADING_FAMILY}"; font-size: 34px; font-weight: {HEADING_WEIGHT}; }}
QLabel#HeroLine {{ color: {p.mist}; font-size: 14px; }}
QLabel#HeroStatus {{ color: #CFFAFF; background: {_rgba(p.glow, alpha=0.14)}; border: 1px solid {_rgba(p.glow, alpha=0.45)}; border-radius: 12px; padding: 3px 4px; font-size: 12px; font-weight: 600; }}
QLabel#Muted {{ color: {p.mist}; font-size: 12px; }}
QLabel#Faint {{ color: {p.faint}; font-size: 12px; }}
QLabel#StatLabel {{ color: {p.mist}; font-size: 12px; }}
QLabel#StatValue {{ font-family: "{HEADING_FAMILY}"; font-size: 26px; font-weight: {HEADING_WEIGHT}; }}
QLabel#BigValue {{ font-family: "{HEADING_FAMILY}"; font-size: 22px; font-weight: {HEADING_WEIGHT}; }}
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
QPushButton#Primary:hover {{ {accent_hover} }}
QPushButton#Primary:disabled {{ background: {p.field}; color: {p.faint}; border-color: {p.glass_border}; }}
QPushButton#Segment {{ min-height: 34px; padding: 0 18px; border-radius: 17px; font-weight: 600; color: {p.mist}; }}
QPushButton#Segment:checked {{ {accent} color: {p.on_accent}; }}
QPushButton#Tab {{ min-height: 38px; padding: 0 18px; border-radius: 10px; background: {_rgba(p.panel, alpha=0.92)}; border: 1px solid {p.glass_border}; border-bottom: 3px solid {_rgba(p.abyss, alpha=0.9)}; color: {p.text}; font-weight: 600; }}
QPushButton#Tab:hover {{ background: {p.nav_active}; border-color: {p.glow}; }}
QPushButton#Tab:checked {{ background: {p.seafoam}; border: 1px solid {p.seafoam_text}; border-bottom: 3px solid {_rgba(p.on_accent, alpha=0.55)}; color: {p.on_accent}; font-weight: 700; }}
QPushButton#Outline {{ border: 1px solid {p.seafoam}; color: {p.seafoam_text}; }}
QPushButton#Danger {{ border: 1px solid {p.coral}; color: {p.coral_text}; }}
QPushButton#Run {{ {accent} color: {p.on_accent}; border-radius: 21px; font-weight: 700; font-size: 15px; min-height: 42px; max-height: 42px; min-width: 120px; padding: 0 18px; }}
QPushButton#Run:hover {{ {accent_hover} }}
QPushButton#Run[running="true"] {{ {danger} }}
QPushButton#TopButton {{ min-height: 42px; max-height: 42px; padding: 0 18px; border-radius: 21px; }}
QComboBox#TopCombo {{ min-height: 30px; max-height: 30px; border-radius: 16px; }}
QPushButton#Info {{ min-width: 20px; max-width: 20px; min-height: 20px; max-height: 20px; padding: 0; border-radius: 10px; color: {p.seafoam_text}; font-size: 11px; font-weight: 700; }}
QPushButton#Link {{ background: transparent; border: none; padding: 0 4px; color: {p.seafoam_text}; text-decoration: underline; font-size: 12px; }}
QPushButton#Nav {{ text-align: left; background: transparent; border: 1px solid transparent; border-radius: 22px; padding: 0 16px; min-height: 44px; color: {p.text}; font-size: 15px; }}
QPushButton#Nav:hover {{ background: {p.field}; }}
QPushButton#Nav:checked {{ {nav_on} color: {p.text}; font-weight: 600; }}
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
QTreeView::indicator {{ width: 15px; height: 15px; border-radius: 4px; background: {p.field}; border: 1px solid {p.mist}; }}
QTreeView::indicator:checked {{ background: {p.seafoam}; border-color: {p.seafoam}; }}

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
