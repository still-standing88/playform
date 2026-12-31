"""Portable recipe records. Files and destination policy belong to the session."""
import json
from datetime import datetime, timezone
from uuid import uuid4

MAX_BYTES = 1024 * 1024


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def step(effect_id, values):
    return dict(id=uuid4().hex, effect=effect_id, enabled=True, params=dict(values), note="")


def capture(name, effects, convert=None):
    now = timestamp()
    return dict(schema_version=1, id=uuid4().hex, name=name, description="",
                created=now, updated=now, steps=[step(*pair) for pair in effects], convert=convert)


def check_shape(data):
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ValueError(_("Unsupported recipe version. Expected version 1."))
    for field, limit in (("name", 120), ("description", 2000), ("id", 64), ("created", 64), ("updated", 64)):
        text = data.get(field)
        if not isinstance(text, str) or len(text) > limit or (field != "description" and not text.strip()):
            raise ValueError(_("Invalid recipe field: {field}").format(field=field))
    if data.get("convert") is not None and not isinstance(data["convert"], dict):
        raise ValueError(_("Invalid conversion settings"))
    if not isinstance(data.get("steps"), list) or len(data["steps"]) > 128:
        raise ValueError(_("Expected an ordered list of up to 128 steps"))
    ids = set()
    for i, item in enumerate(data["steps"], 1):
        if (not isinstance(item, dict) or not isinstance(item.get("params"), dict)
                or type(item.get("enabled")) is not bool
                or any(not isinstance(item.get(k), str) or not item[k] or len(item[k]) > 100
                       for k in ("id", "effect"))
                or not isinstance(item.get("note", ""), str) or len(item.get("note", "")) > 500
                or item["id"] in ids):
            raise ValueError(_("Invalid or duplicate step {index}").format(index=i))
        ids.add(item["id"])
    return data


def encode(data):
    raw = json.dumps(check_shape(data), sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2)
    if len(raw.encode()) > MAX_BYTES:
        raise ValueError(_("Recipe exceeds 1 MiB"))
    return raw


def decode(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError(_("Recipe exceeds 1 MiB"))
    try:
        data = json.loads(raw)
        encode(data)
        return data
    except RecursionError as error:
        raise ValueError(_("Recipe is nested too deeply")) from error
