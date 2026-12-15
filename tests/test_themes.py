"""Themes: every palette and background paints, accents apply, and only real picture files load."""
import pytest


def test_every_theme_is_a_setting_option_and_paints(qapp):
    from fisch_macro.settings import schema
    from fisch_macro.ui import backgrounds, theme
    options = {v for v, _ in schema.setting("general.theme").options}
    assert options == set(theme.PALETTES)
    assert len(options) >= 5
    for key, pal in theme.PALETTES.items():
        img = backgrounds.paint_background(320, 200, pal)
        assert (img.width(), img.height()) == (320, 200), key
        assert backgrounds.paint_background(64, 40, pal, decorations=False).width() == 64


def test_accent_color_replaces_the_theme_color():
    from fisch_macro.ui import theme
    assert theme.build_palette("aurora", "") is theme.AURORA
    pal = theme.build_palette("pearl", "#00FF00")
    assert pal.seafoam == "#00FF00"
    assert pal.on_accent != "#FFFFFF"          # bright green gets dark text
    assert theme.build_palette("abyss", "#202060").on_accent == "#FFFFFF"
    assert theme.build_palette("nope").scene == "ocean"


def test_color_and_image_settings_accept_empty_and_reject_junk():
    from fisch_macro.settings import schema
    accent = schema.setting("appearance.accent_color")
    assert accent.coerce("") == ""
    assert accent.coerce("#ff00aa") == "#FF00AA"
    with pytest.raises(ValueError):
        accent.coerce("pink")
    image = schema.setting("appearance.background_image")
    assert image.coerce("") == ""
    assert image.coerce(" C:/pics/sea.PNG ") == "C:/pics/sea.PNG"
    for bad in ("C:/Windows/notepad.exe", 5, "picture.svg", "\\\\evil-server\\share\\bg.png", "//evil/share/bg.png",
                "file://evil/bg.png"):
        with pytest.raises(ValueError):
            image.coerce(bad)


def test_background_picture_loading(qapp, tmp_path):
    from PySide6.QtGui import QColor, QImage
    from fisch_macro.ui import backgrounds
    good = tmp_path / "bg.png"
    img = QImage(64, 32, QImage.Format_ARGB32)
    img.fill(QColor("#336699"))
    img.save(str(good))
    loaded = backgrounds.load_image(str(good))
    assert loaded is not None and loaded.width() == 64
    filled = backgrounds.cover(loaded, 100, 100)
    assert (filled.width(), filled.height()) == (100, 100)
    fake = tmp_path / "fake.png"
    fake.write_bytes(b"not a picture")
    assert backgrounds.load_image(str(fake)) is None
    script = tmp_path / "x.exe"
    script.write_bytes(b"MZ")
    assert backgrounds.load_image(str(script)) is None
    assert backgrounds.load_image(str(tmp_path / "missing.png")) is None
    assert backgrounds.load_image("") is None
    assert backgrounds.load_image("\\\\evil-server\\share\\bg.png") is None


def test_blur_keeps_size_and_stays_valid():
    import numpy as np
    from fisch_macro.ui import backgrounds
    arr = np.random.default_rng(1).integers(0, 255, (40, 60, 4), dtype=np.uint8)
    arr[..., 3] = 255
    out = backgrounds.blur_array(arr, 20, 1.4)
    assert out.shape == arr.shape
    assert (out[..., :3] <= out[..., 3:4]).all()


def test_theme_fonts_and_corners(qapp):
    from fisch_macro.paths import resource_dir
    from fisch_macro.ui import theme
    fonts = resource_dir() / "assets" / "fonts"
    for key, pal in theme.PALETTES.items():
        assert pal.heading in theme.FONT_FILES, key
        assert (fonts / theme.FONT_FILES[pal.heading]).is_file(), key
        assert 0.1 <= pal.corner <= 1.0, key   # rounder than 1 would break Qt's pill-shaped buttons
    theme.load_fonts()
    assert set(theme.FONT_FAMILIES) == set(theme.FONT_FILES)
    css = theme.stylesheet(theme.GRID)
    assert theme.HEADING_FAMILY == theme.FONT_FAMILIES["Orbitron"]
    assert "border-radius: 21px" not in css and "border-radius: 7px" in css
    assert "border-radius: 21px" in theme.stylesheet(theme.DEEP_SEA)
    assert theme.HEADING_FAMILY == theme.FONT_FAMILIES["Fredoka"]
