# YouTube Transcripts App

Fetches Korean/English transcripts from YouTube channels/playlists/videos via yt-dlp, stores them in SQLite, filters the parts that match your keywords, and summarises them with an AI service, for reading or pasting into an LLM.

## Structure
- `core.py`: YouTube logic only (list videos, pick captions, parse json3, chunk, keyword filter). No web/DB code.
- `analysis.py`: LLM logic only. The built-in `PROMPT` is general: keep personal topics in the user's own prompt, not in this public repo. Whole video (date, channel, title + full transcript, not the filtered text) in one Gemini call (OpenAI-compatible API, JSON schema); one try per model in `GEMINI_MODELS`; a busy one (429/503, reason logged) falls through to the next; only if all are busy, the list is retried after 10s and 30s. Other services (OpenAI, Claude, OpenRouter: `SERVICES`, chosen in Settings) take the same request, each with its own comma-separated model list; addresses are fixed so a key can't be sent elsewhere. Formats the template. No web/DB code. `PROMPT_VERSION`: bump after changing the default prompt/schema. The user's own prompt (Settings popup, `prompt` table) replaces `PROMPT`; its "Fields:" lines (names in any language) define the JSON schema; without them the answer is free-form Markdown, saved under `FREE` and shown sanitised. `relevant` is an optional field: without it every summary counts as relevant. Never special-case other field names.
- `db.py`: SQLite (`transcripts.db`; tables `videos`, `summaries` (one per video; `relevant` 0/1 from Gemini), `channels` (`position` = list order: top channels are fetched and summarised first), `logs` (kept `LOG_DAYS` = 90 days and at most `LOG_SIZE`; for debugging, `source` says what started it (`page: <button>`, `schedule`, `app start` or `another program`), `detail` has an unexpected error in full, and the levels in `HIDDEN` (`ai`: one line per AI request, `asked`, `crash`) aren't shown on the page or uploaded: read them with SQL. Never log a key, transcript, summary, prompt or email), `schedule` (one row: schedule settings) and `events` (when a run, backup or update last happened; feeds the problem message: `problem` in /api/status)).
- `app.py`: FastAPI server. One background job at a time (fetch or summarize). A thread starts channel runs at the days and times in the `schedule` table (set in the UI, off for new users); a run missed while the app was off or busy happens once, as soon as it can.
- `keys.py`: the user's keys, from `secrets.json` (saved in the Settings popup; wins) or `.env`. Never return or log a key.
- `upkeep.py`: backups (daily full copy in `backups/`; daily `backup/app-data.json` in SUMMARIES_REPO, only if that repo is private, never transcripts or keys), restore (command line) and yt-dlp updates (tested, rolled back if it doesn't load). Run from the schedule thread in `app.py`, never during a job. To load an update the app quits and Docker restarts it (`RESTARTS` in compose).
- `web/`: Svelte 5 (runes) + Vite + Tailwind v4. `App.svelte` (the page: what runs by itself, and where each part goes), `page/` (one file for each part: `Videos`, `Channels`, `Schedule`, `Log`, `AddVideos`, `Settings`, `Viewer`; `parts.svelte` has the small pieces that more than one draws), `state/` (what they share and what their buttons do, one object each: `app` (server status, requests, messages), `library` (videos), `sources` (channels and schedule), `prefs` (Settings); `text.js` has shared class names and dates. Put new code with what it's about, not in `App.svelte`), `main.js`, `app.css` (shadcn colours, dark follows the system), `index.html`. Controls are shadcn-svelte components in `lib/ui/`: generated code, don't hand-edit; messages are toasts (`toast` from svelte-sonner), never `alert()`; add one with `pnpm dlx shadcn-svelte add <name>` (set up by `components.json`, `jsconfig.json`).

## Run
docker compose -f compose.dev.yml up -d    # http://localhost:5173, reloads on save
Without Docker: `uvicorn app:app --reload` + `pnpm dev` in web/ (proxies /api to :8000).
Summaries need `GEMINI_API_KEY` in `.env` (optional `GEMINI_MODELS`, comma-separated, tried in order). Optional `GITHUB_TOKEN` + `SUMMARIES_REPO`: each summary run uploads its relevant summaries (irrelevant ones are skipped, kept in the app) as one new UTC-timestamped file to that repo; a job with errors also uploads its log as `..._errors.txt`.

## API
POST /api/fetch {text, max_new, summarize, push, email} · POST /api/fetch-channels {max_new, summarize, push, email} (enabled rows of the `channels` table, newest 3 per channel uploaded in the last 7 days, plus everything since the channel's `checked_at`, up to 30 days back; dates from yt-dlp `approximate_date` in the listing, checked exactly on fetch) · GET/POST/PATCH/DELETE /api/channels (adding also checks the new ones open: one listing request each, 2s apart, no videos; waits for a running job) · GET/PATCH /api/schedule {enabled, days, times, timezone, max_new, summarize, push, email} · POST /api/summarize {ids, push, email} · POST /api/stop · GET /api/status · GET/PUT /api/prompt {text} ("" = default) · GET /api/settings, PUT /api/settings/ai {service, key, models}, PUT /api/settings/github {key, repo} (adds connection-test.txt to the repo first; not saved if that fails), PUT /api/settings/email {address, password} (logs in to Gmail first; not saved if that fails), POST /api/settings/email/test, DELETE /api/settings/{service id, github or email} · GET /api/log?limit= (kept across jobs in the `logs` table) · DELETE /api/log (refused while a job runs) · GET /api/videos?q= · DELETE /api/videos?ids= · GET /api/videos/{id} · GET /api/export?q=&ids=&full=&summaries=&irrelevant=

## Key behaviour (don't break)
- Only YouTube is ever fetched: `is_youtube` checks pasted links and yt-dlp's `allowed_extractors` enforces it.
- Rate limit protection is the top priority: scheduled times must be an hour apart; known video IDs (any status) are never re-fetched; 2s delay between videos; backoff 60/180/600s on 429/"not a bot", then stop; only one job runs at a time.
- Statuses: ok, no_captions, unavailable, old (channel run, older than MAX_AGE_DAYS; no captions fetched) are stored. Other errors are not stored, so they retry next run.
- Live streams (yt-dlp `live_status`): upcoming, live, post_live, or ended under 24h ago with no captions are not stored (`NotReady`), so retried next run.
- Caption priority: the video's own language (yt-dlp `language`) first, manual then auto (`*-orig`, then plain); then the other of ko/en. Don't trust `-orig` alone: YouTube marks many auto-translations `-orig` too.
- Filter: 45s chunks, keep keyword/number/ticker hits ±1 chunk, gaps marked `[...]`.
- Summaries: a fetch run with summarize also picks up ok videos from the last MAX_AGE_DAYS (more after a longer gap) with no summary (missed when Gemini quota ran out), in channel order; skip videos already summarized with the current `PROMPT_VERSION`; stop the job if all Gemini models are busy or Google is unreachable.

- Email (off by default): one email per run with its relevant summaries, over Gmail SMTP with an app password, only ever to the address it is sent from. One try; a failure is a warning in the log, never a failed run. Never log or return the password.

## Conventions
- Keep code minimal and readable; the owner wants to understand every line.
- Root stays flat; only `web/` is a subfolder.
- Never create files outside this project folder (no backups or copies in the home folder).
- pnpm, not npm. Plain Svelte, not SvelteKit (move to SvelteKit + adapter-static only when multiple pages are needed).
- When showing changes, show only changed files/diffs, never unchanged files.
- Be concise.

## Later (not now)
Dashboards.