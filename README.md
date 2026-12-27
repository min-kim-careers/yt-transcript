# YouTube Transcripts

Scheduled pipeline that turns long Korean and English YouTube videos into short, structured summaries with Gemini, and sends the relevant ones to a private GitHub repo, mainly so an AI assistant can read them without copy and paste. Runs unattended on a Debian mini PC. You choose what the summaries contain.

```
schedule → yt-dlp: new videos from saved channels → transcript → SQLite
             → Gemini Flash (Flash-Lite fallback), JSON schema, relevance flag
             → relevant summaries → one file per run in your GitHub repo
```

![A run falls back from Gemini Flash to Flash-Lite on a 429 and still finishes](screenshot.png)

- **Rate-limit safe:** never re-fetches known videos; 2s delay; 60/180/600s backoff on 429.
- **Model fallback:** tries each Gemini model in order, retries, then stops cleanly.
- **Choice of AI:** Gemini, OpenAI, Claude or OpenRouter, each with optional backup models. No extra packages.
- **Your own prompt:** change what summaries contain in Settings.
- **Versioned prompts:** a prompt change re-summarises only stale videos.
- **Looks after itself:** daily backups, tested yt-dlp updates, and a banner when a run fails.
- **Web UI** to manage channels, browse transcripts and watch the job log.

Stack: Python, FastAPI, yt-dlp, SQLite, Gemini API, Svelte 5, Tailwind, Docker Compose.

**Dropped:** a local 8B model. Too slow, couldn't run 24/7, and long transcripts needed chunking.

**How it was built:** I designed it, reviewed every change and run it. Most code was written with Claude (AI pair programming); `CLAUDE.md` holds my rules for it.

## Run

1. Install [Docker Desktop](https://docs.docker.com/get-started/get-docker/) and open it. On Linux, Docker Engine with Compose is enough.
2. On this page, press **Code**, then **Download ZIP**, and unzip it. Or use `git clone`.
3. Open a terminal in that folder and run:

```bash
docker compose -f compose.dev.yml up -d
```

4. Open http://localhost:5173. The first start takes a few minutes.
5. Open **Settings** and follow the steps there. An AI key is needed for summaries. GitHub is optional.

To stop the app, run `docker compose -f compose.dev.yml down`. Your data is kept.

Keys can also go in `.env`: `GEMINI_API_KEY`, `GITHUB_TOKEN` (fine-grained, Contents read/write on one repo) and `SUMMARIES_REPO`. Optional `keywords.local.txt` (one per line) for the transcript filter.

## Backups and updates

**Every day:**
- A full copy of the database goes to `backups/` on this computer. The last 7 are kept.
- If you set up a **private** GitHub repo, your summaries, channels, prompt and schedule go there as `backup/app-data.json`. Transcripts and keys are never included. This backup is never sent to a public repo, but summaries are if you choose one.

**To restore** a copy from `backups/`, or `app-data.json` after downloading it into this folder:

```bash
docker compose -f compose.dev.yml exec api python upkeep.py restore backups/transcripts-2026-12-28.db
```

What you had before is saved in `backups/` first. After restoring `app-data.json`, summaries are back but their transcripts are empty. To get one back, delete the video and fetch it again.

**yt-dlp** updates when the container starts and once a week. If a new version doesn't load, the app goes back to the old one. Otherwise it quits, and Docker starts it again with the new version.

## Security

**The app has no login.** Anyone who can open it can read, change or delete everything in it.

| Do this | If you don't |
|---|---|
| Leave it limited to your own computer (the default). `BIND=0.0.0.0` in `.env` opens it to your network | Anyone on your Wi-Fi can use it, delete your data and use up your Gemini quota |
| Never open port 5173 on your router. For your phone, use a private network such as Tailscale | Anyone on the internet can do the same |
| Use a separate Gemini key just for this app, and set a spending limit if billing is on | A leaked key can run up your bill, and revoking it breaks your other apps |
| Limit the GitHub token to the one summaries repo | A leaked token can change your other repos |
| Run `chmod 600 .env`, and never share that file | Other accounts on the computer can read your keys |
| Keep Max new low | YouTube may block your IP address for a while |

**Already protected**
- Keys saved on the Settings page are kept in `secrets.json` (readable only by the app's user) and replace those in `.env`. Git ignores both. The app never shows a full key, and keeps keys out of its database and log.
- Requests sent by other websites are refused, and they can't embed the app in their own page. Only YouTube links are fetched.
- Keys are only sent to the service they belong to (your AI service or GitHub), over HTTPS.
- Transcripts and settings stay in `transcripts.db` on your computer, which git also ignores.

**Not protected**
- If you open the app to your network, every device on it has full access and can replace your keys, over unencrypted `http`.
- `.env`, `secrets.json`, `transcripts.db` and `backups/` are not encrypted.
- Full transcripts go to the AI service you choose when you summarise. Some may use them to improve their products, most often on free plans, so check the one you choose. Summaries and error logs go to your GitHub repo if you set one up, so make it private.

If a key leaks, revoke it where you made it first, then save a new one in Settings or `.env`.

For personal use. Follow YouTube's Terms of Service and don't redistribute transcripts.
