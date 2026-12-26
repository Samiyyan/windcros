"""Hello Windcros — a starter plugin demonstrating the Windcros Plugin API.

This runs inside Windcros' isolated Python runtime. It only has access to the
capabilities declared in manifest.json, and only through the `windcros` object.
"""
import windcros


def on_first_run():
    # A friendly greeting (permission: notifications)
    windcros.notify("Hello, Windcros!", "Thanks for installing me. This plugin runs in an isolated Python sandbox.")


def show_theme():
    # Read the active theme (permission: themes)
    theme = windcros.theme_get()
    windcros.log("Current theme is dark:", theme.get("dark"))


def setup():
    # Remember this happened (permission: storage)
    if not windcros.storage_get("greeted"):
        windcros.storage_set("greeted", True)
        on_first_run()
    show_theme()


# Register a hook that runs when the plugin is ready inside Windcros.
windcros.on_ready(setup)

# Anything you want executed as soon as the module is loaded:
windcros.log("hello-windcros v1.0.0 loaded.")