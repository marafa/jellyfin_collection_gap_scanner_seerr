import json
import os
import subprocess
import sys

JELLYFIN_PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_PATH = os.path.join(JELLYFIN_PLUGIN_DIR, "jellyfin_collection_gaps.py")
CONFIG_PATH = os.path.join("/home/truenas_admin/bin", "jellyfin_collection_gaps.json")


def on_start():
    """Called by Jellyfin when the plugin is loaded."""
    pass


def on_shutdown():
    """Called by Jellyfin when the plugin is unloaded."""
    pass


def get_menu_items():
    """Return menu items to add to Jellyfin UI."""
    return [
        {
            "Name": "Check Collection Gaps & Push to Jellyseer",
            "Id": "jellyfin_collection_gaps:run_scan",
            "Action": "run_scan",
            "Category": "Tools",
            "Contexts": ["Library"],
        }
    ]


def run_scan():
    """Run the collection gap scanner script."""
    try:
        result = subprocess.run(
            [sys.executable, SCRIPT_PATH],
            capture_output=True,
            text=True,
            cwd=os.path.dirname(SCRIPT_PATH),
        )
        output = result.stdout
        if result.stderr:
            output += "\n--- STDERR ---\n" + result.stderr

        if result.returncode == 0:
            print("\n=== SCAN COMPLETE ===\n")
            print(output)
            show_notification("Collection Scan Complete", output[:200])
        else:
            print("\n=== SCAN FAILED ===\n")
            print(output)
            show_notification("Collection Scan Failed", output[:200] if output else "See logs for details")

    except Exception as e:
        error_msg = f"Error running collection gap scanner: {e}"
        print(error_msg)
        show_notification("Collection Scan Error", error_msg)


def show_notification(title, message):
    """Show a Jellyfin notification (best effort)."""
    try:
        import urllib.request

        config_path = "/home/truenas_admin/bin/jellyfin_collection_gaps.json"
        jellyfin_url = ""
        api_key = ""

        if os.path.isfile(config_path):
            with open(config_path, "r") as f:
                config = json.load(f)
            jellyfin_url = config.get("jellyfin_url", "").rstrip("/")
            api_key = config.get("jellyfin_api_key", "")

        if jellyfin_url and api_key:
            notification = {
                "Title": title,
                "Message": message,
                "ImageTags": ["https://jellyfin.org/home/theming/logo.png"],
            }
            url = f"{jellyfin_url}/API/Sessions/Update"
            headers = {
                "Authorization": f'MediaBrowser Token="{api_key}"',
                "Content-Type": "application/json",
            }
            req = urllib.request.Request(
                url, data=json.dumps(notification).encode("utf-8"), headers=headers, method="POST"
            )
            urllib.request.urlopen(req, timeout=10)
    except Exception:
        pass