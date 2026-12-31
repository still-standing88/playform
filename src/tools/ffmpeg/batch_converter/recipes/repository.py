"""Recipes have an independent namespace in PlayForm's user database."""
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

from .schema import MAX_BYTES, decode, encode, timestamp, check_shape
from .validation import validate

KIND = "ffmpeg_batch_recipe"


class Repository:
    def __init__(self, store=None):
        if store is None:
            from app_db import user_presets
            store = user_presets
        self.store = store

    def names(self):
        return sorted(self.store.list_names(KIND), key=str.casefold)

    def load(self, name):
        return check_shape(self.store.get(KIND, name))

    def save(self, data, *, replace=False):
        validate(data)
        record = deepcopy(data)
        current = self.names()
        name = record["name"] = record["name"].strip()
        if name in current and not replace:
            raise FileExistsError(name)
        if name in current:
            record["id"] = self.load(name)["id"]
        elif any(self.load(n)["id"] == record["id"] for n in current):
            record["id"] = uuid4().hex
            record["created"] = timestamp()
        record["updated"] = timestamp()
        encode(record)
        if not self.store.set(KIND, name, record):
            raise OSError(_("Could not save recipe"))
        return record

    def delete(self, name):
        if not self.store.delete(KIND, name):
            raise OSError(_("Could not delete recipe"))


def import_file(path):
    with open(path, "rb") as stream:
        data = decode(stream.read(MAX_BYTES + 1))
    # An imported JSON document must never select arbitrary files on this PC.
    for item in data["steps"]:
        if item["effect"] == "convolution_reverb":
            item["params"]["impulse_response_path"] = ""
    validate(data, require_files=False, allow_unknown=True)
    data["id"] = uuid4().hex
    return data


def export_file(path, data):
    validate(data, require_files=False)
    portable = deepcopy(data)
    for item in portable["steps"]:
        if item["effect"] == "convolution_reverb":
            params = item["params"]
            params["impulse_response_path"] = Path(params.get("impulse_response_path", "")).name
    raw = encode(portable)
    with open(path, "x", encoding="utf-8") as stream:
        stream.write(raw)
