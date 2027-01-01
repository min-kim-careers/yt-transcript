"""
API server: runs the fetch and summary jobs. The UI (web/) is served by Vite and calls /api here.
"""
import base64
import contextvars
import json
import os
import re
import signal
import smtplib
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, time as clock, timedelta
from email.message import EmailMessage
from typing import Annotated
from zoneinfo import ZoneInfo, available_timezones

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

import analysis
import core
import db
import keys
import upkeep

DELAY = 2                 # seconds between videos
BACKOFF = [60, 180, 600]  # waits after each consecutive rate limit; then the job stops
NEWEST_PER_CHANNEL = 3    # channel runs take each channel's newest videos
LOCAL_ONLY = os.environ.get("BIND", "127.0.0.1") == "127.0.0.1"  # False = other devices can open the app
MAX_AGE_DAYS = 7          # ...uploaded in the last this many days
MAX_GAP_DAYS = 30         # ...plus everything since the channel was last checked, up to this many days back

app = FastAPI()


@app.middleware("http")
async def same_site_only(request: Request, call_next):
    """Refuse requests sent by other websites open in the same browser."""
    origin = request.headers.get("origin")
    if origin and urllib.parse.urlsplit(origin).netloc != request.headers.get("host"):
        return PlainTextResponse("Blocked: sent by another website", 403)
    return await call_next(request)


@app.middleware("http")
async def who_asked(request: Request, call_next):
    """Note what sent this request, for the log: the page names its button in X-From. Errors nothing else caught are logged here."""
    button, program = (re.sub(r"[^\w ./()-]", "", request.headers.get(h, ""))[:60] for h in ("x-from", "user-agent"))
    db.source.set(f"page: {button}" if button else f"another program ({program or 'unnamed'})")
    try:
        return await call_next(request)
    except Exception as e:
        db.add_log(0, time.time(), "crash", f"{request.method} {request.url.path} broke: {type(e).__name__}", e)
        raise


db.init()
# One job at a time, so we never hit YouTube in parallel. counts feed the "Finished" line.
job = {"running": False, "stop": False, "log": [], "id": 0, "started": 0, "counts": {}, "limited": False, "checking": False}
start_lock = threading.Lock()  # so a click and the daily run can't both start a job


def log(msg, level="info", error=None):
    """level: job (divider), info, ok (green), warn (amber), error (red). Saved to the logs table too.
    Only there: lines with a level in db.HIDDEN, and error, an unexpected one in full."""
    if level in db.HIDDEN:
        return db.add_log(job["id"], time.time(), level, msg, error)
    line = {"time": time.time(), "msg": msg, "level": level}
    job["log"].append(line)
    db.add_log(job["id"], line["time"], level, msg, error)
    if level == "error":
        job["counts"]["errors"] = job["counts"].get("errors", 0) + 1


def count(key):
    job["counts"][key] = job["counts"].get(key, 0) + 1


def duration(seconds):
    m, s = divmod(round(seconds), 60)
    return f"{m} min {s} s" if m else f"{s} s"


def finish(channel_run=False):
    """Last steps of every job: report errors, then a one-line summary. Channel runs also feed problem()."""
    report_errors()
    c = job["counts"]
    log(f"Finished: {c.get('new', 0)} new videos, {c.get('summarised', 0)} summarised, "
        f"{c.get('errors', 0)} errors ({duration(time.time() - job['started'])})",
        "error" if c.get("errors") else "ok")
    if channel_run and c.get("errors"):
        first = next(l["msg"] for l in job["log"] if l["level"] == "error")
        db.set_event("run_failed", f"The channel run on {day_text(job['started'])} had a problem: {first[:200]}")
    elif channel_run and not job["stop"]:
        db.set_event("run_ok")
        db.clear_event("run_failed")
    job["running"] = False
    if not job["stop"] and not job["limited"]:
        check_new()  # channels added while this job ran


def channel_label(url):
    """Saved channel name, or the @handle from the URL."""
    names = {c["url"]: c["name"] for c in db.channels()}
    return names.get(url) or (url.split("/")[3] if url.count("/") >= 3 else url)


def http_reason(e):
    """Plain-English reason for a failed GitHub request, with the technical detail in brackets."""
    reasons = {401: "your GitHub token may have expired. Make a new one in Settings", 403: "the GitHub token can't add files to the repo",
               404: "GitHub repo not found, check it in Settings"}
    if isinstance(e, urllib.error.HTTPError):
        return f"{reasons.get(e.code, 'GitHub error')} ({e.code})"
    if isinstance(e, urllib.error.URLError):
        return f"no network ({e.reason})"
    return str(e)


def wait(seconds):
    """Sleep, but wake early if Stop was pressed. Returns True if stopped."""
    for _ in range(seconds):
        if job["stop"]:
            break
        time.sleep(1)
    return job["stop"]


def fetch_one(ydl, vid, prefix, min_date=""):
    """Fetch and save one video, waiting on rate limits. Returns False if the job should stop."""
    for pause in BACKOFF + [None]:
        try:
            v = core.fetch_video(ydl, vid, min_date)
        except core.RateLimited:
            job["limited"] = True
            if pause is None:
                log("YouTube blocked us repeatedly. Stopped. Try again in an hour.", "error")
                return False
            log(f"YouTube is limiting us, waiting {duration(pause)}…", "warn")
            if wait(pause):
                return False
            continue  # retry the same video
        except core.NotReady as e:
            log(f"Not ready yet ({e}), will retry next run: {vid} {prefix}", "warn")
        except Exception as e:
            log(f"Couldn't get video {vid}, will retry next run ({e}) {prefix}", "error", e)
        else:
            db.save(v)  # saved right away, so an interrupted job keeps what it got
            count("new")
            if v["status"] == "ok":
                log(f"Got transcript: {v['title']} {prefix}", "ok")
            elif v["status"] == "old":
                log(f"Too old, skipped: {v['title']} {prefix}", "warn")
            else:
                log(f"{'No captions' if v['status'] == 'no_captions' else 'Unavailable'}: {v['title']} {prefix}", "warn")
        return not wait(DELAY)


def days_ago(days):
    return time.time() - days * 86400


def run_job(urls, max_new, summarize=False, push=True, email=False, newest=0):
    """Fetch new videos from each URL, then (if asked) summarise them plus recent ones a past run missed."""
    try:
        # a longer gap since the last channel run means looking further back for missed summaries too
        checked = [c["checked_at"] for c in db.channels() if c["url"] in urls and c["checked_at"]] if newest else []
        since = max(min([time.time(), *checked]) - MAX_AGE_DAYS * 86400, days_ago(MAX_GAP_DAYS))
        fetched = fetch_all(urls, max_new, newest)
        if summarize and not job["stop"]:
            # also videos a past run missed (e.g. Gemini quota ran out), top channels first
            ids = list(dict.fromkeys(db.unsummarised(time.strftime("%Y-%m-%d", time.localtime(since))) + fetched))
            if ids:
                log(f"Summarising {len(ids)} video(s)")
                send_summaries(summarize_all(ids), push, email)
    except Exception as e:
        log(f"The run stopped: {e}", "error", e)
    finally:
        finish(channel_run=bool(newest))


def fetch_all(urls, max_new, newest):
    """Fetch the new videos of each URL. Returns the IDs fetched this run."""
    known = db.known_ids(include_old=bool(newest))  # pasted links fetch videos a channel run skipped as old
    fetched = []
    day = lambda t: time.strftime("%Y%m%d", time.localtime(t))
    checked = {c["url"]: c["checked_at"] for c in db.channels()}
    with core.new_ydl() as ydl:
        # One URL at a time: list it, fetch its new videos, then the next URL
        for url in urls:
            if job["stop"]:
                break
            log(f"Checking {channel_label(url)}")
            # Channel runs (newest set) take the newest few of the last MAX_AGE_DAYS, plus everything since the last
            # check (with a day to spare, as listing dates are rough). Pasted links have no date limit.
            started, complete, since, min_date = time.time(), True, "", ""
            if newest:
                min_date = day(days_ago(MAX_AGE_DAYS))
                if checked.get(url):
                    since = day(max(checked[url] - 86400, days_ago(MAX_GAP_DAYS)))
            meta = {}
            try:
                found = core.list_video_ids(ydl, url, newest, meta, min_date, since)
            except Exception as e:
                log(f"Couldn't check {channel_label(url)} ({e})", "error", e)
                job["limited"] |= isinstance(e, core.RateLimited)
                if reason := why_failed(e):
                    db.update_channel(url, status="failed", note=reason)  # ignored if not a saved channel
                continue
            db.update_channel(url, name=meta.get("name") or url, status="ok", note="")
            new = [i for i in found if i not in known]
            if len(found) == 1 and not new:  # a single video link we already have
                v = db.get(found[0])
                log(f"Already have: {v['title']}", "warn")
            elif newest:
                log(f"{len(new)} new video(s) of the latest {len(found)}", "info" if new else "warn")
            else:
                log(f"{len(new)} new video(s) of {len(found)}", "info" if new else "warn")
            for n, vid in enumerate(new, 1):
                if max_new and len(fetched) >= max_new:
                    log(f"Stopped at your limit of {max_new} new videos" + (". The rest wait for the next run" if newest else ""), "warn")
                    return fetched
                ok = fetch_one(ydl, vid, f"({n}/{len(new)})", min(min_date, since or min_date))
                known.add(vid)
                row = db.get(vid)  # None if not stored (e.g. stream not ready)
                old = row and row["status"] == "old"
                if row and not old:  # old or unstored ones don't count toward max_new or get summarised
                    fetched.append(vid)
                if not ok:
                    return fetched
                if not row:
                    complete = False  # try it again next run
                if old:
                    break  # newest first: the rest of this channel is older too
            if newest and complete:
                db.update_channel(url, checked_at=started)
    return fetched


def why_failed(e):
    """Why a channel can't be opened, in a few words, or "" if the channel isn't to blame (rate limit, no network)."""
    text = str(e)
    if "HTTP Error 404" in text or "does not exist" in text:
        return "Not found on YouTube"
    if isinstance(e, core.RateLimited) or "caused by" in text or "HTTP Error" in text:
        return ""
    if "does not have a" in text:
        return "No videos tab"
    return "Removed by YouTube" if "terminated" in text else "Couldn't open it"


def check_channels():
    """Check that channels not checked yet still open: one listing request each, no videos fetched. Sets status, note
    and name. One that YouTube or the network didn't answer for stays unchecked, for the next add or job."""
    tried = set()
    try:
        with core.new_ydl() as ydl:
            # read the list again each time, so channels added meanwhile are checked too
            while url := next((c["url"] for c in db.channels() if not c["status"] and c["url"] not in tried), None):
                tried.add(url)
                if wait(DELAY):
                    break
                meta = {}
                try:
                    core.list_video_ids(ydl, url, 1, meta)
                except core.RateLimited:
                    log("YouTube is limiting us. Stopped checking, the rest are checked later", "warn")
                    break
                except Exception as e:
                    reason = why_failed(e)
                    if reason:
                        db.update_channel(url, status="failed", note=reason)
                    log(f"{reason or 'No answer, will check later'}: {channel_label(url)} ({e})", "error" if reason else "warn", e)
                    continue
                db.update_channel(url, status="ok", note="", **({"name": meta["name"]} if meta.get("name") else {}))
                log(f"Works: {channel_label(url)}", "ok")
    except Exception as e:
        log(f"The check stopped: {e}", "error", e)
    finally:
        job["running"] = False  # not finish(): there are no videos to count and no error log to send


def check_new():
    """Check channels not checked yet, in the background. If a job is running, it does this when it ends."""
    if any(not c["status"] for c in db.channels()):
        try:
            start("Check new channels", check_channels)
        except HTTPException:
            pass


def run_summaries(ids, push=True, email=False):
    try:
        send_summaries(summarize_all(ids), push, email)
    except Exception as e:
        log(f"The job stopped: {e}", "error", e)
    finally:
        finish()


def summarize_all(ids):
    """Summarise each video with Gemini, skipping ones already done with this prompt. Returns the IDs summarised."""
    done = []
    prompt = db.prompt() or analysis.PROMPT
    if not analysis.ready():
        log("Not summarising: no AI key. Add one in Settings", "warn")
        return done
    for n, vid in enumerate(ids, 1):
        if job["stop"]:
            return done
        v, prefix = db.get(vid), f"({n}/{len(ids)})"
        if not v or v["status"] != "ok":
            continue
        old = db.get_summary(vid)
        if old and old["prompt_version"] == analysis.version(prompt):
            log(f"Already summarised: {v['title']}", "warn")
            continue
        if not v["full_text"]:
            log(f"No transcript to summarise: {v['title']}", "warn")
            continue
        log(f"Summarising: {v['title']} {prefix}")
        try:
            header = f"Video date: {v['upload_date'] or 'not given'}\nChannel: {v['channel']}\nTitle: {v['title']}"
            summary, model = analysis.summarize(f"{header}\n\nTranscript:\n{v['full_text']}", log, prompt)
        except (analysis.Busy, urllib.error.URLError) as e:  # next videos would fail the same way
            log(f"Stopped summarising: {'the AI service is busy, try later' if isinstance(e, analysis.Busy) else 'no network'} ({getattr(e, 'reason', e)})", "error")
            return done
        except Exception as e:
            log(f"Couldn't summarise {v['title']} ({e})", "error", e)
            continue
        db.save_summary(vid, summary, model, analysis.version(prompt))  # saved right away
        log(f"Summarised: {v['title']}", "ok")
        count("summarised")
        done.append(vid)
    return done


def upload(suffix, text, message):
    """Add one new file to SUMMARIES_REPO, named by UTC time (never overwritten). Returns its path."""
    path = time.strftime("%Y-%m-%d_%H%M%S", time.gmtime()) + suffix
    upkeep.github(f"/contents/{path}", {"message": message, "content": base64.b64encode(text.encode()).decode()})
    return path


def send_summaries(ids, push=True, email=False):
    """Send this run's relevant summaries: one email, and one new file in SUMMARIES_REPO. Each only if on and set up."""
    relevant = [i for i in ids if (s := db.get_summary(i)) and s["relevant"]]
    if len(relevant) < len(ids):
        log(f"Skipped {len(ids) - len(relevant)} irrelevant summaries (kept in the app)")
    ids = relevant
    if not ids:
        return
    text = "\n\n".join(f"{analysis.to_text(v, db.get_summary(i)['summary'])}\n{v['url']}"
                        for i in ids if (v := db.get(i)))
    if email:
        email_summaries(text, len(ids))
    if not push:
        log("Not sending to GitHub: turned off")
        return
    if not (keys.get("GITHUB_TOKEN") and keys.get("SUMMARIES_REPO")):
        log("Not sending to GitHub: GITHUB_TOKEN or SUMMARIES_REPO not set", "warn")
        return
    try:
        path = upload(".txt", text, f"{len(ids)} summaries")
        log(f"Sent {len(ids)} summaries to GitHub ({path})", "ok")
    except Exception as e:  # summaries are already saved locally; only the upload failed
        log(f"Couldn't send summaries to GitHub: {http_reason(e)}", "error", e)


def gmail(address, password, subject="", text=""):
    """Log in to Gmail and, if there is a text, email it from that address to itself. Nobody else can be sent to."""
    # the context makes Python check that it's really Gmail; smtplib doesn't by default
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30, context=ssl.create_default_context()) as server:
        server.login(address, password)
        if text:
            msg = EmailMessage()
            msg["From"] = msg["To"] = address
            msg["Subject"] = subject
            msg.set_content(text)
            server.send_message(msg)


def gmail_reason(e):
    """Plain-English reason for a failed email. Never Gmail's own message, as it may have the address in it."""
    code, text = getattr(e, "smtp_code", 0), str(getattr(e, "smtp_error", ""))
    if isinstance(e, smtplib.SMTPAuthenticationError) and code >= 500:
        if "pplication-specific" in text:
            return "that's your normal password. Make an app password and use that"
        return "Gmail refused the address or app password. Enter them again in Settings"
    if "5.4.5" in text:
        return "Gmail's daily sending limit is reached. Try again tomorrow"
    if isinstance(e, smtplib.SMTPException):
        return f"Gmail is busy or refused it, try again later ({code or type(e).__name__})"
    if isinstance(e, OSError):
        return "can't reach Gmail"
    return type(e).__name__


def email_summaries(text, n):
    """One try. A failure is only a warning: the summaries are saved in the app, so the run itself went fine."""
    address, password = keys.get("GMAIL_ADDRESS"), keys.get("GMAIL_PASSWORD")
    if not (address and password):
        log("Not emailing: Gmail isn't set up. Add it in Settings", "warn")
        return
    try:
        gmail(address, password, f"{n} new video {'summary' if n == 1 else 'summaries'}", text)
        log(f"Emailed {n} {'summary' if n == 1 else 'summaries'}", "ok")
    except Exception as e:
        log(f"Couldn't email the summaries: {gmail_reason(e)}", "warn", db.error_text(e, said=False))


def report_errors():
    """If this job logged any errors, upload its whole log so they show up in the review."""
    if not (keys.get("GITHUB_TOKEN") and keys.get("SUMMARIES_REPO")) or not any(l["level"] == "error" for l in job["log"]):
        return
    text = "\n".join(time.strftime("%Y-%m-%d %H:%M:%S UTC  ", time.gmtime(l["time"])) + l["msg"] for l in job["log"])
    try:
        path = upload("_errors.txt", text, "job errors")
        log(f"Sent this error log to GitHub ({path})", "warn")
    except Exception as e:
        log(f"Couldn't send the error log to GitHub: {http_reason(e)}", "error", e)


def start(title, target, *args):
    """Run target(*args) as the one background job. title heads its part of the log."""
    with start_lock:
        if job["running"]:
            raise HTTPException(409, "A job is already running")
        job.update(running=True, stop=False, log=[], id=db.next_job_id(), started=time.time(), counts={},
                   limited=False, checking=target is check_channels)
    log(title, "job")
    threading.Thread(target=contextvars.copy_context().run, args=(target, *args), daemon=True).start()  # with a copy, as a new thread forgets db.source
    return {"ok": True}


class FetchRequest(BaseModel):
    text: str = ""           # any text containing URLs
    max_new: int = 0         # 0 = no limit
    summarize: bool = False  # summarise the new videos afterwards
    push: bool = True        # send the summaries to GitHub
    email: bool = False      # email the summaries


@app.post("/api/fetch")
def start_fetch(req: FetchRequest):
    urls = core.parse_urls(req.text)
    if not urls:
        raise HTTPException(400, "No URLs found")
    other = [u for u in urls if not core.is_youtube(u)]
    if other:
        raise HTTPException(400, f"Only YouTube links work. Remove: {', '.join(other)}")
    return start("Fetch pasted URLs", run_job, urls, req.max_new, req.summarize, req.push, req.email)


@app.post("/api/fetch-channels")
def start_fetch_channels(req: FetchRequest):
    return fetch_channels(req, "Fetch my channels")


def fetch_channels(req, title):
    """Like /api/fetch, but for the enabled channels in the channels table (new videos only)."""
    urls = [c["url"] for c in db.channels() if c["enabled"]]
    if not urls:
        raise HTTPException(400, "No channels enabled")
    return start(title, run_job, urls, req.max_new, req.summarize, req.push, req.email, NEWEST_PER_CHANNEL)


def due_times(s):
    """Every scheduled time (datetime) from 8 days ago to 8 days ahead, in order."""
    tz = ZoneInfo(s["timezone"])
    today = datetime.now(tz).date()
    dates = [today + timedelta(days=n) for n in range(-8, 9)]
    return [datetime.combine(d, clock.fromisoformat(t), tz) for d in dates if str(d.weekday()) in s["days"]
            for t in s["times"].split(",") if t]


def problem():
    """What the user should know about, for the top of the page. "" if all is well."""
    if e := db.event("run_failed"):
        return e["note"]
    s = db.schedule()
    since = max(e["time"] for name in ("run_ok", "schedule_changed") if (e := db.event(name)))
    if s["enabled"] and any(since < d.timestamp() < days_ago(2) for d in due_times(s)):
        return f"No successful run since {day_text(since)}. Check the log."
    if e := db.event("backup_failed"):
        return e["note"]
    return ""


def day_text(t):
    return f"{datetime.fromtimestamp(t, ZoneInfo(db.schedule()['timezone'])):%a %d %b, %H:%M}"


def older_than(name, days):
    e = db.event(name)
    return not e or e["time"] < days_ago(days)


def look_after():
    """Daily backup and weekly yt-dlp update, while no job runs. Called from run_schedule."""
    if job["running"]:
        return
    if older_than("backup", 1):
        db.set_event("backup")  # first, so a failing backup is tried once a day, not all the time
        try:
            upkeep.backup_here()
            where = "on this computer"
            if keys.get("GITHUB_TOKEN") and keys.get("SUMMARIES_REPO"):
                where += " and GitHub" if upkeep.backup_github() else " only: the GitHub repo is public"
            log(f"Backed up {where}")
            db.clear_event("backup_failed")
        except Exception as e:
            db.set_event("backup_failed", f"The backup failed on {day_text(time.time())}: {http_reason(e)}")
            log(f"Couldn't back up: {http_reason(e)}", "warn", e)
    # RESTARTS is set in compose.dev.yml: Docker starts the app again after it quits, which loads the new yt-dlp
    if os.environ.get("RESTARTS") and older_than("update", 7):
        with start_lock:  # no job can start while files are being replaced
            if not job["running"] and upkeep.update(log):
                os.kill(os.getppid(), signal.SIGTERM)  # uvicorn's main process (this one is its --reload child)
                time.sleep(60)  # wait here to be stopped


def run_schedule():
    """Start a channel run at each scheduled time. If the app was off or busy then, run once as soon as it can.
    Also looks after backups and updates, in the same thread so an update can't cut off a run that is starting."""
    db.source.set("schedule")
    while True:
        try:
            s = db.schedule()
            due = [d for d in due_times(s) if d.timestamp() <= time.time()]
            if s["enabled"] and due and due[-1].timestamp() > (s["last_run"] or 0) and not job["running"]:
                late = time.time() - due[-1].timestamp() > 600
                db.update_schedule(last_run=time.time())  # first, so a crash can't make it run again and again
                fetch_channels(FetchRequest(max_new=s["max_new"], summarize=s["summarize"], push=s["push"], email=s["email"]),
                               "Scheduled run" + (f" (late, was due {due[-1]:%a %H:%M})" if late else ""))
        except Exception as e:
            why = getattr(e, "detail", e)
            log(f"Scheduled run skipped ({why})", "warn", e)
            db.set_event("run_failed", f"The scheduled run on {day_text(time.time())} didn't start: {why}")
        try:
            look_after()
        except Exception as e:
            log(f"Backup or update check failed ({e})", "warn", e)
        time.sleep(20)


threading.Thread(target=run_schedule, daemon=True).start()


@app.get("/api/schedule")
def get_schedule():
    """The schedule settings, plus when it next runs (unix time; null if no day or time is picked)."""
    s = db.schedule()
    coming = [d for d in due_times(s) if d.timestamp() > time.time()]
    return s | {"times": [t for t in s["times"].split(",") if t], "next_at": coming[0].timestamp() if coming else None}


class ScheduleUpdate(BaseModel):
    enabled: bool | None = None
    days: str | None = Field(None, pattern=r"^[0-6]{0,7}$")  # Monday = 0
    times: list[Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]] | None = None
    timezone: str | None = None  # e.g. "Asia/Seoul"
    max_new: int | None = Field(None, ge=0)  # 0 = no limit
    summarize: bool | None = None
    push: bool | None = None
    email: bool | None = None


@app.patch("/api/schedule")
def update_schedule(req: ScheduleUpdate):
    if req.timezone is not None and req.timezone not in available_timezones():
        raise HTTPException(400, "Unknown timezone")
    new = req.model_dump(exclude_none=True)
    if req.times is not None:
        times = sorted(set(req.times))
        minutes = [int(t[:2]) * 60 + int(t[3:]) for t in times]
        # each run asks YouTube about every channel, so keep them apart (also across midnight)
        if len(times) > 1 and any(b - a < 60 for a, b in zip(minutes, minutes[1:] + [minutes[0] + 1440])):
            raise HTTPException(400, "Keep times at least an hour apart, so YouTube doesn't block you")
        new["times"] = ",".join(times)
    if new.keys() & {"enabled", "days", "times", "timezone"}:
        new["last_run"] = time.time()  # so a time that has already passed waits for its next turn
        db.set_event("schedule_changed")
    db.update_schedule(**new)
    return get_schedule()


@app.get("/api/channels")
def list_channels():
    return db.channel_stats()


class ChannelsRequest(BaseModel):
    text: str  # one or many channel links / @handles, any format


@app.post("/api/channels")
def add_channels(req: ChannelsRequest):
    urls, rejected = core.parse_channels(req.text)
    added = sum(db.add_channel(u) for u in urls)
    check_new()
    return {"added": added, "existing": len(urls) - added, "rejected": rejected}


class ChannelUpdate(BaseModel):
    url: str
    enabled: bool | None = None
    move: int = 0  # places to move in the list: -1 = up one, 3 = down three


@app.patch("/api/channels")
def update_channel(req: ChannelUpdate):
    db.update_channel(req.url, **req.model_dump(exclude={"url", "move"}, exclude_none=True))
    if req.move:
        db.move_channel(req.url, req.move)
    return {"ok": True}


@app.delete("/api/channels")
def delete_channel(url: str):
    db.delete_channel(url)
    return {"ok": True}


class SummarizeRequest(BaseModel):
    ids: list[str]
    push: bool = True  # send the summaries to GitHub
    email: bool = False  # email the summaries


@app.post("/api/summarize")
def start_summarize(req: SummarizeRequest):
    if not req.ids:
        raise HTTPException(400, "No videos selected")
    if not analysis.ready():
        raise HTTPException(400, "No AI key. Add one in Settings")
    return start(f"Summarise {len(req.ids)} video(s)", run_summaries, req.ids, req.push, req.email)


@app.post("/api/stop")
def stop():
    """Stop the running job after the current video (saved videos/summaries are kept)."""
    if job["running"] and not job["stop"]:
        job["stop"] = True
        log("Stop", "asked")
        log("Stopping after the current video…", "warn")
    return {"ok": True}


@app.get("/api/status")
def status():
    """The current job, any problem to show, plus which keys are set (yes/no only, never the keys), so the UI can grey out the rest."""
    return job | {"has": {"ai": analysis.ready(), "github": bool(keys.get("GITHUB_TOKEN") and keys.get("SUMMARIES_REPO")),
                          "email": bool(keys.get("GMAIL_ADDRESS") and keys.get("GMAIL_PASSWORD"))},
                  "problem": problem(),
                  "last_fetch": db.event("run_failed") or db.event("run_ok")}  # a good run clears run_failed


@app.get("/api/settings")
def get_settings():
    """Which keys are set, and if they were saved here (else .env). Never the keys: only the last 4 characters, and only if LOCAL_ONLY."""
    def info(name):
        key = keys.get(name)
        return {"set": bool(key), "saved": keys.is_saved(name), "end": key[-4:] if LOCAL_ONLY and len(key) > 12 else ""}
    services = [{"id": i, "name": s["name"], "get_key": s["get_key"], "models": analysis.models(i)}
                | info(analysis.key_name(i)) for i, s in analysis.SERVICES.items()]
    return {"local_only": LOCAL_ONLY, "service": analysis.service(), "services": services, "github": info("GITHUB_TOKEN"),
            "repo": keys.get("SUMMARIES_REPO"), "email": info("GMAIL_PASSWORD") | {"end": ""}, "address": keys.get("GMAIL_ADDRESS")}


def check_key_text(key):
    if not re.fullmatch(r"[!-~]+", key):  # plain characters, no spaces
        raise HTTPException(400, "That doesn't look like a key. Copy it again")


class AiSettings(BaseModel):
    service: str
    key: str = ""    # "" = keep the saved key
    models: str = Field("", max_length=200)  # comma-separated, tried in order


@app.put("/api/settings/ai")
def save_ai(req: AiSettings):
    """Choose the service for summaries. Tested first; nothing is saved if the test fails."""
    if req.service not in analysis.SERVICES:
        raise HTTPException(400, "Unknown service")
    name = analysis.key_name(req.service)
    models = analysis.split(req.models) or analysis.split(analysis.SERVICES[req.service]["models"])
    key = req.key.strip() or keys.get(name)
    check_key_text(key)
    works, busy = 0, ""
    for model in models:  # a very short summary with each: checks the key, model name and account credit in one go
        try:
            analysis.ask("Title: Test\n\nTranscript:\nTea is best hot.", model, analysis.PROMPT, req.service, key, log, "key test")
            works += 1
        except analysis.Busy as e:  # fine if another model works
            busy = f"Not saved. Try again later. {e}"
        except (RuntimeError, ValueError) as e:
            raise HTTPException(400, f"Not saved. {e}")
        except OSError:
            raise HTTPException(502, "Not saved. No internet connection")
    if not works:
        raise HTTPException(502, busy)
    keys.save(**{"AI_SERVICE": req.service, f"{req.service.upper()}_MODEL": ",".join(models)} | ({name: key} if req.key.strip() else {}))
    return {"msg": "Saved. It works."}


class GithubKey(BaseModel):
    key: str
    repo: str


@app.put("/api/settings/github")
def save_github(req: GithubKey):
    """Tested first by adding a small file to the repo; nothing is saved if that fails."""
    token = req.key.strip()
    repo = re.sub(r"^(https?://)?(www\.)?github\.com/|(\.git)?/?$", "", req.repo.strip())  # a pasted link is fine too
    if not re.fullmatch(r"[\w-]+/[\w.-]+", repo, re.ASCII):
        raise HTTPException(400, "Write the repo as owner/name, or paste its link")
    check_key_text(token)
    found = None
    try:
        found = upkeep.github(repo=repo, token=token)
        upkeep.put_file("connection-test.txt", "YT Transcripts can add files here. You can delete this one.\n",
                        "Connection test", repo=repo, token=token)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            why = "GitHub doesn't accept this token. Copy it again, or make a new one"
        elif e.code in (403, 404):
            why = ("This token can't add files to the repo. Set its Contents permission to Read and write" if found else
                   "Can't open this repo. Check its name, and that you picked it when making the token")
        else:
            why = f"GitHub had a problem, try again later ({e.code})"
        raise HTTPException(400, f"Not saved. {why}")
    except OSError:
        raise HTTPException(502, "Not saved. No internet connection")
    keys.save(GITHUB_TOKEN=token, SUMMARIES_REPO=repo)
    return {"msg": "Saved. A test file was added to your repo." if found.get("private")
            else "Saved, but this repo is public. Anyone can read your summaries, and backups won't be sent to it."}


class GmailKey(BaseModel):
    address: str = Field(max_length=200)
    password: str = Field(max_length=100)


gmail_tried = {}  # "login" or "send" -> when it was last tried by hand


def try_gmail(what, gap, *args):
    """gmail(), at most once per gap seconds, so pressing the button often can't get the account limited."""
    with start_lock:
        if (left := gmail_tried.get(what, 0) + gap - time.time()) > 0:
            raise HTTPException(429, f"Wait {left:.0f} seconds, then try again")
        gmail_tried[what] = time.time()
    try:
        gmail(*args)
    except Exception as e:
        why = gmail_reason(e)
        raise HTTPException(400, f"{'Not saved' if what == 'login' else 'Not sent'}: {why}")


@app.put("/api/settings/email")
def save_email(req: GmailKey):
    """Tested first by logging in, which sends nothing; not saved if that fails."""
    address, password = req.address.strip(), "".join(req.password.split())  # Google shows it in groups of 4
    if not re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", address, re.ASCII):
        raise HTTPException(400, "That doesn't look like an email address")
    if not re.fullmatch(r"[a-z]{16}", password):
        raise HTTPException(400, "An app password has 16 letters, made by Google")
    try_gmail("login", 15, address, password)
    keys.save(GMAIL_ADDRESS=address, GMAIL_PASSWORD=password)
    return {"msg": "Saved. The login works."}


@app.post("/api/settings/email/test")
def send_test_email():
    address, password = keys.get("GMAIL_ADDRESS"), keys.get("GMAIL_PASSWORD")
    if not (address and password):
        raise HTTPException(400, "Gmail isn't set up")
    try_gmail("send", 60, address, password, "Test from YT Transcripts", "Emails work. New video summaries will look like this, as plain text.")
    return {"msg": "Sent. Check your inbox."}


@app.delete("/api/settings/{service}")
def remove_key(service: str):
    if service == "github":
        names = ["GITHUB_TOKEN", "SUMMARIES_REPO"]
    elif service == "email":
        names = ["GMAIL_PASSWORD", "GMAIL_ADDRESS"]
    elif service in analysis.SERVICES:
        names = [analysis.key_name(service)]
    else:
        raise HTTPException(404, "Not found")
    keys.save(**dict.fromkeys(names, ""))
    return {"msg": "Removed. Now using the key in .env." if keys.get(names[0]) else "Removed."}


@app.get("/api/prompt")
def get_prompt():
    own = db.prompt()
    return {"text": own or analysis.PROMPT, "own": bool(own)}


class PromptUpdate(BaseModel):
    text: str = Field(max_length=10000)  # "" = back to the default


@app.put("/api/prompt")
def save_prompt(req: PromptUpdate):
    text = req.text.replace("\r\n", "\n").strip()
    if problem := analysis.prompt_problem(text):
        raise HTTPException(400, f"Not saved. {problem}")
    db.save_prompt("" if text == analysis.PROMPT else text)
    return get_prompt()


@app.get("/api/log")
def recent_log(limit: int = 300):
    """Log lines across jobs (kept in the database), oldest first."""
    return db.recent_logs(limit)


@app.delete("/api/log")
def clear_log():
    """Empty the saved log. Not while a job runs, so its lines aren't lost."""
    if job["running"]:
        raise HTTPException(409, "A job is running")
    db.clear_logs()
    job["log"] = []
    return {"ok": True}


@app.get("/api/videos")
def videos(q: str = ""):
    return db.search(q)


@app.delete("/api/videos")
def delete_videos(ids: str):
    """ids=a,b,c"""
    db.delete(ids.split(","))
    return {"ok": True}


@app.get("/api/videos/{vid}")
def video(vid: str):
    v = db.get(vid)
    if not v:
        raise HTTPException(404, "Not found")
    s = db.get_summary(vid)
    if not s:
        return v | {"summary": ""}
    s = s["summary"]
    # summary: the text Copy gives. The rest is the same in parts, for reading
    return v | {"summary": analysis.to_text(v, s), "relevant": s.get("relevant") is not False,
                "reason": s.get("relevance_reason") if "relevant" in s else "", "sections": analysis.sections(s),
                "free": s.get(analysis.FREE, "")}  # a free-form answer, as Markdown


@app.get("/api/export", response_class=PlainTextResponse)
def export(q: str = "", ids: str = "", full: bool = False, summaries: bool = False, irrelevant: bool = True):
    """Matching (or chosen, ids=a,b,c) transcripts, or their summaries, as one copy-paste friendly text.
    irrelevant=false leaves out those the AI marked irrelevant."""
    wanted = set(ids.split(",")) if ids else None
    parts = []
    for v in db.with_text("" if wanted else q):
        if wanted and v["id"] not in wanted:
            continue
        s = db.get_summary(v["id"])
        if not irrelevant and s and s["relevant"] == 0:
            continue
        if summaries:  # videos without a summary are left out
            if s:
                parts.append(analysis.to_text(v, s["summary"]))
            continue
        text = v["full_text"] if full else v["filtered_text"]
        if text:
            parts.append(f"===== {v['title']} ({v['upload_date']} | {v['channel']}) =====\n{v['url']}\n{text}")
    return PlainTextResponse("\n\n".join(parts))
