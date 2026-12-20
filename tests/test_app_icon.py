"""The app icon is the shark picture, in both the window and the packaged exe/installer."""
import struct

from fisch_macro.paths import resource_dir


def test_ico_has_windows_sizes():
    data = (resource_dir() / "assets" / "icon.ico").read_bytes()
    _, kind, count = struct.unpack("<HHH", data[:6])
    assert kind == 1
    sizes = {data[6 + 16 * i] or 256 for i in range(count)}
    assert {16, 32, 48, 256} <= sizes


def test_app_icon_uses_picture(qapp):
    from PySide6.QtGui import QPixmap

    from fisch_macro.ui import icons
    assert not QPixmap(str(resource_dir() / "assets" / "icon.png")).isNull()
    ic = icons.app_icon()
    assert 256 in [s.width() for s in ic.availableSizes()]


def test_sidebar_logo_is_the_shark(qapp):
    from fisch_macro.ui import theme
    from fisch_macro.ui.decor import BrandMark
    mark = BrandMark(theme.LOOK_PALETTE, 44)
    assert not mark.picture.isNull()


def test_shortcuts_share_the_apps_taskbar_id():
    """The taskbar shows a shortcut's icon only when the shortcut's AppUserModelID matches the app's."""
    import re
    root = resource_dir().parent
    app_id = re.search(r'SetCurrentProcessExplicitAppUserModelID\("([^"]+)"\)',
                       (root / "fisch_macro" / "app.py").read_text(encoding="utf-8")).group(1)
    iss = (root / "installer" / "FischyMacro.iss").read_text(encoding="utf-8")
    shortcuts = [ln for ln in iss.splitlines() if ln.startswith("Name:") and 'Filename: "{app}\\FischyMacro.exe"' in ln]
    assert len(shortcuts) == 2 and all(f'AppUserModelID: "{app_id}"' in ln for ln in shortcuts)
