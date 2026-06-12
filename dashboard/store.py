"""
JSON storage layer for device persistence.

Manages data/devices.json at the project root.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from typing import Optional

# Resolve path relative to this file's location (dashboard/store.py → project root)
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_STORE_PATH = os.path.join(_PROJECT_ROOT, "data", "devices.json")
_TMP_PATH = _STORE_PATH + ".tmp"

_EMPTY_STORE = {"devices": []}


def load_store() -> dict:
    """Read and parse devices.json; return empty store if missing or corrupt."""
    try:
        with open(_STORE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"devices": []}


def save_store(store: dict) -> None:
    """Atomically write store to disk (write to .tmp then rename)."""
    os.makedirs(os.path.dirname(_STORE_PATH), exist_ok=True)
    with open(_TMP_PATH, "w", encoding="utf-8") as f:
        json.dump(store, f, indent=2, ensure_ascii=False)
    os.replace(_TMP_PATH, _STORE_PATH)


def get_all_devices() -> list:
    """Return list of all stored device records."""
    return load_store().get("devices", [])


def get_device(device_id: str) -> Optional[dict]:
    """Return a single device record by ID, or None if not found."""
    for device in get_all_devices():
        if device["id"] == device_id:
            return device
    return None


def add_device(device_type: str, brand: str, model: str, fields: dict) -> dict:
    """
    Create a new device record, persist it, and return it.

    Generates a UUID4 id and ISO8601 added_at timestamp.
    """
    store = load_store()
    record = {
        "id": str(uuid.uuid4()),
        "device_type": device_type,
        "brand": brand,
        "model": model,
        "added_at": datetime.now(timezone.utc).isoformat(),
        "fields": fields,
        "analysis_cache": None,
    }
    store["devices"].append(record)
    save_store(store)
    return record


def save_analysis(device_id: str, holding_years: int, result: dict) -> bool:
    """
    Write TCO analysis result to analysis_cache for the given device.

    Returns False if the device was not found.
    """
    store = load_store()
    for device in store["devices"]:
        if device["id"] == device_id:
            device["analysis_cache"] = {
                "run_at": datetime.now(timezone.utc).isoformat(),
                "holding_years": holding_years,
                "result": result,
            }
            save_store(store)
            return True
    return False


def update_device_fields(device_id: str, fields: dict) -> Optional[dict]:
    """
    Merge new values into a device's stored fields. Returns the updated
    record, or None if not found.
    """
    store = load_store()
    for device in store["devices"]:
        if device["id"] == device_id:
            device.setdefault("fields", {}).update(fields)
            save_store(store)
            return device
    return None


def delete_device(device_id: str) -> bool:
    """
    Remove device from store.

    Returns False if the device was not found.
    """
    store = load_store()
    original_len = len(store["devices"])
    store["devices"] = [d for d in store["devices"] if d["id"] != device_id]
    if len(store["devices"]) == original_len:
        return False
    save_store(store)
    return True
