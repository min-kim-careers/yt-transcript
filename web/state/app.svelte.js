// What the whole page shares: the server's status, requests to it, messages and copying
import { toast } from "svelte-sonner"
import { saved } from "./saved.js"
import { library, loadVideos } from "./library.svelte.js"
import { loadChannels, loadSchedule } from "./sources.svelte.js"
import { openSettings } from "./prefs.svelte.js"

// run options for each way of starting a run (the schedule keeps its own on the server). max_new 0 = no limit
const base = { max_new: saved.maxNew ?? 50, summarize: saved.autoSum ?? true, push: saved.push ?? true, email: false }

class App {
  opts = $state({ urls: { ...base, ...saved.opts?.urls }, channels: { ...base, ...saved.opts?.channels }, videos: { push: base.push, email: false, ...saved.opts?.videos } })
  dismissed = $state(saved.dismissed ?? "") // problem message closed by the user; a new one shows again
  tab = $state(["videos", "channels", "log"].includes(saved.tab) ? saved.tab : saved.tab === "urls" ? "videos" : "channels") // open tab at the top. "urls": the old Add videos tab
  seenLog = $state(saved.seenLog ?? 0) // newest log line when the Log tab was last open
  has = $state({ ai: true, github: true, email: true }) // which keys the server has; turning on a feature without one says what it needs
  lastFetch = $state(null) // the last channel run: {name: "run_ok" or "run_failed", time}, null if never
  problem = $state("") // something went wrong while nobody was looking, e.g. the last run failed
  running = $state(false) // is a job running on the server
  job = $state("") // which job this page started: "urls", "channels" or "summarize"
  checking = $state(false) // is the running job checking newly added channels
  started = $state(0) // when the running job started (ms, from the server)
  now = $state(Date.now()) // updated each poll, for the elapsed time
  busy = $state("") // button waiting for the server, e.g. "copy"
  copied = $state("") // button that just copied, shows "Copied ✓" for 2s
  log = $state([]) // job log lines
  messages = $state() // the element they show in
  logBox = $state() // the log <pre>, scrolled to the newest line when one arrives
  lastLogId = $derived(this.log.at(-1)?.id)
  // the last job had an error, and the Log tab hasn't been open since
  newError = $derived(!this.running && this.log.slice(this.log.findLastIndex((l) => l.level === "job") + 1).some((l) => l.level === "error" && l.id > this.seenLog))
  elapsed = $derived.by(() => {
    const sec = Math.max(0, Math.round((this.now - this.started) / 1000))
    return sec < 60 ? `${sec}s` : `${Math.floor(sec / 60)}m ${sec % 60}s`
  })
}
export const app = new App()

export const fail = (r, text = "Something went wrong") => toast.error(typeof r.detail === "string" ? r.detail : text)
const missing = { ai: "Summaries need an AI key", github: "Sending to GitHub needs a token", email: "Emails need Gmail" }
// is this set up? If not, say so, with a way to Settings
export function ready(key) {
  if (app.has[key]) return true
  if (toast.getActiveToasts().some((t) => t.id === key)) return // already showing
  toast.warning(missing[key], { id: key, duration: 4000, action: { label: "Add in Settings", onClick: () => ((library.showAdd = false), openSettings()) } })
}

export const getJson = async (url) => (await fetch(url, { headers: { "X-From": "page" } })).json()

// Job status and the saved log: every second while a job runs, every 30 s otherwise
// (so a scheduled run shows up without reloading)
let pollTimer
export async function poll() {
  clearTimeout(pollTimer)
  const [s, lines] = await Promise.all([getJson("/api/status"), getJson("/api/log?limit=300")])
  if (lines.at(-1)?.id !== app.log.at(-1)?.id) { // something happened: refresh the list and the next run time
    loadVideos()
    loadSchedule()
    if (s.checking) loadChannels() // show each result as it comes
  }
  app.now = Date.now()
  app.started = s.started * 1000
  if (!s.running) app.job = ""
  if (app.running && !s.running) loadChannels() // a run just ended: new counts
  app.running = s.running
  app.checking = s.running && s.checking
  app.has = s.has
  app.problem = s.problem
  app.lastFetch = s.last_fetch
  app.log = lines
  pollTimer = setTimeout(poll, app.running ? 1000 : 30000)
}

export async function clearLog() {
  if (!confirm("Clear the whole log?")) return
  await fetch("/api/log", { method: "DELETE", headers: { "X-From": "page" } })
  poll()
}

export async function summarize() {
  if (!ready("ai")) return
  const res = await fetch("/api/summarize", {
    method: "POST",
    headers: { "X-From": "Summarise", "Content-Type": "application/json" },
    body: JSON.stringify({ ids: library.selected, push: app.opts.videos.push, email: app.opts.videos.email }),
  })
  if (!res.ok) return fail(await res.json().catch(() => ({})))
  app.job = "summarize"
  poll()
}

export async function stopFetch() {
  await fetch("/api/stop", { method: "POST", headers: { "X-From": "Stop" } })
}

// fetch the pasted URLs, or (channels=true) the enabled channels
export async function startFetch(channels = false) {
  const res = await fetch(channels ? "/api/fetch-channels" : "/api/fetch", {
    method: "POST",
    headers: { "X-From": channels ? "Fetch channels" : "Fetch pasted links", "Content-Type": "application/json" },
    body: JSON.stringify({ text: library.urlText, ...(channels ? app.opts.channels : app.opts.urls) }),
  })
  if (!res.ok) return fail(await res.json().catch(() => ({})))
  app.job = channels ? "channels" : "urls"
  poll()
}

// from: the button, for the server's log, which also tells the page apart from other programs
export const sendJson = (url, method, body, from = "page") =>
  fetch(url, { method, headers: { "X-From": from, "Content-Type": "application/json" }, body: JSON.stringify(body) })

// open a popup; a click outside it closes it. The press must start outside too, so selecting text past the edge doesn't close it
export function showModal(dialog) {
  const outside = (e) => {
    const b = dialog.getBoundingClientRect()
    return e.target === dialog && (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom)
  }
  let pressed = false
  dialog.addEventListener("pointerdown", (e) => (pressed = outside(e)))
  dialog.addEventListener("click", (e) => pressed && outside(e) && dialog.close())
  dialog.showModal()
  // a popup covers and blocks the page, so messages move into it. Moved, not made again, or old ones would pop up again
  const home = app.messages.parentElement
  dialog.prepend(app.messages)
  return { destroy: () => home.append(app.messages) }
}

export async function copy(text, key) {
  try {
    await navigator.clipboard.writeText(text) // only works on https or localhost
  } catch {
    // e.g. a phone opening http://<pc-ip>:5173: use the old copy method instead
    const ta = document.createElement("textarea")
    ta.value = text
    ta.readOnly = true // stops the phone keyboard popping up
    ta.style.position = "fixed"
    ta.style.opacity = "0"
    ;(document.querySelector("dialog") ?? document.body).append(ta) // the page behind an open popup can't be selected
    ta.select()
    ta.setSelectionRange(0, text.length) // iPhone needs this to select everything
    const ok = document.execCommand("copy")
    ta.remove()
    if (!ok) return toast.error("Copy failed. Try again.")
  }
  app.copied = key
  setTimeout(() => (app.copied = ""), 2000)
}
