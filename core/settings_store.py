"""Load/save the app's persisted local settings (data/settings.json).

Deliberately never stores a certificate password on disk -- that is
collected fresh each session in the UI and kept only in memory.
"""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SETTINGS_PATH = DATA_DIR / "settings.json"

DEFAULTS = {
    "signer_name": "",
    "signer_title": "",
    "signer_department": "",
    "company_name": "",
    "letterhead_template_path": "",
    "signature_method": "none",  # "none" | "image" | "certificate"
    "signature_image_path": "",
    "signature_cert_path": "",
    "gmail_connected": False,
    "gmail_send_as_email": "",
}


def load_settings() -> dict:
    if not SETTINGS_PATH.exists():
        return dict(DEFAULTS)
    with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
        stored = json.load(f)
    merged = dict(DEFAULTS)
    merged.update(stored)
    return merged


def save_settings(settings: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    merged = dict(DEFAULTS)
    merged.update(settings)
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2)


def update_settings(**kwargs) -> dict:
    current = load_settings()
    current.update(kwargs)
    save_settings(current)
    return current
