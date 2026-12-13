"""2.0.3 Telegram menu/admin-panel UI tests."""
from app.bot.handlers import (
    admin_keyboard, home_keyboard, main_menu_keyboard, settings_keyboard,
)
from app.core.i18n import STRINGS


def _callbacks(keyboard):
    return [button.callback_data
            for row in keyboard.inline_keyboard for button in row]


def test_main_menu_has_buttons_and_hides_admin_from_users():
    callbacks = _callbacks(main_menu_keyboard("ps", is_admin=False))
    assert callbacks == [
        "menu:chat", "menu:agents", "menu:memory", "menu:tasks",
        "menu:search", "menu:status", "menu:settings", "menu:help",
    ]
    assert "menu:admin" not in callbacks


def test_main_menu_shows_admin_panel_to_admins():
    callbacks = _callbacks(main_menu_keyboard("ps", is_admin=True))
    assert callbacks[-1] == "menu:admin"


def test_admin_panel_buttons():
    assert _callbacks(admin_keyboard("ps")) == [
        "admin:stats", "admin:users", "admin:plugins", "admin:system",
        "menu:home",
    ]


def test_settings_and_home_buttons():
    assert _callbacks(settings_keyboard("fa")) == [
        "lang:ps", "lang:fa", "lang:en", "menu:home",
    ]
    assert _callbacks(home_keyboard("en")) == ["menu:home"]


def test_all_languages_have_same_ui_keys():
    assert set(STRINGS["ps"]) == set(STRINGS["fa"]) == set(STRINGS["en"])
    for lang in ("ps", "fa", "en"):
        assert "/menu" in STRINGS[lang]["help"]
        assert "/admin" in STRINGS[lang]["help"]
        assert "{provider}" in STRINGS[lang]["status"]
