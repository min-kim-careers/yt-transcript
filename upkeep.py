"""Looks after the app: backups, restoring them, and yt-dlp updates. No web code.
    python upkeep.py restore FILE   a file from backups/, or app-data.json from the summaries repo
    python upkeep.py update         update yt-dlp (done each time the container starts)"""
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import db
import keys

FOLDER = db.DB_PATH.with_name("backups")  # full copies, kept on this computer only
KEEP = 7                                  # daily copies kept
GITHUB_FILE = "backup/app-data.json"      # replaced each day; git keeps the older versions


def github(path="", body=None, repo="", token=""):
    """Request to a GitHub repo (the saved one, unless given): GET, or PUT if there is a body. Returns the JSON reply."""
    req = urllib.request.Request(f"https://api.github.com/repos/{repo or keys.get('SUMMARIES_REPO')}{path}",
                                 data=json.dumps(body).encode() if body else None, method="PUT" if body else "GET",
                                 headers={"Authorization": f"Bearer {token or keys.get('GITHUB_TOKEN')}",
                                          "User-Agent": "yt_transcript", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def put_file(path, text, message, **where):
    """Add a file to the repo, or replace it. where: repo and token, if not the saved ones."""
    body = {"message": message, "content": base64.b64encode(text.encode()).decode()}
    try:
        body["sha"] = github(f"/contents/{path}", **where)["sha"]  # needed to replace a file
    except urllib.error.HTTPError as e:
        if e.code != 404:  # 404: nothing to replace
            raise
    github(f"/contents/{path}", body, **where)


def backup_here():
    """Full copy of the database in backups/, one per day, the newest KEEP kept."""
    db.trim_logs()
    FOLDER.mkdir(exist_ok=True)
    path = FOLDER / time.strftime("transcripts-%Y-%m-%d.db")
    part = path.with_suffix(".part")  # finished first, so a crash can't leave half a backup
    part.unlink(missing_ok=True)
    db.copy(db.DB_PATH, part)
    os.replace(part, path)
    for old in sorted(FOLDER.glob("transcripts-*.db"))[:-KEEP]:
        old.unlink()


def backup_github():
    """Everything except transcripts, logs and keys, to the summaries repo. Returns False if that repo isn't private."""
    if not github().get("private"):
        return False
    put_file(GITHUB_FILE, json.dumps(db.export_data(), ensure_ascii=False, indent=1), "Daily backup")
    return True


def restore(path):
    """Put a backup back. The current database is copied to backups/ first. Returns that copy's path."""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8")) if path.suffix == ".json" else None
    if data is None:
        db.check(path)  # stops here if the file is damaged or something else
    FOLDER.mkdir(exist_ok=True)
    before = FOLDER / time.strftime("before-restore-%Y-%m-%d-%H%M%S.db")
    db.copy(db.DB_PATH, before)
    if data is None:
        db.copy(path, db.DB_PATH)
        db.init()  # adds anything a newer version of the app needs
    else:
        db.import_data(data)
    db.update_schedule(last_run=time.time())  # wait for the next set time instead of running at once
    db.set_event("schedule_changed")
    for old_warning in ("run_failed", "backup_failed"):
        db.clear_event(old_warning)
    return before


def _python(*args):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=300, cwd=Path(__file__).parent)


def _pip(*args):
    return _python("-m", "pip", "install", "-q", "--disable-pip-version-check", "--root-user-action=ignore", *args)


def _version():
    return _python("-c", "from importlib.metadata import version; print(version('yt-dlp'))").stdout.strip()


def update(log):
    """Install the newest yt-dlp. If it doesn't load, go back to the old one. Returns True if it changed;
    a running app must then restart to use it."""
    old = _version()
    if _pip("-U", "yt-dlp").returncode:
        db.set_event("update", t=time.time() - 6 * 86400)  # try again tomorrow
        log("Couldn't check for a yt-dlp update, will try again tomorrow", "warn")
        return False
    db.set_event("update")
    new = _version()
    if new == old:
        return False
    # a new process, so it loads the new files (no request to YouTube)
    if _python("-c", "import core; core.new_ydl().get_info_extractor('Youtube')").returncode:
        back = _pip(f"yt-dlp=={old}").returncode == 0
        log(f"yt-dlp {new} doesn't work, " + (f"went back to {old}" if back else f"and going back to {old} failed"), "warn" if back else "error")
        return False
    log(f"Updated yt-dlp from {old} to {new}", "ok")
    return True


def main(command="", path=""):
    db.init()
    if command == "update":
        db.source.set("app start")
        def log(msg, level):
            print(msg)
            db.add_log(0, time.time(), level, msg)
        update(log)
    elif command == "restore" and path:
        try:
            with urllib.request.urlopen("http://localhost:8000/api/status", timeout=5) as r:
                if json.load(r)["running"]:
                    sys.exit("A job is running. Stop it or wait for it to finish, then try again.")
        except OSError:
            pass  # the app isn't running: fine
        try:
            print(f"Restored. What was there before is in {restore(path)}")
        except Exception as e:
            sys.exit(f"Not restored: {e}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(*sys.argv[1:])
