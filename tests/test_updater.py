import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from windcros import updater


def test_parse_stable_tag():
    parsed = updater.parse_release_tag("v1.2.3")
    assert parsed["version"] == (1, 2, 3)
    assert parsed["is_build_tag"] is False


def test_parse_windcros_prefixed_tags():
    parsed = updater.parse_release_tag("Windcros-v1.2.3")
    assert parsed["version"] == (1, 2, 3)
    assert parsed["is_build_tag"] is False
    parsed = updater.parse_release_tag("Windcros-v1.0.0-20261214.42-a1b2c3d")
    assert parsed["version"] == (1, 0, 0)
    assert parsed["is_build_tag"] is True
    assert updater.is_update_available("Windcros-v1.1.0", "1.0.0") is True
    assert updater.is_update_available("Windcros-v1.0.0-20261214.42-a1b2c3d", "1.0.0") is True
    assert updater.version_tuple("Windcros-v3.4.0") == (3, 4, 0)


def test_parse_auto_build_tag():
    parsed = updater.parse_release_tag("v1.0.0-20261214.42-a1b2c3d")
    assert parsed["version"] == (1, 0, 0)
    assert parsed["date"] == "20261214"
    assert parsed["run"] == 42
    assert parsed["sha"] == "a1b2c3d"
    assert parsed["is_build_tag"] is True


def test_newer_version_is_update():
    assert updater.is_update_available("v1.1.0", "1.0.0") is True
    assert updater.is_update_available("v0.9.0", "1.0.0") is False


def test_same_version_new_build_is_update_once():
    tag = "v1.0.0-20261214.42-a1b2c3d"
    assert updater.is_update_available(tag, "1.0.0") is True
    assert updater.is_update_available(tag, "1.0.0", last_seen_tag=tag) is False
    assert updater.is_update_available(tag, "1.0.0", dismissed_tag=tag) is False


def test_select_asset_per_platform():
    assets = [
        {"name": "Windcros-Setup-1.0.0.exe", "url": "u1"},
        {"name": "Windcros-1.0.0-x86_64.AppImage", "url": "u2"},
        {"name": "Windcros-1.0.0-linux-portable.tar.gz", "url": "u3"},
        {"name": "Windcros-1.0.0.dmg", "url": "u4"},
        {"name": "Windcros-1.0.0-macos-portable.zip", "url": "u5"},
    ]
    assert updater.select_asset(assets, "windows")["name"].endswith(".exe")
    assert updater.select_asset(assets, "linux")["name"].endswith(".tar.gz")
    assert updater.select_asset(assets, "linux", is_appimage=True)["name"].endswith(".AppImage")
    assert updater.select_asset(assets, "macos")["name"].endswith("macos-portable.zip")
    assert updater.select_asset(assets, "plan9") is None


def test_parse_release_payload():
    payload = {
        "tag_name": "v1.0.0-20261214.42-a1b2c3d", "body": "notes", "prerelease": False,
        "assets": [{"name": "Windcros-Setup-1.0.0.exe", "browser_download_url": "https://x/y.exe",
                    "size": 123, "digest": "sha256:abc"}],
    }
    release = updater.parse_release(payload)
    assert release["tag"] == "v1.0.0-20261214.42-a1b2c3d"
    assert release["assets"][0]["digest"] == "sha256:abc"


def test_verify_digest(tmp_path):
    target = tmp_path / "f.bin"
    target.write_bytes(b"hello")
    import hashlib
    digest = "sha256:" + hashlib.sha256(b"hello").hexdigest()
    assert updater.verify_digest(target, digest) is True
    assert updater.verify_digest(target, "sha256:deadbeef") is False
    assert updater.verify_digest(target, "") is True
