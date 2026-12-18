from pathlib import Path

import tomlkit

from fisch_macro.settings import generate, schema
from fisch_macro.settings.store import SettingsStore

ROOT = Path(__file__).resolve().parent.parent


def test_every_setting_has_text_and_valid_default():
    for s in schema.all_settings():
        assert s.summary and s.details, s.path
        assert s.coerce(s.default) == s.default or s.type == "color", s.path
        if s.type in ("int", "float"):
            assert s.min <= s.default <= s.max, s.path


def test_shipped_default_file_is_up_to_date():
    shipped = (ROOT / "docs" / "default_settings.toml").read_text(encoding="utf-8")
    assert shipped == generate.default_text(), "run: python -m fisch_macro.settings.generate"
    tomlkit.parse(shipped)


def test_round_trip_keeps_comments(tmp_path):
    store = SettingsStore(tmp_path / "settings.toml")
    assert store.load().ok
    store.set("casting.hold_ms", 1234)
    text = (tmp_path / "settings.toml").read_text(encoding="utf-8")
    assert "hold_ms = 1234" in text
    assert "# Cast hold time:" in text
    again = SettingsStore(tmp_path / "settings.toml")
    again.load()
    assert again.get("casting.hold_ms") == 1234


def test_out_of_range_and_wrong_type_are_fixed(tmp_path):
    path = tmp_path / "settings.toml"
    path.write_text(generate.default_text().replace("hold_ms = 900", "hold_ms = 99999")
                    .replace('log_level = "info"', 'log_level = "neon"'), encoding="utf-8")
    store = SettingsStore(path)
    result = store.load()
    assert result.ok
    assert store.get("casting.hold_ms") == 5000
    assert store.get("general.log_level") == "info"
    assert len(result.warnings) == 2


def test_broken_file_keeps_last_good_values(tmp_path):
    path = tmp_path / "settings.toml"
    store = SettingsStore(path)
    store.load()
    store.set("casting.hold_ms", 1500)
    path.write_text(path.read_text(encoding="utf-8") + "\nthis is = = broken\n", encoding="utf-8")
    assert store.changed_on_disk()
    result = store.load()
    assert not result.ok and "line" in result.error
    assert store.get("casting.hold_ms") == 1500


def test_profiles(tmp_path):
    store = SettingsStore(tmp_path / "settings.toml")
    store.load()
    store.new_profile("Rapid rod", copy_from="Default")
    store.set_active_profile("Rapid rod")
    store.set("rod.name", "Rapid Rod")
    store.rename_profile("Rapid rod", "Speedy")
    assert store.active_profile == "Speedy"
    store.export_profile("Speedy", tmp_path / "exp.toml")
    assert store.import_profile(tmp_path / "exp.toml") == ["Speedy (2)"]
    store.delete_profile("Default")
    again = SettingsStore(tmp_path / "settings.toml")
    again.load()
    assert again.profile_names() == ["Speedy", "Speedy (2)"]
    assert again.get("rod.name") == "Rapid Rod"


def test_no_personal_paths_in_defaults():
    text = generate.default_text().lower()
    for bad in ("c:\\users", "/home/", "/api/webhooks/", "discord.com/api", "discordapp.com"):
        assert bad not in text


def test_notepad_ansi_file_is_read(tmp_path):
    path = tmp_path / "settings.toml"
    path.write_bytes(generate.default_text().replace("hold_ms = 900", "hold_ms = 950").encode("cp1252"))
    store = SettingsStore(path)
    result = store.load()
    assert result.ok and store.get("casting.hold_ms") == 950
    assert any("Windows-1252" in w for w in result.warnings)
