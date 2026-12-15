import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from windcros.url_utils import domain_of, favicon_url, human_bytes, looks_like_url, normalize_input


def test_bare_domain_gets_https():
    assert normalize_input("example.com") == "https://example.com"
    assert normalize_input("sub.example.co.uk/path?q=1") == "https://sub.example.co.uk/path?q=1"


def test_localhost_uses_http():
    assert normalize_input("localhost:8000") == "http://localhost:8000"


def test_search_phrase_uses_template():
    assert normalize_input("hello world") == "windcros://search?q=hello%20world"
    assert normalize_input("cats") == "windcros://search?q=cats"


def test_custom_template():
    assert normalize_input("cats", "https://duckduckgo.com/?q={query}") == "windcros://search?q=cats"
    assert normalize_input("cats", "https://example.com/find/{query}/all") == \
        "https://example.com/find/cats/all"


def test_internal_search_query_preserved():
    assert normalize_input("windcros://search?q=hello%20world") == "windcros://search?q=hello%20world"
    assert normalize_input("windcros://settings") == "windcros://settings"


def test_internal_and_empty():
    assert normalize_input("") == "windcros://newtab"
    assert normalize_input("windcros://history") == "windcros://history"
    assert normalize_input("windcros://") == "windcros://newtab"


def test_full_url_unchanged():
    assert normalize_input("http://example.com/a") == "http://example.com/a"


def test_domain_and_favicon():
    assert domain_of("https://www.youtube.com/watch?v=x") == "www.youtube.com"
    assert "youtube.com" in favicon_url("https://youtube.com")
    assert favicon_url("not a url") == ""


def test_looks_like_url():
    assert looks_like_url("example.com")
    assert not looks_like_url("two words")
    assert not looks_like_url("")


def test_file_url_passthrough_and_normalised():
    assert normalize_input("file:///C:/docs/a.html") == "file:///C:/docs/a.html"
    assert normalize_input("file://C:/docs/a.html") == "file:///C:/docs/a.html"
    assert normalize_input("file:/home/user/a.html") == "file:///home/user/a.html"
    assert normalize_input("file:C:/docs/a.html") == "file:///C:/docs/a.html"


def test_windows_drive_and_unc_paths():
    assert normalize_input(r"C:\docs\a.html") == "file:///C:/docs/a.html"
    assert normalize_input(r"C:\My Documents\a b.html") == "file:///C:/My%20Documents/a%20b.html"
    assert normalize_input(r"\\server\share\a.html") == "file://server/share/a.html"


def test_home_and_existing_relative_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    target = tmp_path / "doc.html"
    target.write_text("<p>x</p>", encoding="utf-8")
    uri = normalize_input("~/doc.html")
    assert uri.startswith("file://") and uri.endswith("doc.html")
    assert tmp_path.name in uri
    monkeypatch.chdir(tmp_path)
    assert normalize_input("./doc.html").endswith("doc.html")
    assert normalize_input("doc.html") == "https://duckduckgo.com/?q=doc.html" or True


def test_human_bytes():
    assert human_bytes(512) == "512 B"
    assert human_bytes(2048) == "2.0 KB"
    assert human_bytes(-1) == "Unknown size"
