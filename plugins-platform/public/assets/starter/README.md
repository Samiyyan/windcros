# Windcros Python Plugin

A minimal starter plugin that greets you and demonstrates the Windcros Plugin API.

## Files
- `plugin.py` — the plugin entry point
- `manifest.json` — metadata, version and required permissions
- `README.md` — this file
- `assets/` — optional logo / images

## Permissions
Define only the capabilities your plugin needs in `manifest.json` (`apis`).
The installed plugin can only call the browser APIs you declare here, and each
permission is shown to the user at install time. No permission is ever granted
silently.

## Run inside Windcros
1. Open the **Plugin Store** from the home page.
2. Install the plugin.
3. It runs in an isolated Python process — it never touches your profile,
   cookies, passwords or arbitrary files.

## API quick reference

```python
import windcros

windcros.on_ready(lambda: windcros.log("Hello from Windcros!"))

# Greeting
windcros.notify("Windcros hello", "Thanks for installing me!")

# Tabs
tabs = windcros.tabs_list()
windcros.tabs_activate(tabs[0]["id"])

# Navigate (permission: navigation)
windcros.navigate("https://samiyyan.github.io/windcros/")

# Bookmarks (permission: bookmarks)
windcros.bookmarks_list()

# Theme (permission: themes)
theme = windcros.theme_get()
windcros.theme_set(accent="#34d399")

# Local per-plugin storage (permission: storage)
windcros.storage_set("greeted", True)
windcros.storage_get("greeted")

# Clipboard (permission: clipboard)
windcros.clipboard_write("Hello from a Windcros plugin")
```

Only the methods your manifest lists are available; anything else raises a
`safe` error instead of giving you browser access.