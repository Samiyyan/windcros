import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from windcros.discord_rpc import DISCORD_APP_ID, DiscordRPCManager, build_activity
from windcros.settings import Settings


def make_settings(tmp_path, **values):
    settings = Settings(tmp_path / "settings.json")
    settings.update(values)
    return settings


def test_app_id():
    assert DISCORD_APP_ID == "1581973596123697154"


def test_disabled_by_default_returns_none(tmp_path):
    settings = make_settings(tmp_path)
    assert build_activity(settings, "Example", "https://example.com", start_ts=1000.0) is None


def test_current_page_title_and_domain_privacy(tmp_path):
    settings = make_settings(tmp_path, discord_rpc_enabled=True)
    activity = build_activity(settings, "Example Domain", "https://example.com/path?secret=1", start_ts=1000.0)
    assert activity["details"] == "Example Domain"
    assert activity["state"] == "Windcros"  # domain hidden by default
    assert activity["start"] == 1000

    settings.set("discord_show_domain", True)
    activity = build_activity(settings, "Example Domain", "https://example.com/path?secret=1", start_ts=1000.0)
    assert activity["state"] == "example.com"  # domain only, never full URL/path


def test_title_can_be_hidden(tmp_path):
    settings = make_settings(tmp_path, discord_rpc_enabled=True, discord_show_title=False)
    activity = build_activity(settings, "Secret Page Title", "https://example.com", start_ts=0.0)
    assert activity["details"] == "Browsing the web"


def test_generic_mode_and_custom_state(tmp_path):
    settings = make_settings(tmp_path, discord_rpc_enabled=True, discord_mode="generic",
                             discord_custom_state="Vibing")
    activity = build_activity(settings, "Anything", "https://example.com", start_ts=0.0)
    assert activity["details"] == "Windcros"
    assert activity["state"] == "Vibing"


def test_newtab_mode(tmp_path):
    settings = make_settings(tmp_path, discord_rpc_enabled=True)
    activity = build_activity(settings, "New Tab", "windcros://newtab", start_ts=0.0)
    assert activity["details"] == "New Tab"


def test_manager_disabled_is_noop(tmp_path):
    settings = make_settings(tmp_path)  # disabled
    manager = DiscordRPCManager(settings)
    manager.update_for_page("Example", "https://example.com")  # must not raise
    assert manager._presence is None
    manager.close()


def test_manager_updates_without_error(tmp_path):
    # Works whether or not a Discord client is present: with Discord running
    # it connects and sends presence; without, it backoffs silently.
    settings = make_settings(tmp_path, discord_rpc_enabled=True)
    manager = DiscordRPCManager(settings)
    manager.update_for_page("Example", "https://example.com")  # must not raise
    manager.close()
    assert manager._presence is None
