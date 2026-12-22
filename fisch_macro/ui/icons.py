"""Small line icons for the sidebar, drawn from inline SVG, plus the app's shark icon."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

PATHS = {
    "progress": '<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z"/><path d="M5 17a3 3 0 0 1 3-3h11"/>'
                '<path d="M9 8.5l1.6 1.6L14 6.8"/>',
    "home": '<path d="M3 11l9-7 9 7"/><path d="M5 9.5V20h5v-6h4v6h5V9.5"/>',
    "stats": '<path d="M3 21h18"/><path d="M6 17v-6M11 17V5M16 17v-9M21 17v-4"/>',
    "dashboard": '<rect x="3" y="3" width="7" height="9" rx="2"/><rect x="14" y="3" width="7" height="5" rx="2"/>'
                 '<rect x="14" y="12" width="7" height="9" rx="2"/><rect x="3" y="16" width="7" height="5" rx="2"/>',
    "fishing": '<path d="M5 3v12a5 5 0 0 0 10 0v-2"/><path d="M15 13l-2 2"/><path d="M15 13l2 2"/>'
               '<path d="M5 3h3"/>',
    "detection": '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/><path d="M3 7V3h4"/>'
                 '<path d="M21 7V3h-4"/>',
    "safety": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
    "alerts": '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.9 1.9 0 0 0 3.4 0"/>',
    "discord": '<path d="M4 5h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-9l-5 4v-4H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z"/>'
               '<path d="M8 11h.01M12 11h.01M16 11h.01"/>',
    "hotkeys": '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01'
               'M18 10h.01M7 14h10"/>',
    "profiles": '<circle cx="9" cy="8" r="3.5"/><path d="M3 20a6 6 0 0 1 12 0"/><path d="M16 4a3.5 3.5 0 0 1 0 7"/>'
                '<path d="M18 14a6 6 0 0 1 3 6"/>',
    "screenshots": '<rect x="3" y="6" width="18" height="14" rx="2"/><circle cx="12" cy="13" r="3.5"/><path d="M8 6l1.5-2h5L16 6"/>',
    "appraise": '<path d="M12 3l2.5 5 5.5.8-4 3.9.9 5.5L12 15.6 7.1 18.2l.9-5.5-4-3.9 5.5-.8z"/>',
    "history": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "calculators": '<rect x="5" y="2" width="14" height="20" rx="2"/><path d="M8 6h8v4H8z"/>'
                   '<path d="M8 14h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01M16 18h.01"/>',
    "gear": '<path d="M4 20L14.5 9.5"/><path d="M13 8l3 3"/><path d="M17 2.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1'
            '-2.1-.9 2.1-.9z"/><path d="M8 3.5l.5 1.2 1.2.5-1.2.5L8 6.9l-.5-1.2-1.2-.5 1.2-.5zM19.5 12.5l.5 1.2'
            ' 1.2.5-1.2.5-.5 1.2-.5-1.2-1.2-.5 1.2-.5z"/>',
    "modules": '<path d="M12 2l9 5v10l-9 5-9-5V7z"/><path d="M12 12l9-5M12 12v10M12 12L3 7"/>',
    "general": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1'
               'a1.7 1.7 0 0 0-2.9 1.2V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-2.9-1.2l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1'
               'A1.7 1.7 0 0 0 3.1 14H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.2-2.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1'
               'A1.7 1.7 0 0 0 10 3.1V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 2.9 1.2l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1'
               'A1.7 1.7 0 0 0 20.9 10H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6M12 17h.01"/>',
    "health": '<path d="M3 12h4l2-5 4 10 2-5h6"/>',
    "about": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/>',
    "app": '<path d="M3 12c4-6 10-6 14 0-4 6-10 6-14 0z"/><path d="M17 12l4-3v6z"/>',
}


# Bright colors for the sidebar icons: each section gets its own, like stickers on the glass.
SECTION_COLORS = {"home": "#7DF1FF", "fishing": "#9DB4FF", "stats": "#7FF0D8", "calculators": "#C9A0FF",
                  "gear": "#FF8BDB", "progress": "#9CF5A8",
                  "alerts": "#FFD166", "general": "#B7C2FF", "help": "#DCD5FF"}


def icon(name: str, color: str, size: int = 20, filled: bool = False) -> QIcon:
    """A line icon; `filled` also fills its shapes with a see-through wash of the color (a cartoon look)."""
    fill = f'fill="{color}" fill-opacity="0.35"' if filled else 'fill="none"'
    width = "2.3" if filled else "2"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" {fill} stroke="{color}" '
           f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">{PATHS[name]}</svg>')
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    renderer.render(p)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def app_icon(fill: str = "#4FE3C8", bg: str = "#06243D") -> QIcon:
    """The app's glass loop icon (assets/icon.png); falls back to a drawn fish if the picture is missing."""
    from fisch_macro.paths import resource_dir
    picture = resource_dir() / "assets" / "icon.png"
    if picture.is_file():
        src = QPixmap(str(picture))
        if not src.isNull():
            out = QIcon()
            for s in (16, 24, 32, 48, 64, 128, 256):
                out.addPixmap(src.scaled(s, s, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            return out
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect width="24" height="24" rx="6" '
           f'fill="{bg}"/><g fill="none" stroke="{fill}" stroke-width="2" stroke-linejoin="round">'
           f'{PATHS["app"]}</g></svg>')
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    out = QIcon()
    for s in (16, 32, 48, 256):
        pm = QPixmap(s, s)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        renderer.render(p)
        p.end()
        out.addPixmap(pm)
    return out
