"""Vendor a small, licensed subset of Microsoft's Fluent System Icons."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
import requests

BASE = "https://raw.githubusercontent.com/microsoft/fluentui-system-icons/main/"
DEST = Path(__file__).resolve().parents[1] / "app/ui/assets/fluent"
ICONS = {
    "home": "Home", "document": "Document", "shield_checkmark": "Shield Checkmark",
    "bot": "Bot", "image": "Image", "shield_lock": "Shield Lock",
    "document_edit": "Document Edit", "code": "Code",
    "settings": "Settings", "folder": "Folder", "folder_open": "Folder Open",
    "arrow_clockwise": "Arrow Clockwise", "weather_moon": "Weather Moon",
    "question_circle": "Question Circle", "send": "Send", "info": "Info",
    "checkmark_circle": "Checkmark Circle", "desktop": "Desktop",
    "document_add": "Document Add", "folder_add": "Folder Add",
}


def fetch(entry):
    name, folder = entry
    url = BASE + f"assets/{quote(folder)}/SVG/ic_fluent_{name}_20_regular.svg"
    response = requests.get(url, timeout=25)
    response.raise_for_status()
    if "<svg" not in response.text:
        raise ValueError(f"Invalid SVG for {name}")
    (DEST / f"{name}.svg").write_bytes(response.content)
    return name


if __name__ == "__main__":
    DEST.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        for name in pool.map(fetch, ICONS.items()):
            print(name)
    for filename in ("LICENSE", "NOTICE"):
        response = requests.get(BASE + filename, timeout=25)
        response.raise_for_status()
        (DEST / filename).write_bytes(response.content)
