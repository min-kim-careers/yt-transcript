# YouTube Transcripts

I follow more YouTube channels than I have time to watch. This app checks them on a schedule, gets each new video's transcript, and has an AI model turn it into a short, structured summary. The useful summaries go to a private GitHub repo, where my AI assistant can read them.

It runs unattended on a Debian mini PC.

![Channels tab in dark mode: a table of saved channels with the date of each one's latest video and how many of its summaries were relevant](screenshot.png)

*Screenshots use demo data.*

**Stack:** Python, FastAPI, SQLite, yt-dlp, Gemini API, Svelte 5, Tailwind, Docker Compose

## How it works

```
schedule > new videos from saved channels (yt-dlp) > transcript > SQLite
         > AI summary as JSON, with a relevant / not relevant flag if your prompt asks for one
         > relevant summaries > one text file per run in a GitHub repo
```

New channels are checked when you add them, and the list can be filtered and reordered.

Each summary has fixed fields. You can rewrite the prompt in Settings, and its field list becomes the JSON schema the model has to follow.

![A summary with the fields main point, key points, facts and figures, what to do and coming up](screenshot-summary.png)

<table>
  <tr>
    <td width="70%"><img src="screenshot-videos.png" alt="Video list grouped by the day each video was fetched"></td>
    <td width="30%"><img src="screenshot-phone.png" alt="The Channels tab on a phone"></td>
  </tr>
</table>

## Problems I had to solve

**YouTube blocks clients that ask too much.** Only one job runs at a time, with 2 seconds between videos. A video that has been stored is skipped by later channel runs. On a 429 the app waits 1, 3, then 10 minutes, and stops if it is still blocked.

**AI models run out of quota.** Each model in the list is tried in order. If all are busy, the list is retried after 10 and 30 seconds, then the job stops. Finished summaries are already saved, and the next channel run picks up recent videos that were missed.

![Log tab: a scheduled run that switched to a backup model after a 429 error](screenshot-log.png)

**Changing the prompt makes old summaries out of date.** Every summary stores the version of the prompt that made it. When you summarise videos again, the ones that are still current are skipped.

**YouTube labels some translated captions as originals.** The app goes by the video's own language, then prefers captions written by a person over automatic ones. It supports Korean and English.

**Nobody is watching when it breaks.** A failed run shows a message in the app. The database is backed up daily. yt-dlp is updated weekly, and the old version is put back if the new one doesn't load.

## What I tried and dropped

I first ran the summaries on a local 8B model. It was too slow, couldn't run 24/7, and long transcripts had to be split into chunks. A hosted model takes the whole transcript in one request.

## How it was built

I designed it and run it. Most of the code was written with Claude. [`CLAUDE.md`](CLAUDE.md) has the rules I gave it.

## Limits

- There is no login. It is built for one person on a private network.
- There are no automated tests yet.
- Summaries can be wrong. Check anything important against the transcript, which is kept in the app.

## Run it

You need [Docker](https://docs.docker.com/get-started/get-docker/).

```bash
git clone https://github.com/min-kim-careers/yt-transcript
cd yt-transcript
docker compose -f compose.dev.yml up -d
```

Open http://localhost:5173. The first start takes a few minutes. Add an AI key in **Settings** to get summaries (Gemini, OpenAI, Claude or OpenRouter). GitHub and email (through your own Gmail) are optional.

To stop it, run `docker compose -f compose.dev.yml down`. Your data is kept.

<details>
<summary><b>Settings in a file, backups and restore</b></summary>

Keys can also go in `.env`: `GEMINI_API_KEY`, `GITHUB_TOKEN` (fine-grained, Contents read/write on one repo) and `SUMMARIES_REPO`. Optional `keywords.local.txt` (one per line) sets the words for the transcript filter.

**Every day** a full copy of the database goes to `backups/`, and the last 7 are kept. If the GitHub repo is private, your summaries, channels, prompt and schedule also go there as `backup/app-data.json`. Transcripts and keys are never included.

**To restore** a copy from `backups/`, or `app-data.json` after downloading it into this folder:

```bash
docker compose -f compose.dev.yml exec api python upkeep.py restore backups/transcripts-2026-12-28.db
```

What you had before is saved in `backups/` first. After restoring `app-data.json`, summaries are back but their transcripts are empty. To get one back, delete the video and fetch it again.

</details>

<details>
<summary><b>Security</b></summary>

**Anyone who can open the app can read, change or delete everything in it.**

- By default only your own computer can open it. `BIND=0.0.0.0` in `.env` opens it to your whole network over unencrypted `http`, and every device on it can then replace your keys.
- Never open port 5173 on your router. To use it from a phone, use a private network such as Tailscale.
- Use a separate AI key for this app, with a spending limit if billing is on. Limit the GitHub token to the one summaries repo.

**Protected:** The app never shows a full key. A key is only sent to the service it belongs to, over HTTPS. Requests from other websites are refused, and only YouTube links are fetched.

**Not protected:** `.env`, `secrets.json`, `transcripts.db` and `backups/` are not encrypted. Full transcripts go to the AI service you choose, and some may use them to improve their products, most often on free plans. Summaries and error logs go to your GitHub repo if you set one up. Make it private. A Gmail app password opens the whole mailbox, so a separate Gmail account is safer.

</details>

For personal use. You are responsible for following YouTube's Terms of Service. Don't redistribute transcripts.
