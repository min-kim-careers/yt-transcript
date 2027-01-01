"""The user's keys: saved on the Settings page (secrets.json, next to the database), or else from .env."""
import json
import os

import db
from db import DB_PATH

PATH = DB_PATH.with_name("secrets.json")  # kept out of git and out of the database


def _saved():
    return json.loads(PATH.read_text()) if PATH.exists() else {}


def _secrets():
    try:
        return [v for k, v in _saved().items() if k.endswith(("KEY", "TOKEN", "PASSWORD"))]
    except (OSError, ValueError):
        return []


db.private = _secrets  # so the log never has one


def is_saved(name):
    """True if it was saved on the Settings page."""
    return name in _saved()


def get(name):
    """name: e.g. GEMINI_API_KEY, GITHUB_TOKEN, SUMMARIES_REPO, GMAIL_ADDRESS, GMAIL_PASSWORD, or AI_SERVICE (chosen in Settings). "" if not set."""
    return _saved().get(name) or os.environ.get(name, "")


def save(**values):
    """Save keys by name; an empty value removes one. Only the app's own user can read the file."""
    data = {k: v for k, v in (_saved() | values).items() if v}
    new = PATH.with_name("secrets.json.new")  # written in full first, so a crash can't leave half a file
    new.unlink(missing_ok=True)
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(data, f)
    os.replace(new, PATH)
