"""SQLite storage. One file: transcripts.db next to this script. Tables: videos, summaries, channels, logs, schedule, prompt, events."""
import contextvars
import json
import os
import re
import sqlite3
import subprocess
import time
import traceback
from pathlib import Path

DB_PATH = Path(os.environ.get("DB_PATH", Path(__file__).with_name("transcripts.db")))
COLUMNS = ["id", "url", "title", "channel", "upload_date", "lang", "status", "full_text", "filtered_text"]


def _run(sql, params=()):
    """Run one query, return rows as dicts."""
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in con.execute(sql, params)]
        con.commit()
        return rows
    finally:
        con.close()


def init():
    _run("""CREATE TABLE IF NOT EXISTS videos (
        id TEXT PRIMARY KEY, url TEXT, title TEXT, channel TEXT, upload_date TEXT,
        lang TEXT, status TEXT, full_text TEXT, filtered_text TEXT,
        fetched_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    # One summary per video. summary is the model's JSON answer; prompt_version marks stale ones;
    # relevant is 0 if the AI judged the video not useful (kept, but not pushed).
    _run("""CREATE TABLE IF NOT EXISTS summaries (
        video_id TEXT PRIMARY KEY, summary TEXT, model TEXT, prompt_version INTEGER,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP, relevant INTEGER DEFAULT 1)""")
    # Channels for "Fetch my channels". name/status are filled in by the first fetch.
    # position: list order; top ones are fetched and summarised first.
    _run("""CREATE TABLE IF NOT EXISTS channels (
        url TEXT PRIMARY KEY, name TEXT DEFAULT '', enabled INTEGER DEFAULT 1,
        status TEXT DEFAULT '', added_at TEXT DEFAULT CURRENT_TIMESTAMP, position INTEGER DEFAULT 0)""")
    # Job log, kept across jobs and restarts for LOG_DAYS. source: what started it. detail: an unexpected error in full. Both added later.
    _run("""CREATE TABLE IF NOT EXISTS logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, job INTEGER, time REAL, level TEXT, msg TEXT)""")
    for name in {"source", "detail"} - {c["name"] for c in _run("PRAGMA table_info(logs)")}:
        _run(f"ALTER TABLE logs ADD COLUMN {name} TEXT")
    # checked_at: when a channel run last got everything new from it (unix time). Added later.
    if "checked_at" not in {c["name"] for c in _run("PRAGMA table_info(channels)")}:
        _run("ALTER TABLE channels ADD COLUMN checked_at REAL")
    # status: "" = not checked yet, ok, failed. note: why it failed, in a few words. Added later.
    if "note" not in {c["name"] for c in _run("PRAGMA table_info(channels)")}:
        _run("ALTER TABLE channels ADD COLUMN note TEXT DEFAULT ''")
    # Schedule settings: always exactly one row. days: "0123456", Monday = 0. times: "08:00,18:00", 24h, in timezone.
    # last_run: unix time of the last scheduled run, or of the last change to when it runs.
    _run("""CREATE TABLE IF NOT EXISTS schedule (
        enabled INTEGER DEFAULT 0, days TEXT DEFAULT '0123456', times TEXT DEFAULT '14:00', max_new INTEGER DEFAULT 30,
        summarize INTEGER DEFAULT 1, push INTEGER DEFAULT 1,
        timezone TEXT DEFAULT 'Australia/Melbourne', last_run REAL)""")
    if "times" not in {c["name"] for c in _run("PRAGMA table_info(schedule)")}:  # had one daily time before
        _run("ALTER TABLE schedule ADD COLUMN days TEXT DEFAULT '0123456'")
        _run("ALTER TABLE schedule ADD COLUMN times TEXT")
        _run("ALTER TABLE schedule ADD COLUMN last_run REAL")
        _run("UPDATE schedule SET times = time, last_run = ?", (time.time(),))
    if "email" not in {c["name"] for c in _run("PRAGMA table_info(schedule)")}:  # email the summaries. Added later
        _run("ALTER TABLE schedule ADD COLUMN email INTEGER DEFAULT 0")
    # The user's own summary prompt: one row at most
    _run("CREATE TABLE IF NOT EXISTS prompt (id INTEGER PRIMARY KEY, text TEXT)")
    if not _run("SELECT 1 FROM schedule"):
        _run("INSERT INTO schedule DEFAULT VALUES")
    # When things last happened: run_ok, run_failed, schedule_changed, backup, backup_failed, update. note: the reason, if any.
    _run("CREATE TABLE IF NOT EXISTS events (name TEXT PRIMARY KEY, time REAL, note TEXT)")
    if not event("schedule_changed"):
        set_event("schedule_changed")


def event(name):
    """{name, time, note}, or None if it never happened."""
    rows = _run("SELECT * FROM events WHERE name = ?", (name,))
    return rows[0] if rows else None


def set_event(name, note="", t=None):
    _run("INSERT OR REPLACE INTO events (name, time, note) VALUES (?,?,?)", (name, t or time.time(), note))


def clear_event(name):
    _run("DELETE FROM events WHERE name = ?", (name,))


# --- backups (used by upkeep.py) ---

def check(path):
    """Raises an error if path isn't a healthy copy of this app's database."""
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    try:
        con.execute("SELECT id FROM videos LIMIT 1")
        found = con.execute("PRAGMA quick_check").fetchone()[0]
        if found != "ok":
            raise ValueError(f"Damaged database: {found}")
    finally:
        con.close()


def copy(source, target):
    """Copy a whole database into another file, safely even while the app uses it."""
    check(source)
    a, b = sqlite3.connect(source), sqlite3.connect(target)
    try:
        a.backup(b)
    finally:
        a.close()
        b.close()


# What goes in the small backup. Videos without their text, and only ones that are finished with:
# a transcript still waiting for its summary is left out, so it is fetched again after a restore.
EXPORT = {
    "channels": "SELECT * FROM channels",
    "prompt": "SELECT * FROM prompt",
    "schedule": "SELECT * FROM schedule",
    "summaries": "SELECT * FROM summaries",
    "videos": """SELECT id, url, title, channel, upload_date, lang, status, fetched_at FROM videos
                 WHERE status != 'ok' OR id IN (SELECT video_id FROM summaries)""",
}


def export_data():
    return {table: _run(sql + (" ORDER BY 1" if table != "schedule" else "")) for table, sql in EXPORT.items()}


def import_data(data):
    """Put export_data() back. Videos already here are left alone, as they may have their text. All or nothing."""
    con = sqlite3.connect(DB_PATH)
    try:
        with con:  # one transaction
            con.execute("DELETE FROM schedule")
            for table in EXPORT:
                columns = {c[1] for c in con.execute(f"PRAGMA table_info({table})")}
                for row in data[table]:
                    row = {k: v for k, v in row.items() if k in columns}
                    if table == "videos":
                        row = {"full_text": "", "filtered_text": ""} | row
                    con.execute(f"INSERT OR {'IGNORE' if table == 'videos' else 'REPLACE'} INTO {table} "
                                f"({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
    finally:
        con.close()


def prompt():
    """The user's own summary prompt, or "" if they use the default."""
    rows = _run("SELECT text FROM prompt")
    return rows[0]["text"] if rows else ""


def save_prompt(text):
    """"" goes back to the default."""
    _run("INSERT OR REPLACE INTO prompt (id, text) VALUES (1, ?)", (text,))


def schedule():
    return _run("SELECT * FROM schedule")[0]


def update_schedule(**fields):
    """Set any of enabled, days, times, timezone, max_new, summarize, push, email, last_run."""
    for k in ("enabled", "days", "times", "timezone", "max_new", "summarize", "push", "email", "last_run"):
        if k in fields:
            _run(f"UPDATE schedule SET {k} = ?", (fields[k],))


LOG_DAYS = 90            # how long the log is kept
LOG_SIZE = 10_000_000    # bytes of it at most, whatever its age
HIDDEN = ("ai", "asked", "crash")  # levels only for debugging, not shown on the page
source = contextvars.ContextVar("source", default="")  # what started this work, saved with every line: a button on the page, the schedule or another program
private = lambda: []     # the saved keys, set by keys.py, so they're taken out of the log


def no_keys(text):
    """The text without any key, password or login token."""
    saved = [v for k, v in os.environ.items() if re.search("KEY|TOKEN|PASSWORD|SECRET", k)] + [*private()]
    for key in sorted((k for k in saved if len(k) >= 8), key=len, reverse=True):
        text = text.replace(key, "(key)")
    text = re.sub(r"\b(sk-|AIza|AQ\.|gh[a-z]_|github_pat_|ya29\.)[\w-]{10,}|(?<=Bearer )\S+", "(key)", text)
    return re.sub(r"(?i)\b(api_?key|app_id|app_key|key|token|password)=[^&\s'\"]+", r"\1=(key)", text)


def safe(text):
    """An error's message without keys, email addresses or any long quote, as that can be part of a transcript or a summary."""
    text = re.sub(r"(?<!\w)(['\"]).{60,}\1", "(long text left out)", no_keys(text), flags=re.S)
    return re.sub(r"[^\s'\"<>]+@[\w-]+\.[\w.]+", "(email)", text)


def error_text(e, said=True):
    """Where an error happened, and its message unless said=False, for one that may hold something private.
    A program's error repeats its whole command, so that is always left out."""
    parts = []
    while e and len(parts) < 5:
        text = str(e) if said and not isinstance(e, subprocess.SubprocessError) else "(message left out)"
        parts.append("".join(traceback.format_tb(e.__traceback__)) + f"{type(e).__name__}: {safe(text)[:500]}")
        e = e.__cause__ or (None if e.__suppress_context__ else e.__context__)
    return "\n\nCaused by:\n".join(parts)[:8000]


def add_log(job, t, level, msg, error=None):
    """error: an exception, or the error_text() of one. Never log a transcript, summary, prompt or email."""
    detail = error_text(error) if isinstance(error, BaseException) else error
    if isinstance(error, BaseException) and str(error):
        msg = msg.replace(str(error), safe(str(error)))  # only that part, so a title stays whole
    added = _run("INSERT INTO logs (job, time, level, msg, source, detail) VALUES (?,?,?,?,?,?) RETURNING id",
                 (job, t, level, no_keys(msg), source.get(), detail and no_keys(detail)))
    if added[0]["id"] % 200 == 0:
        trim_logs()


def trim_logs():
    """Delete what is older than LOG_DAYS, and the oldest lines over LOG_SIZE."""
    _run("DELETE FROM logs WHERE time < ?", (time.time() - LOG_DAYS * 86400,))
    _run("""DELETE FROM logs WHERE id <= (SELECT MAX(id) FROM (SELECT id, SUM(100 + length(CAST(msg AS BLOB)) + length(CAST(COALESCE(detail, '') AS BLOB))
           + length(COALESCE(source, ''))) OVER (ORDER BY id DESC) AS size FROM logs) WHERE size > ?)""", (LOG_SIZE,))


def recent_logs(limit):
    """The newest `limit` lines, oldest first, without what is only for debugging."""
    return _run(f"""SELECT * FROM (SELECT id, job, time, level, msg FROM logs WHERE level NOT IN {HIDDEN}
                    ORDER BY id DESC LIMIT ?) ORDER BY id""", (limit,))


def clear_logs():
    _run("DELETE FROM logs")


def next_job_id():
    return (_run("SELECT MAX(job) AS j FROM logs")[0]["j"] or 0) + 1


def channels():
    return _run("SELECT * FROM channels ORDER BY position")


def channel_stats():
    """channels() plus what is saved from each: latest (newest upload date), saved (transcripts),
    summarised and relevant (summaries, and how many the AI judged useful). Videos are matched by channel name."""
    return _run("""SELECT c.*, MAX(v.upload_date) AS latest, COUNT(CASE WHEN v.status = 'ok' THEN 1 END) AS saved,
                          COUNT(s.video_id) AS summarised, COALESCE(SUM(s.relevant), 0) AS relevant
                   FROM channels c LEFT JOIN videos v ON v.channel = c.name AND c.name != ''
                                   LEFT JOIN summaries s ON s.video_id = v.id
                   GROUP BY c.url ORDER BY c.position""")


def add_channel(url):
    """Returns True if added, False if already listed."""
    if _run("SELECT 1 FROM channels WHERE url = ? COLLATE NOCASE", (url,)):
        return False
    _run("INSERT INTO channels (url, position) VALUES (?, (SELECT COALESCE(MAX(position), -1) + 1 FROM channels))", (url,))
    return True


def update_channel(url, **fields):
    """Set any of name, enabled, status, note, checked_at. A URL that isn't a listed channel is ignored."""
    fields = {k: v for k, v in fields.items() if k in ("name", "enabled", "status", "note", "checked_at")}
    if fields:
        sets = ",".join(f"{k} = ?" for k in fields)
        _run(f"UPDATE channels SET {sets} WHERE url = ?", (*fields.values(), url))


def move_channel(url, step):
    """Move a channel up (step < 0) or down (> 0) that many places; the ones between shift along."""
    urls = [c["url"] for c in channels()]
    i = urls.index(url) if url in urls else -1
    j = i + step
    if i >= 0 and 0 <= j < len(urls):
        urls.insert(j, urls.pop(i))
        _renumber(urls)


def _renumber(urls):
    """Save the list order: position 0, 1, 2... in the order given."""
    for pos, url in enumerate(urls):
        _run("UPDATE channels SET position = ? WHERE url = ?", (pos, url))


def delete_channel(url):
    _run("DELETE FROM channels WHERE url = ?", (url,))


def known_ids(include_old=True):
    """IDs already handled -> never fetched again. include_old=False leaves out "old" ones (pasted links refetch them)."""
    return {r["id"] for r in _run("SELECT id FROM videos" + ("" if include_old else " WHERE status != 'old'"))}


def save(v):
    placeholders = ",".join("?" * len(COLUMNS))
    _run(f"INSERT OR REPLACE INTO videos ({','.join(COLUMNS)}) VALUES ({placeholders})",
         [v[c] for c in COLUMNS])


def delete(ids):
    """Remove videos. They count as new again, so the next fetch re-downloads them."""
    marks = ",".join("?" * len(ids))
    _run(f"DELETE FROM videos WHERE id IN ({marks})", ids)
    _run(f"DELETE FROM summaries WHERE video_id IN ({marks})", ids)


def save_summary(vid, summary, model, prompt_version):
    _run("INSERT OR REPLACE INTO summaries (video_id, summary, model, prompt_version, relevant) VALUES (?,?,?,?,?)",
         (vid, json.dumps(summary, ensure_ascii=False), model, prompt_version, int(summary.get("relevant", True))))


def get_summary(vid):
    """Summary row with summary parsed back into a dict, or None."""
    rows = _run("SELECT * FROM summaries WHERE video_id = ?", (vid,))
    if not rows:
        return None
    return rows[0] | {"summary": json.loads(rows[0]["summary"])}


def search(q=""):
    """Video list without the text, for the UI. summarized = 1 if the video has a summary;
    relevant = its summary's flag (null if none)."""
    return _run("""SELECT id, title, channel, upload_date, status, lang, fetched_at,
                          EXISTS(SELECT 1 FROM summaries WHERE video_id = videos.id) AS summarized,
                          (SELECT relevant FROM summaries WHERE video_id = videos.id) AS relevant
                   FROM videos
                   WHERE title LIKE ? OR channel LIKE ? ORDER BY upload_date DESC""", (f"%{q}%",) * 2)


def unsummarised(since):
    """IDs of transcripts uploaded on or after since ("YYYY-MM-DD") with no summary yet,
    in channel list order (channels not in the list last)."""
    return [r["id"] for r in _run("""SELECT v.id FROM videos v LEFT JOIN channels c ON c.name = v.channel
                                      WHERE v.status = 'ok' AND v.upload_date >= ?
                                        AND NOT EXISTS (SELECT 1 FROM summaries WHERE video_id = v.id)
                                      ORDER BY c.position IS NULL, c.position, v.upload_date DESC""", (since,))]


def get(vid):
    rows = _run("SELECT * FROM videos WHERE id = ?", (vid,))
    return rows[0] if rows else None


def with_text(q=""):
    """Videos with transcripts matching the search, for export."""
    return _run("""SELECT * FROM videos WHERE status = 'ok' AND (title LIKE ? OR channel LIKE ?)
                   ORDER BY upload_date DESC""", (f"%{q}%",) * 2)
