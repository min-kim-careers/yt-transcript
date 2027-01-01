<script>
  import { flip } from "svelte/animate"
  import { Popover } from "bits-ui"
  import { toast } from "svelte-sonner"
  import { marked } from "marked"
  import DOMPurify from "dompurify"
  import { dragHandle, dragHandleZone } from "svelte-dnd-action"
  import * as DropdownMenu from "$lib/ui/dropdown-menu"
  import * as Pagination from "$lib/ui/pagination"
  import * as Table from "$lib/ui/table"
  import * as Tabs from "$lib/ui/tabs"
  import { Button } from "$lib/ui/button"
  import { Checkbox } from "$lib/ui/checkbox"
  import { Input } from "$lib/ui/input"
  import { NativeSelect } from "$lib/ui/native-select"
  import { Toaster } from "$lib/ui/sonner"
  import { Switch } from "$lib/ui/switch"
  import { Textarea } from "$lib/ui/textarea"
  import CalendarClock from "@lucide/svelte/icons/calendar-clock"
  import Check from "@lucide/svelte/icons/check"
  import Copy from "@lucide/svelte/icons/copy"
  import Ellipsis from "@lucide/svelte/icons/ellipsis"
  import GripVertical from "@lucide/svelte/icons/grip-vertical"
  import Trash from "@lucide/svelte/icons/trash-2"
  import ListVideo from "@lucide/svelte/icons/list-video"
  import Plus from "@lucide/svelte/icons/plus"
  import SettingsIcon from "@lucide/svelte/icons/settings"
  import SlidersHorizontal from "@lucide/svelte/icons/sliders-horizontal"
  import X from "@lucide/svelte/icons/x"

  // --- UI settings remembered in this browser ---
  let saved = {}
  try {
    saved = JSON.parse(localStorage.getItem("ui")) || {}
  } catch {}
  // run options for each way of starting a run (the schedule keeps its own on the server). max_new 0 = no limit
  const base = { max_new: saved.maxNew ?? 50, summarize: saved.autoSum ?? true, push: saved.push ?? true, email: false }
  let opts = $state({ urls: { ...base, ...saved.opts?.urls }, channels: { ...base, ...saved.opts?.channels }, videos: { push: base.push, email: false, ...saved.opts?.videos } })
  // list order: "newest", or grouped by "day" fetched, or by day then "channel"
  let sortBy = $state(["newest", "day", "channel"].includes(saved.sortBy) ? saved.sortBy : "channel")
  // kinds of video left out of the list. old: too old when a channel run found it, so it has no transcript
  let hide = $state({ old: false, irrelevant: false, ...saved.hide })
  const isOld = (v) => v.status === "old", isIrrelevant = (v) => v.relevant === 0
  const isHidden = (v) => (hide.old && isOld(v)) || (hide.irrelevant && isIrrelevant(v))
  const grouped = $derived(sortBy !== "newest")
  const byChannel = $derived(sortBy === "channel")
  // videos on a page, or fetch days on a page when grouped
  const pageSizes = { videos: [20, 50, 100], days: [7, 14, 30] }
  let perPage = $state(Object.fromEntries(Object.entries(pageSizes).map(([k, sizes]) => [k, sizes.includes(saved.perPage?.[k]) ? saved.perPage[k] : sizes[0]])))
  let expanded = $state(saved.expanded ?? {}) // video group key -> true when unfolded
  let dismissed = $state(saved.dismissed ?? "") // problem message closed by the user; a new one shows again
  let tab = $state(["videos", "channels", "log"].includes(saved.tab) ? saved.tab : saved.tab === "urls" ? "videos" : "channels") // open tab at the top. "urls": the old Add videos tab
  let seenLog = $state(saved.seenLog ?? 0) // newest log line when the Log tab was last open
  $effect(() => {
    try {
      localStorage.setItem("ui", JSON.stringify({ opts, sortBy, hide, perPage, expanded, tab, seenLog, dismissed }))
    } catch {}
  })

  // --- state ---
  let urlText = $state("") // URLs pasted for a manual fetch, kept when the popup closes
  let showAdd = $state(false) // the Add videos popup
  let has = $state({ ai: true, github: true, email: true }) // which keys the server has; turning on a feature without one says what it needs
  let lastFetch = $state(null) // the last channel run: {name: "run_ok" or "run_failed", time}, null if never
  let problem = $state("") // something went wrong while nobody was looking, e.g. the last run failed
  let running = $state(false) // is a job running on the server
  let job = $state("") // which job this page started: "urls", "channels" or "summarize"
  let checking = $state(false) // is the running job checking newly added channels
  let started = $state(0) // when the running job started (ms, from the server)
  let now = $state(Date.now()) // updated each poll, for the elapsed time
  let busy = $state("") // button waiting for the server, e.g. "copy"
  let copied = $state("") // button that just copied, shows "Copied ✓" for 2s
  let log = $state([]) // job log lines
  let q = $state("") // search box
  let videos = $state([]) // stored videos (no text)
  let open = $state(null) // video being viewed, with text
  let viewMode = $state("filtered") // viewer: summary, filtered or full text
  let selected = $state([]) // ids ticked for copying together
  let wantedPage = $state(1) // page of the video list last asked for
  let videoList = $state() // the video <ul>, back to its top when the page changes
  let channels = $state([]) // saved channels for "Fetch channels"
  let settings = $state(null) // which keys are set (never the keys), loaded when the Settings popup opens
  let showSettings = $state(false)
  let editing = $state("") // what is being changed in Settings: "ai", "github", "email" or "prompt"
  let prompt = $state(null) // summary prompt: { text, own }
  let promptText = $state("") // the prompt being edited
  let aiService = $state("gemini"), aiKey = $state(""), aiModels = $state("") // AI service being set up in Settings
  const chosen = $derived(settings?.services.find((s) => s.id === aiService))
  let githubKey = $state(""), githubRepo = $state("") // typed in Settings, cleared once saved
  let mailAddress = $state(""), mailPassword = $state("")
  let schedule = $state(null) // schedule settings, kept on the server
  const timezones = [...new Set(["Australia/Melbourne", "Asia/Seoul", ...Intl.supportedValuesOf("timeZone")])]
  let chText = $state("") // channel links to add
  let chFilter = $state("") // text typed in the Channels filter

  const listed = $derived(videos.filter((v) => !isHidden(v)))

  // fetched_at is UTC "2026-11-16 08:15:59" -> local date "2026-11-16"
  const fetchDay = (v) => new Date(v.fetched_at.replace(" ", "T") + "Z").toLocaleDateString("sv")
  const byDate = (a, b) => b.upload_date.localeCompare(a.upload_date)
  // newest fetched_at per day|channel group, so groups show in fetch order
  const groupLatest = $derived.by(() => {
    const latest = {}
    for (const v of listed) {
      const k = fetchDay(v) + "|" + v.channel
      if (!(latest[k] > v.fetched_at)) latest[k] = v.fetched_at
    }
    return latest
  })
  const sorters = {
    newest: byDate,
    // newest fetch day first; within it, channel groups by their newest fetch, then newest fetch first
    fetched: (a, b) => {
      const ka = fetchDay(a) + "|" + a.channel, kb = fetchDay(b) + "|" + b.channel
      return (
        fetchDay(b).localeCompare(fetchDay(a)) ||
        (!byChannel && b.fetched_at.localeCompare(a.fetched_at)) ||
        groupLatest[kb].localeCompare(groupLatest[ka]) ||
        ka.localeCompare(kb) ||
        b.fetched_at.localeCompare(a.fetched_at)
      )
    },
  }
  const sorted = $derived([...listed].sort(grouped ? sorters.fetched : sorters.newest))
  const days = $derived([...new Set(sorted.map(fetchDay))]) // newest first when grouped
  const unit = $derived(grouped ? "days" : "videos") // what pages count
  const total = $derived(grouped ? days.length : sorted.length)
  const page = $derived(Math.min(wantedPage, Math.max(1, Math.ceil(total / perPage[unit])))) // the last page if the list got shorter
  const from = $derived((page - 1) * perPage[unit])
  const to = $derived(Math.min(from + perPage[unit], total))
  // videos on this page
  const visible = $derived.by(() => {
    if (!grouped) return sorted.slice(from, to)
    const pageDays = days.slice(from, to)
    return sorted.filter((v) => pageDays.includes(fetchDay(v)))
  })
  const offPage = $derived(selected.filter((id) => !visible.some((v) => v.id === id)).length) // ticked, but not on this page
  function goToPage(n) {
    wantedPage = n
    if (videoList) videoList.scrollTop = 0
  }
  // "Recently fetched" groups: day, and day|channel. Folded until clicked.
  const toggle = (key) => (expanded[key] = !expanded[key])
  const chKey = (v) => fetchDay(v) + "|" + v.channel
  // ids in a group; key is a day ("2026-11-16") or a day|channel
  const groupIds = (key) =>
    listed.filter((v) => fetchDay(v) === key || chKey(v) === key).map((v) => v.id)
  function tickGroup(key, on) {
    const ids = groupIds(key)
    selected = on ? [...new Set([...selected, ...ids])] : selected.filter((id) => !ids.includes(id))
  }
  const counts = $derived.by(() => {
    const c = {}
    for (const v of listed) for (const k of [fetchDay(v), chKey(v)]) c[k] = (c[k] || 0) + 1
    return c
  })

  // export URL: the ticked videos, or everything listed if none ticked ("old" ones have no text to leave out)
  const exportUrl = $derived(
    "/api/export?" +
      (selected.length
        ? `ids=${selected.join(",")}`
        : `q=${encodeURIComponent(q)}${hide.irrelevant ? "&irrelevant=false" : ""}`),
  )

  const viewText = $derived(
    open ? { summary: open.summary, filtered: open.filtered_text, full: open.full_text }[viewMode] : "",
  )

  // --- messages: small popups that go by themselves ---
  let messages = $state() // the element they show in
  const fail = (r, text = "Something went wrong") => toast.error(typeof r.detail === "string" ? r.detail : text)
  const missing = { ai: "Summaries need an AI key", github: "Sending to GitHub needs a token", email: "Emails need Gmail" }
  // is this set up? If not, say so, with a way to Settings
  function ready(key) {
    if (has[key]) return true
    if (toast.getActiveToasts().some((t) => t.id === key)) return // already showing
    toast.warning(missing[key], { id: key, duration: 4000, action: { label: "Add in Settings", onClick: () => ((showAdd = false), openSettings()) } })
  }
  // a problem stays until it is closed or fixed
  $effect(() => {
    const text = problem
    if (!text || text === dismissed) toast.dismiss("problem")
    else toast.warning(text, { id: "problem", duration: Infinity, closeButton: true, onDismiss: () => problem === text && (dismissed = text) })
  })

  // "rates | worsening | not given | Bloomberg" -> "rates · worsening · Bloomberg"
  const readable = (item) => item.split(" | ").filter((part) => part.trim() && part.trim().toLowerCase() !== "not given").join(" · ") || item
  // a free-form answer (Markdown) -> HTML. Only formatting gets through: no links, images, styles or scripts
  const formatted = (text) => DOMPurify.sanitize(marked.parse(text, { breaks: true }), {
    ALLOWED_TAGS: ["h1", "h2", "h3", "h4", "h5", "h6", "p", "br", "hr", "strong", "em", "del", "ul", "ol", "li", "blockquote", "code", "pre", "table", "thead", "tbody", "tr", "th", "td"],
    ALLOWED_ATTR: [], ALLOW_DATA_ATTR: false, ALLOW_ARIA_ATTR: false,
  })

  const getJson = async (url) => (await fetch(url, { headers: { "X-From": "page" } })).json()

  async function loadVideos() {
    videos = await getJson(`/api/videos?q=${encodeURIComponent(q)}`)
    untickHidden()
  }

  // a hidden video never stays ticked, so Delete and Copy can't touch it
  function untickHidden() {
    const ids = videos.filter(isHidden).map((v) => v.id)
    selected = selected.filter((id) => !ids.includes(id))
  }

  // Job status and the saved log: every second while a job runs, every 30 s otherwise
  // (so a scheduled run shows up without reloading)
  let pollTimer
  async function poll() {
    clearTimeout(pollTimer)
    const [s, lines] = await Promise.all([getJson("/api/status"), getJson("/api/log?limit=300")])
    if (lines.at(-1)?.id !== log.at(-1)?.id) { // something happened: refresh the list and the next run time
      loadVideos()
      loadSchedule()
      if (s.checking) loadChannels() // show each result as it comes
    }
    now = Date.now()
    started = s.started * 1000
    if (!s.running) job = ""
    if (running && !s.running) loadChannels() // a run just ended: new counts
    running = s.running
    checking = s.running && s.checking
    has = s.has
    problem = s.problem
    lastFetch = s.last_fetch
    log = lines
    pollTimer = setTimeout(poll, running ? 1000 : 30000)
  }

  async function clearLog() {
    if (!confirm("Clear the whole log?")) return
    await fetch("/api/log", { method: "DELETE", headers: { "X-From": "page" } })
    poll()
  }

  async function summarize() {
    if (!ready("ai")) return
    const res = await fetch("/api/summarize", {
      method: "POST",
      headers: { "X-From": "Summarise", "Content-Type": "application/json" },
      body: JSON.stringify({ ids: selected, push: opts.videos.push, email: opts.videos.email }),
    })
    if (!res.ok) return fail(await res.json().catch(() => ({})))
    job = "summarize"
    poll()
  }

  async function stopFetch() {
    await fetch("/api/stop", { method: "POST", headers: { "X-From": "Stop" } })
  }

  // fetch the pasted URLs, or (channels=true) the enabled channels
  async function startFetch(channels = false) {
    const res = await fetch(channels ? "/api/fetch-channels" : "/api/fetch", {
      method: "POST",
      headers: { "X-From": channels ? "Fetch channels" : "Fetch pasted links", "Content-Type": "application/json" },
      body: JSON.stringify({ text: urlText, ...(channels ? opts.channels : opts.urls) }),
    })
    if (!res.ok) return fail(await res.json().catch(() => ({})))
    job = channels ? "channels" : "urls"
    poll()
  }

  // from: the button, for the server's log, which also tells the page apart from other programs
  const sendJson = (url, method, body, from = "page") =>
    fetch(url, { method, headers: { "X-From": from, "Content-Type": "application/json" }, body: JSON.stringify(body) })

  async function loadChannels() {
    await saving
    const list = await getJson("/api/channels")
    if (dragging) return // would drop the row being dragged
    channels = list.map((c) => ({ ...c, id: c.url })) // the drag library needs an id
    order = channels.map((c) => c.url)
  }

  async function openSettings() {
    ;[settings, prompt] = await Promise.all([getJson("/api/settings"), getJson("/api/prompt")])
    resetForm()
    showSettings = true
  }

  // boxes back to what is saved; never keeps a typed key
  function resetForm() {
    aiKey = githubKey = mailPassword = editing = ""
    aiService = settings.service
    aiModels = settings.services.find((s) => s.id === aiService).models
    githubRepo = settings.repo
    mailAddress = settings.address
  }

  function closeSettings() {
    showSettings = false
    resetForm()
  }

  // save (body given) or remove a key; service: "github", "email", "ai" (save) or the AI service's id (remove)
  async function changeKey(service, body) {
    if (!body && !confirm("Remove this key from the app?")) return
    busy = service
    const res = await sendJson(`/api/settings/${service}`, body ? "PUT" : "DELETE", body, "Settings")
    const r = await res.json().catch(() => ({}))
    busy = ""
    if (res.ok) {
      settings = await getJson("/api/settings")
      resetForm()
      poll() // switches the features that need the key on or off
    }
    if (res.ok) toast.success(r.msg)
    else fail(r)
  }

  async function testEmail() {
    busy = "testEmail"
    const res = await sendJson("/api/settings/email/test", "POST")
    const r = await res.json().catch(() => ({}))
    busy = ""
    if (res.ok) toast.success(r.msg)
    else fail(r)
  }

  // save the summary prompt; "" goes back to the default
  async function savePrompt(text) {
    if (!text && !confirm("Go back to the default prompt? Yours will be deleted.")) return
    const res = await sendJson("/api/prompt", "PUT", { text })
    const r = await res.json().catch(() => ({}))
    if (res.ok) {
      prompt = r
      editing = ""
      toast.success("Saved. Used from the next summary.")
    } else fail(r, "Not saved. The prompt is too long.")
  }

  async function loadSchedule() {
    schedule = await getJson("/api/schedule")
  }

  async function updateSchedule(fields) {
    const res = await sendJson("/api/schedule", "PATCH", fields)
    if (!res.ok) fail(await res.json().catch(() => ({})), "Couldn't save the schedule")
    loadSchedule()
  }

  async function addChannels() {
    const r = await (await sendJson("/api/channels", "POST", { text: chText }, "Add channels")).json()
    const result = `Added ${r.added} · already listed ${r.existing}`
    if (r.rejected.length) toast.warning(result, { description: `Not a channel: ${r.rejected.join(", ")}` })
    else toast.success(result)
    if (!r.rejected.length) chText = ""
    chFilter = "" // so the new ones show
    loadChannels()
    poll() // shows the check of the new ones
  }

  async function updateChannel(url, fields) {
    await sendJson("/api/channels", "PATCH", { url, ...fields })
    loadChannels()
  }

  async function toggleAllChannels(on) {
    for (const c of chShown.filter((c) => !!c.enabled !== on)) await sendJson("/api/channels", "PATCH", { url: c.url, enabled: on })
    loadChannels()
  }

  let dragging = false
  let order = [] // channel links in the order the server has them
  let saving = Promise.resolve() // moves are sent one at a time, so they can't arrive out of order

  // after a drag or menu move: tell the server how many places this channel moved
  function saveMove(url) {
    const now = channels.map((c) => c.url)
    const move = now.indexOf(url) - order.indexOf(url)
    order = now
    if (move) saving = saving.then(() => sendJson("/api/channels", "PATCH", { url, move })).catch(() => {})
  }

  function moveToEnd(c, top) {
    const rest = channels.filter((x) => x.url !== c.url)
    channels = top ? [c, ...rest] : [...rest, c]
    saveMove(c.url)
  }

  async function removeChannel(c) {
    if (!confirm(`Remove ${c.name || c.url}?`)) return
    await fetch(`/api/channels?url=${encodeURIComponent(c.url)}`, { method: "DELETE", headers: { "X-From": "page" } })
    loadChannels()
  }

  async function removeSelected() {
    const picked = chShown.filter((c) => c.enabled)
    const what = picked.length > 5 ? `${picked.length} channels` : picked.map((c) => c.name || c.url.split("/")[3]).join(", ")
    if (!confirm(`Remove ${what}? Saved videos and summaries stay.`)) return
    for (const c of picked) await fetch(`/api/channels?url=${encodeURIComponent(c.url)}`, { method: "DELETE", headers: { "X-From": "page" } })
    loadChannels()
  }

  async function view(id) {
    open = await getJson(`/api/videos/${id}`)
    viewMode = open.summary ? "summary" : "filtered"
  }

  // open a popup; a click outside it closes it. The press must start outside too, so selecting text past the edge doesn't close it
  function showModal(dialog) {
    const outside = (e) => {
      const b = dialog.getBoundingClientRect()
      return e.target === dialog && (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom)
    }
    let pressed = false
    dialog.addEventListener("pointerdown", (e) => (pressed = outside(e)))
    dialog.addEventListener("click", (e) => pressed && outside(e) && dialog.close())
    dialog.showModal()
    // a popup covers and blocks the page, so messages move into it. Moved, not made again, or old ones would pop up again
    const home = messages.parentElement
    dialog.prepend(messages)
    return { destroy: () => home.append(messages) }
  }

  async function copy(text, key) {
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
    copied = key
    setTimeout(() => (copied = ""), 2000)
  }

  async function copyAll(key, extra = "") {
    busy = key
    const text = await (await fetch(exportUrl + extra)).text()
    busy = ""
    if (!text) return toast.warning("Nothing to copy (no summaries yet?)")
    copy(text, key)
  }

  const logTime = (l) => new Date(l.time * 1000).toLocaleString("sv")
  const logIcons = { info: "•", ok: "✓", warn: "⚠", error: "✗" }
  // one log line as text: a divider for each job's title, else "time icon message"
  const logLine = (l) =>
    l.level === "job"
      ? `── ${l.msg} · ${new Date(l.time * 1000).toLocaleString("en-AU", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} ──`
      : `${logTime(l)}  ${logIcons[l.level] || "•"} ${l.msg}`
  let logBox = $state() // the log <pre>, scrolled to the newest line when one arrives
  const lastLogId = $derived(log.at(-1)?.id)
  $effect(() => {
    if (tab !== "log" || !lastLogId) return
    seenLog = lastLogId
    if (logBox) logBox.scrollTop = logBox.scrollHeight
  })
  // the last job had an error, and the Log tab hasn't been open since
  const newError = $derived(!running && log.slice(log.findLastIndex((l) => l.level === "job") + 1).some((l) => l.level === "error" && l.id > seenLog))

  // unix time -> "today, 12:00 pm", "yesterday, 12:00 pm" or "Tue 29 Dec, 12:00 pm", in this browser's time zone
  function whenText(time) {
    const d = new Date(time * 1000), yesterday = new Date(now)
    yesterday.setDate(yesterday.getDate() - 1)
    const day = d.toDateString() === new Date(now).toDateString() ? "today"
      : d.toDateString() === yesterday.toDateString() ? "yesterday"
      : d.toLocaleDateString("en-AU", { weekday: "short", day: "numeric", month: "short" })
    return `${day}, ${d.toLocaleTimeString("en-AU", { hour: "numeric", minute: "2-digit" })}`
  }

  // unix time -> "Tomorrow 10:00 am", in the given time zone
  function dayTime(at, timeZone) {
    const day = new Date(at * 1000), date = (d) => Date.parse(new Date(d).toLocaleDateString("sv", { timeZone })), days = Math.round((date(day) - date(Date.now())) / 864e5)
    const name = { "-1": "Yesterday", 0: "Today", 1: "Tomorrow" }[days] ?? day.toLocaleDateString("en-AU", { timeZone, ...(Math.abs(days) < 7 ? { weekday: "short" } : { day: "numeric", month: "short" }) })
    return `${name} ${day.toLocaleTimeString("en-AU", { timeZone, hour: "numeric", minute: "2-digit", hour12: true })}`
  }

  // "2026-12-29" -> "29 Dec", with the year if it isn't this year
  const shortDate = (d) =>
    d ? new Date(d).toLocaleDateString("en-AU", { day: "numeric", month: "short", year: d.startsWith(new Date().getFullYear()) ? undefined : "numeric", timeZone: "UTC" }) : ""

  // channels matching the filter, by name or link. Select all and the bin only touch these
  const chFind = $derived(chFilter.trim().toLowerCase())
  const chShown = $derived(chFind ? channels.filter((c) => `${c.name} ${c.url}`.toLowerCase().includes(chFind)) : channels)
  const chShownOn = $derived(chShown.filter((c) => c.enabled).length)

  const elapsed = $derived.by(() => {
    const sec = Math.max(0, Math.round((now - started) / 1000))
    return sec < 60 ? `${sec}s` : `${Math.floor(sec / 60)}m ${sec % 60}s`
  })

  function toggleAll(on) {
    const ids = visible.map((v) => v.id) // this page only; ticks on other pages stay
    selected = on ? [...new Set([...selected, ...ids])] : selected.filter((id) => !ids.includes(id))
  }

  async function deleteVideos(ids) {
    if (!confirm(`Delete ${ids.length} video(s)? They will be fetched again next run.`)) return
    await fetch(`/api/videos?ids=${ids.join(",")}`, { method: "DELETE", headers: { "X-From": "page" } })
    if (open && ids.includes(open.id)) open = null
    selected = selected.filter((id) => !ids.includes(id))
    loadVideos()
    loadChannels()
  }

  // reusable Tailwind class strings
  // colours are named in app.css: primary = actions, on or picked; destructive = delete or stop
  const link = "text-primary underline-offset-4 hover:underline"
  const tabBtn = "px-1 sm:px-3 data-active:text-primary!" // !: also while hovered
  const muted = "text-muted-foreground"
  const box = "whitespace-pre-wrap rounded-lg bg-muted p-3 text-sm overflow-auto"
  // formatted text from a free-form answer
  const prose = "space-y-3 [&_:is(h1,h2,h3,h4,h5,h6)]:font-semibold [&_h1]:text-base [&_h2]:text-base [&_ul]:list-disc [&_ol]:list-decimal [&_:is(ul,ol)]:space-y-1 [&_:is(ul,ol)]:pl-5 [&_blockquote]:border-l-2 [&_blockquote]:pl-3 [&_pre]:overflow-auto [&_:is(th,td)]:border [&_:is(th,td)]:px-2 [&_:is(th,td)]:py-1 [&_th]:text-left"
  const card = "flex flex-col gap-3 rounded-xl border bg-card p-3 sm:p-4" // the panels, and the box in Settings
  const tabBox = card + " min-h-0" // fills the rest of the screen, so every tab is the same height. Lists scroll inside
  // Channels table. Phone: handle, number, tick, name, latest, menu. Wider: also relevant
  const chRow = "grid items-center gap-x-2 px-2 grid-cols-[1.75rem_1.25rem_1rem_minmax(0,1fr)_5.5rem_1.75rem] sm:grid-cols-[1.75rem_1.25rem_1rem_minmax(0,1fr)_5.5rem_4.5rem_1.75rem]"
  const chHead = `h-auto p-0 font-normal ${muted}`
  const chNum = `p-0 text-right tabular-nums ${muted}`
  const runBtn = "w-full sm:w-auto" // full width on a phone
  const check = "inline-flex items-center gap-2 text-sm whitespace-nowrap" // tick box with its label
  const logColors = {
    job: "mt-3 font-semibold text-primary first:mt-0",
    info: "",
    ok: "text-success",
    warn: "text-warning",
    error: "font-medium text-destructive",
  }

  poll() // on page load: show a running job if any, and the log
  loadVideos()
  loadChannels()
  loadSchedule()
</script>

{#snippet spinner()}
  <span class="inline-block size-3 animate-spin rounded-full border-2 border-current border-t-transparent"></span>
{/snippet}

<!-- bottom of the Channels tab and the Add videos popup: options for that kind of run only. o: the values, set: saves changed ones. Ones that can't work show as off,
     but your choice is kept for when they can. Turning on one that needs a key says so -->
{#snippet runOptions(o, set, runButton, note = "")}
  <div class="flex shrink-0 flex-wrap items-center justify-end gap-x-3 gap-y-2 border-t pt-3 sm:gap-x-4">
    {#if note}<span class="w-full sm:mr-auto sm:w-auto {muted}">{note}</span>{/if}
    <label class={check} title="Most new videos per run. 0 = no limit">Max new
      <Input type="number" min="0" class="w-14 sm:w-16" value={o.max_new}
        onchange={(e) => (e.target.value ? set({ max_new: Math.max(0, Math.round(+e.target.value)) }) : (e.target.value = o.max_new))} /></label>
    <label class={check}><Checkbox bind:checked={() => !!o.summarize && has.ai, (on) => (!on || ready("ai")) && set({ summarize: on })} />Summarize</label>
    {@render sendOptions(o, set, !!o.summarize)}
    <!-- on its own line, so the button is in the same place in both -->
    <div class="flex w-full justify-end">{@render runButton()}</div>
  </div>
{/snippet}
{#snippet sendOptions(o, set, summarizing)}
  {@const can = summarizing && has.ai}
  <label class="{check} {can ? '' : 'opacity-50'}"><Checkbox aria-label="Send to GitHub" disabled={!can} bind:checked={() => !!o.push && can && has.github, (on) => (!on || ready("github")) && set({ push: on })} /><span><span class="hidden sm:inline">Send to{" "}</span>GitHub</span></label>
  <label class="{check} {can ? '' : 'opacity-50'}" title="One email with all the new summaries"><Checkbox disabled={!can} bind:checked={() => !!o.email && can && has.email, (on) => (!on || ready("email")) && set({ email: on })} />Email me</label>
{/snippet}

<!-- one row in Settings, like shadcn's Item: title and description on the left, what is set and its button on the right -->
{#snippet settingRow(title, about, status, name, toggle)}
  <div class="flex items-center gap-3">
    <div class="min-w-0 flex-1">
      <h3 class="font-medium">{title}</h3>
      <p class={muted}>{about}</p>
    </div>
    {#if status}
      <span class="shrink-0 {muted}">{status}</span>
      <Button variant="outline" size="sm" aria-label="{editing === name ? 'Cancel' : 'Change'} {title}" onclick={toggle}>{editing === name ? "Cancel" : "Change"}</Button>
    {/if}
  </div>
{/snippet}

<!-- one key in Settings: its row, and the boxes to enter it (hidden behind "Change" once set) -->
{#snippet keyBox(service, title, about, info, fields, body, ready)}
  <form class="space-y-3" onsubmit={(e) => (e.preventDefault(), changeKey(service, body()))}>
    {@render settingRow(title, about, info.set && `${info.name ?? "On"}${info.end ? ` (…${info.end})` : ""}`, service,
      () => { const was = editing; resetForm(); editing = was === service ? "" : service })}
    {#if !info.set || editing === service}
      {@render fields()}
      <div class="flex items-center justify-between">
        <Button type="submit" disabled={!ready || busy === service}>{#if busy === service}{@render spinner()} Checking…{:else}Save{/if}</Button>
        {#if (service === "ai" ? chosen : info).saved}
          <Button variant="destructive" onclick={() => changeKey(service === "ai" ? aiService : service)}>Remove key</Button>
        {/if}
      </div>
    {:else if service === "email"}
      <Button variant="outline" size="sm" disabled={busy === "testEmail"} onclick={testEmail}>{#if busy === "testEmail"}{@render spinner()} Sending…{:else}Send test email{/if}</Button>
    {/if}
  </form>
{/snippet}

{#snippet aiFields()}
  {#if !chosen.set}
    <p class={muted}>Not sure which to pick? Gemini has a free plan.</p>
  {/if}
  <!-- a typed key is cleared when the service changes, so it can't be sent to the wrong one -->
  <NativeSelect class="w-full" aria-label="AI service" bind:value={aiService} onchange={() => ((aiKey = ""), (aiModels = chosen.models))}>
    {#each settings.services as s}<option value={s.id}>{s.name}{s.set ? " ✓" : ""}</option>{/each}
  </NativeSelect>
  <div class="flex items-center gap-3">
    <Input type="password" autocomplete="off" class="flex-1" aria-label="AI key" placeholder={chosen.set ? "Key saved. Paste a new one to replace it" : `Paste your ${chosen.name} key`} bind:value={aiKey} />
    <a class={link} href={chosen.get_key} target="_blank" rel="noreferrer">Get a key</a>
  </div>
  <label class="flex items-center gap-3">Model <Input class="flex-1" autocapitalize="off" bind:value={aiModels} /></label>
  <p class={muted}>Add a backup model after a comma. Saving runs a tiny test on each.</p>
{/snippet}
{#snippet promptBox()}
  <div class="space-y-3">
    {@render settingRow("Summary prompt", "What the AI looks for in each video.", prompt.own ? "Yours" : "Default", "prompt",
      () => ((promptText = prompt.text), (editing = editing === "prompt" ? "" : "prompt")))}
    {#if editing === "prompt"}
      <p class={muted}>
        Each line under "Fields:" becomes a section. Without "Fields:", the AI's answer is shown as written.
        A "relevant" field decides what gets sent. Without it, everything is.
      </p>
      <Textarea class="h-80" aria-label="Summary prompt" maxlength="10000" bind:value={promptText} />
      <div class="flex items-center justify-between">
        <Button disabled={!promptText.trim() || promptText.trim() === prompt.text} onclick={() => savePrompt(promptText)}>Save</Button>
        {#if prompt.own}
          <Button variant="destructive" onclick={() => savePrompt("")}>Reset to default</Button>
        {/if}
      </div>
    {/if}
  </div>
{/snippet}
{#snippet githubFields()}
  <p class={muted}>An AI assistant can then read your summaries there. A private repo also gets a daily backup.</p>
  <ol class="list-decimal space-y-1 pl-5">
    <li><a class={link} href="https://github.com/new?name=yt-summaries&visibility=private" target="_blank" rel="noreferrer">Create a private repo</a>.</li>
    <li>
      <a class={link} href="https://github.com/settings/personal-access-tokens/new?name=YT+Transcripts&contents=write&expires_in=366" target="_blank" rel="noreferrer">Create a token</a>.
      Choose <b>Only select repositories</b>, pick that repo, then <b>Generate token</b>.
    </li>
    <li>Paste both here and save. This adds a small test file to the repo.</li>
  </ol>
  <Input aria-label="GitHub repo" placeholder="Repo name or link, e.g. you/yt-summaries" autocapitalize="off" bind:value={githubRepo} />
  <Input type="password" autocomplete="off" aria-label="GitHub token" placeholder="Paste your GitHub token" bind:value={githubKey} />
  <p class={muted}>The token lasts up to a year.</p>
{/snippet}
{#snippet emailFields()}
  <ol class="list-decimal space-y-1 pl-5">
    <li><a class={link} href="https://myaccount.google.com/signinoptions/two-step-verification" target="_blank" rel="noreferrer">Turn on 2-Step Verification</a>.</li>
    <li><a class={link} href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">Make an app password</a> and paste it here.</li>
  </ol>
  <Input type="email" autocomplete="off" aria-label="Gmail address" placeholder="Gmail address" bind:value={mailAddress} />
  <Input type="password" autocomplete="off" aria-label="App password" placeholder="App password (16 letters)" bind:value={mailPassword} />
{/snippet}

<!-- exactly as tall as the screen: the open tab takes what's left. min-h: a very low window scrolls instead -->
<main class="mx-auto flex h-dvh min-h-140 max-w-4xl flex-col gap-4 p-4 font-sans">
  <div class="flex items-center justify-between">
    <h1 class="text-xl font-bold">YT Transcripts</h1>
    <Button variant="ghost" size="icon" class="size-10 {muted}" title="Settings" aria-label="Settings" onclick={openSettings}><SettingsIcon class="size-5" /></Button>
  </div>

  <section class="flex min-h-0 flex-1 flex-col gap-3">
    <Tabs.Root class="min-h-0 flex-1" bind:value={tab}>
      <div class="flex flex-wrap items-center justify-between gap-2">
      <Tabs.List>
        <!-- the main tab: an icon, and bold bright text even when another tab is open -->
        <Tabs.Trigger value="videos" class="{tabBtn} font-bold not-data-active:text-foreground!"><ListVideo />Videos</Tabs.Trigger>
        <Tabs.Trigger value="channels" class={tabBtn}>Channels</Tabs.Trigger>
      </Tabs.List>
      <!-- apart from the rest: it's about the app, not your videos. Stop is here so it can be reached from every tab -->
      <div class="ml-auto flex items-center gap-2">
        {#if running}<Button variant="destructive" size="sm" onclick={stopFetch}>{@render spinner()} Stop</Button>{/if}
        <Tabs.List>
          <Tabs.Trigger value="log" class={tabBtn}>
            Log
            {#if running}<span class="size-1.5 animate-pulse rounded-full bg-primary" title="Working"></span>
            {:else if newError}<span class="size-1.5 rounded-full bg-destructive" title="Something went wrong"></span>{/if}
          </Tabs.Trigger>
        </Tabs.List>
      </div>
      </div>

      <Tabs.Content value="videos" class={tabBox}>
        <!-- find or add videos. Order and what to hide share one menu, like Todoist's Display -->
        <div class="flex shrink-0 gap-2">
          <Input class="flex-1" placeholder="Search videos" bind:value={q} oninput={() => ((wantedPage = 1), loadVideos())} />
          <DropdownMenu.Root>
            <DropdownMenu.Trigger>
              {#snippet child({ props })}
                <Button {...props} variant="outline" aria-label="Display">
                  <SlidersHorizontal /><span class="hidden sm:inline">Display</span>
                  {#if hide.old || hide.irrelevant}<span class="size-1.5 rounded-full bg-primary" title="Some videos are hidden"></span>{/if}
                </Button>
              {/snippet}
            </DropdownMenu.Trigger>
            <DropdownMenu.Content align="end" class="w-52">
              <DropdownMenu.Label>Order</DropdownMenu.Label>
              <DropdownMenu.RadioGroup bind:value={() => sortBy, (by) => ((sortBy = by), (wantedPage = 1))}>
                <DropdownMenu.RadioItem value="newest">Newest</DropdownMenu.RadioItem>
                <DropdownMenu.RadioItem value="day">By day fetched</DropdownMenu.RadioItem>
                <DropdownMenu.RadioItem value="channel">By day and channel</DropdownMenu.RadioItem>
              </DropdownMenu.RadioGroup>
              <DropdownMenu.Separator />
              <DropdownMenu.Label>Hide</DropdownMenu.Label>
              {#each [["old", "Old", isOld], ["irrelevant", "Irrelevant", isIrrelevant]] as [kind, name, is] (kind)}
                <DropdownMenu.CheckboxItem bind:checked={() => hide[kind], (on) => ((hide[kind] = on), (wantedPage = 1), untickHidden())}>
                  {name} <span class={muted}>{videos.filter(is).length}</span>
                </DropdownMenu.CheckboxItem>
              {/each}
            </DropdownMenu.Content>
          </DropdownMenu.Root>
          <Button onclick={() => (showAdd = true)}><Plus />Add videos</Button>
        </div>
        <!-- act on the ticked videos; with none ticked, the copy buttons take everything listed -->
        <div class="flex min-h-8 shrink-0 flex-wrap items-center gap-x-4 gap-y-2">
          <label class="{check} {muted}">
            <Checkbox bind:checked={() => visible.length > 0 && visible.every((v) => selected.includes(v.id)), toggleAll} />
            {selected.length ? `${selected.length} selected${offPage ? `, ${offPage} not on this page` : ""}` : `Select all ${visible.length} on this page`}
          </label>
          {#if offPage}<Button variant="ghost" size="sm" onclick={() => (selected = [])}>Clear</Button>{/if}
          {#if selected.length}
            <Button variant="destructive" class="ml-auto sm:order-last sm:ml-0" onclick={() => deleteVideos(selected)}>Delete</Button>
          {/if}
          <div class="flex w-full flex-wrap gap-2 sm:ml-auto sm:w-auto">
            {#if selected.length || job === "summarize"}
              <Button onclick={summarize} disabled={running}
                >{#if job === "summarize"}{@render spinner()} Summarizing…{:else}Summarize{/if}</Button
              >
            {/if}
            {#if selected.length}{@render sendOptions(opts.videos, (v) => Object.assign(opts.videos, v), true)}{/if}
            <Button variant="ghost" onclick={() => copyAll("summaries", "&summaries=true")} disabled={busy === "summaries"}
              >{#if busy === "summaries"}{@render spinner()}{/if}{copied === "summaries" ? "Copied ✓" : "Copy summaries"}</Button
            >
            <Button variant="ghost" onclick={() => copyAll("copy")} disabled={busy === "copy"}
              >{#if busy === "copy"}{@render spinner()}{/if}{copied === "copy" ? "Copied ✓" : "Copy text"}</Button
            >
          </div>
        </div>
        <ul class="min-h-0 flex-1 overflow-auto border-y *:border-b" bind:this={videoList}>
          {#each visible as v, i (v.id)}
            {@const day = fetchDay(v)}
            {@const ch = chKey(v)}
            {@const prev = visible[i - 1]}
            {#if grouped && (!prev || fetchDay(prev) !== day)}
              <li class="flex items-center gap-2 py-2.5">
                <Checkbox bind:checked={() => groupIds(day).every((id) => selected.includes(id)), (on) => tickGroup(day, on)} />
                <button class="flex-1 text-left text-sm font-semibold {muted}" onclick={() => toggle(day)}
                  >{expanded[day] ? "▾" : "▸"} Fetched {day} ({counts[day]})</button
                >
              </li>
            {/if}
            {#if grouped && byChannel && expanded[day] && (!prev || chKey(prev) !== ch)}
              <li class="flex items-center gap-2 py-2.5 pl-5">
                <Checkbox bind:checked={() => groupIds(ch).every((id) => selected.includes(id)), (on) => tickGroup(ch, on)} />
                <button class="flex-1 text-left text-sm font-medium" onclick={() => toggle(ch)}
                  >{expanded[ch] ? "▾" : "▸"} {v.channel || "(unknown channel)"} ({counts[ch]})</button
                >
              </li>
            {/if}
            {#if !grouped || (expanded[day] && (!byChannel || expanded[ch]))}
            <li class="flex items-start gap-2 py-2 {grouped ? (byChannel ? 'pl-10' : 'pl-5') : ''}">
              <Checkbox class="mt-0.5" aria-label="Select {v.title}" bind:checked={() => selected.includes(v.id), (on) => (selected = on ? [...selected, v.id] : selected.filter((id) => id !== v.id))} />
              <div class="min-w-0 flex-1">
                <button
                  class="block text-left text-sm font-medium text-primary hover:underline disabled:text-muted-foreground disabled:no-underline"
                  onclick={() => view(v.id)}
                  disabled={v.status !== "ok"}>{v.title}</button
                >
                <div class="text-xs {muted}">
                  {v.upload_date} · {v.channel}{v.status === "ok" ? "" : ` · ${v.status.replace("_", " ")}`}{v.summarized ? " · ✓ summary" : ""}{v.relevant === 0 ? " · irrelevant" : ""}
                </div>
              </div>
            </li>
            {/if}
          {:else}
            <li class="py-6 text-center text-sm {muted}">{videos.length ? "All hidden. Change it in Display" : "No videos found"}</li>
          {/each}
        </ul>
        {#if total > pageSizes[unit][0]}
          <div class="flex shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 text-sm {muted}">
            {#key unit}
              <NativeSelect aria-label="{unit} per page" bind:value={() => perPage[unit], (n) => { perPage[unit] = n; wantedPage = 1 }}>
                {#each pageSizes[unit] as n (n)}<option value={n}>{n} {unit} per page</option>{/each}
              </NativeSelect>
            {/key}
            <Pagination.Root class="mx-0 w-auto" count={total} perPage={perPage[unit]} bind:page={() => page, goToPage}>
              <Pagination.Content>
                <Pagination.Item><Pagination.Previous class="h-10 min-w-10" /></Pagination.Item>
                <Pagination.Item class="px-2 tabular-nums">{grouped ? "Days " : ""}{from + 1}–{to} of {total}</Pagination.Item>
                <Pagination.Item><Pagination.Next class="h-10 min-w-10" /></Pagination.Item>
              </Pagination.Content>
            </Pagination.Root>
          </div>
        {/if}
      </Tabs.Content>

      <Tabs.Content value="channels" class={tabBox}>
        <Input type="search" class="shrink-0" bind:value={chFilter} placeholder="Filter channels" aria-label="Filter channels"
          onkeydown={(e) => e.key === "Escape" && (chFilter = "")} />
        <div class="min-h-0 flex-1 overflow-auto rounded-lg border *:data-[slot=table-container]:overflow-visible">
          <!-- laid out like Feedly's sources table: tick, name, then facts. Drag the handle on the left, the rest is in the ⋯ menu. Keyboard: Enter on the handle, arrows, Enter.
               tbody and tr are plain tags because dragging can't be attached to a component -->
          <Table.Root class="block">
            <Table.Header class="sticky top-0 z-10 block bg-card">
              <Table.Row class="{chRow} h-9 hover:bg-transparent">
                <Table.Head class={chHead}>
                  {#if chShownOn}
                    <Button variant="ghost" size="icon-sm" class="{muted} hover:text-destructive" title="Remove selected" aria-label="Remove selected" disabled={running} onclick={removeSelected}><Trash /></Button>
                  {/if}
                </Table.Head>
                <Table.Head class={chHead}></Table.Head>
                <Table.Head class={chHead}>
                  <!-- switches every channel shown on or off; a dash when only some are on -->
                  <Checkbox title="Select all" aria-label="Select all" disabled={!chShown.length} bind:checked={() => chShown.length > 0 && chShownOn === chShown.length, toggleAllChannels} bind:indeterminate={() => chShownOn > 0 && chShownOn < chShown.length, () => {}} />
                </Table.Head>
                <Table.Head class="{chHead} pl-1">
                  {chShownOn === chShown.length ? "" : `${chShownOn} of `}{chShown.length} channels
                </Table.Head>
                <Table.Head class="{chHead} text-right" title="Upload date of the newest video found">Latest</Table.Head>
                <Table.Head class="{chHead} hidden text-right sm:block" title="Summaries the AI marked relevant">Relevant</Table.Head>
                <Table.Head class={chHead}></Table.Head>
              </Table.Row>
            </Table.Header>
            <tbody
              class="block"
              aria-label="Channels"
              use:dragHandleZone={{ items: chShown, dragDisabled: !!chFind, flipDurationMs: 150, dropTargetStyle: {}, zoneTabIndex: -1 }}
              onconsider={(e) => ((dragging = true), (channels = e.detail.items))}
              onfinalize={(e) => ((dragging = false), (channels = e.detail.items), saveMove(e.detail.info.id))}
            >
            {#each chShown as c (c.id)}
              <tr class="{chRow} group h-9 border-b bg-card text-sm hover:bg-muted" aria-label={c.name || c.url} animate:flip={{ duration: 150 }}>
                <Table.Cell class="p-0">
                  <!-- hidden while filtering: a place among only some rows means nothing -->
                  <span use:dragHandle class="flex h-9 items-center justify-center {muted} {chFind ? 'invisible' : ''}" title="Drag to reorder. Top channels are fetched first" aria-label="Move {c.name || c.url}">
                    <GripVertical class="size-4 opacity-60" />
                  </span>
                </Table.Cell>
                <!-- place in the full list, also while filtering. -ml-1.5: midway between the handle's dots and the tick -->
                <Table.Cell class="-ml-1.5 p-0 text-center tabular-nums {muted}">{channels.findIndex((x) => x.id === c.id) + 1}</Table.Cell>
                <Table.Cell class="p-0"><Checkbox aria-label="Fetch {c.name || c.url}" bind:checked={() => !!c.enabled, (on) => updateChannel(c.url, { enabled: on })} /></Table.Cell>
                <Table.Cell class="flex items-center gap-2 p-0 pl-1">
                  <a class="min-w-0 truncate hover:underline {c.enabled ? '' : 'opacity-50'}" href={c.url} target="_blank">{c.name || c.url.split("/")[3]}</a>
                  <!-- nothing if it works -->
                  {#if c.status === "failed"}<span class="shrink-0 text-xs text-destructive">✗ {c.note || "Couldn't open it"}</span>
                  {:else if !c.status}<span class="flex shrink-0 items-center gap-1 text-xs {muted}">{#if checking}{@render spinner()} Checking…{:else}Not checked yet{/if}</span>{/if}
                </Table.Cell>
                <Table.Cell class={chNum}>{shortDate(c.latest) || "–"}</Table.Cell>
                <Table.Cell class="{chNum} hidden sm:block">{c.summarised ? `${c.relevant} of ${c.summarised}` : "–"}</Table.Cell>
                <Table.Cell class="p-0">
                <DropdownMenu.Root>
                  <DropdownMenu.Trigger>
                    {#snippet child({ props })}
                      <Button {...props} variant="ghost" size="icon-sm" class="{muted} pointer-fine:opacity-0 pointer-fine:group-hover:opacity-100 pointer-fine:focus-visible:opacity-100 pointer-fine:aria-expanded:opacity-100" aria-label="More"><Ellipsis /></Button>
                    {/snippet}
                  </DropdownMenu.Trigger>
                  <DropdownMenu.Content align="end" class="w-auto">
                    <DropdownMenu.Item disabled={c.id === channels[0]?.id} onSelect={() => moveToEnd(c, true)}>Move to top</DropdownMenu.Item>
                    <DropdownMenu.Item disabled={c.id === channels.at(-1)?.id} onSelect={() => moveToEnd(c, false)}>Move to bottom</DropdownMenu.Item>
                    <DropdownMenu.Item variant="destructive" onSelect={() => removeChannel(c)}>Remove</DropdownMenu.Item>
                  </DropdownMenu.Content>
                </DropdownMenu.Root>
                </Table.Cell>
              </tr>
            {/each}
            </tbody>
          </Table.Root>
          {#if chFind && !chShown.length}<p class="p-3 text-sm {muted}">No matches</p>{/if}
        </div>
        <div class="flex flex-wrap items-start gap-2">
          <Textarea class="max-h-20 min-h-8 flex-1 resize-none py-1" rows="1" bind:value={chText} placeholder="Add channel links / @handles" />
          <Button variant="outline" onclick={addChannels} disabled={!chText.trim()}>Add</Button>
        </div>
        {#snippet fetchChannels()}
          <div class="flex w-full flex-col items-center gap-x-3 gap-y-1 sm:w-auto sm:flex-row">
            {#if lastFetch}<span class="text-xs {muted}">{lastFetch.name === "run_failed" ? "Last fetch had a problem" : "Last fetched"} {whenText(lastFetch.time)}</span>{/if}
            <div class="flex w-full items-center gap-2 sm:w-auto">
              <!-- the schedule: same design as in the job search app, beside the button it presses for you. Seven equal days in one row, and every row ends at the same edges -->
              <Popover.Root onOpenChange={(open) => open && loadSchedule()}>
                <Popover.Trigger>
                  {#snippet child({ props })}<Button {...props} variant="outline" size="icon" aria-label="Fetch schedule" title="Fetch schedule"><CalendarClock /></Button>{/snippet}
                </Popover.Trigger>
                <Popover.Portal>
                  <Popover.Content side="top" align="end" sideOffset={6} collisionPadding={12} class="z-50 max-h-(--bits-popover-content-available-height) w-80 max-w-[calc(100vw-1.5rem)] space-y-2 overflow-auto rounded-xl border bg-popover p-3 font-sans text-sm shadow-lg outline-none">
                    {#if schedule}
                      <div class="flex items-center justify-between gap-3">
                        <p class="text-base font-semibold">{!schedule.enabled ? "The schedule is off" : schedule.next_at ? `Next run ${dayTime(schedule.next_at, schedule.timezone)}` : schedule.days ? "Pick a time" : "Pick at least one day"}</p>
                        <Switch aria-label="Run on a schedule" title={schedule.enabled ? "Turn off" : "Turn on"} bind:checked={() => !!schedule.enabled, (enabled) => updateSchedule({ enabled })} />
                      </div>
                      <div class="grid gap-2">
                        <div class="grid grid-cols-7 gap-1">
                          {#each ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as name, n}
                            {@const on = schedule.days.includes(n)}
                            <Button variant={on ? "default" : "outline"} size="sm" class="w-full min-w-0 px-0 {on ? "bg-clip-border" : "text-muted-foreground hover:bg-transparent dark:hover:bg-transparent"}" title={on ? `Don't run on ${name}` : `Run on ${name}`} aria-pressed={on} onclick={() => updateSchedule({ days: on ? schedule.days.replace(n, "") : schedule.days + n })}>{name}</Button>
                          {/each}
                        </div>
                        <Input type="time" class="w-full" aria-label="Time" value={schedule.times[0] ?? ""} onchange={(e) => e.target.value && updateSchedule({ times: [e.target.value] })} />
                        <select class="h-8 w-full min-w-0 rounded-lg border border-input bg-card px-2 outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50" title="Timezone" aria-label="Timezone" value={schedule.timezone} onchange={(e) => updateSchedule({ timezone: e.target.value })}>
                          {#each timezones as zone}<option value={zone}>{zone.replaceAll("_", " ")}</option>{/each}
                          {#if !timezones.includes(schedule.timezone)}<option value={schedule.timezone}>{schedule.timezone}</option>{/if}
                        </select>
                      </div>
                      <!-- what a scheduled run does: name on the left, control on the right, like the first row -->
                      {@const can = !!schedule.summarize && has.ai}
                      <div class="grid gap-1 border-t pt-2 *:flex *:h-8 *:items-center *:justify-between">
                        <label title="Most new videos per run. 0 = no limit">Max new
                          <Input type="number" min="0" class="w-16" value={schedule.max_new}
                            onchange={(e) => (e.target.value ? updateSchedule({ max_new: Math.max(0, Math.round(+e.target.value)) }) : (e.target.value = schedule.max_new))} /></label>
                        <label>Summarize <Switch bind:checked={() => !!schedule.summarize && has.ai, (on) => (!on || ready("ai")) && updateSchedule({ summarize: on })} /></label>
                        <label>Send to GitHub <Switch disabled={!can} bind:checked={() => !!schedule.push && can && has.github, (on) => (!on || ready("github")) && updateSchedule({ push: on })} /></label>
                        <label title="One email with all the new summaries">Email me <Switch disabled={!can} bind:checked={() => !!schedule.email && can && has.email, (on) => (!on || ready("email")) && updateSchedule({ email: on })} /></label>
                      </div>
                    {/if}
                  </Popover.Content>
                </Popover.Portal>
              </Popover.Root>
              <Button class="flex-1" onclick={() => startFetch(true)} disabled={running}
                >{#if job === "channels"}{@render spinner()} Fetching…{:else}Fetch channels{/if}</Button
              >
            </div>
          </div>
        {/snippet}
        {@render runOptions(opts.channels, (v) => Object.assign(opts.channels, v), fetchChannels, "These apply to this tab only")}
      </Tabs.Content>

      <Tabs.Content value="log" class={tabBox}>
        {#if log.length}
          <div class="flex min-h-7 shrink-0 items-center gap-1 {muted}">
            {#if running}{@render spinner()} Working… {elapsed}{/if}
            <Button variant="ghost" size="icon-sm" class="ml-auto" title="Copy log" onclick={() => copy(log.map(logLine).join("\n"), "log")}
              >{#if copied === "log"}<Check />{:else}<Copy />{/if}</Button
            >
            {#if !running}<Button variant="ghost" size="sm" onclick={clearLog}>Clear</Button>{/if}
          </div>
          <pre class="{box} min-h-0 flex-1" bind:this={logBox}>{#each log as l (l.id)}<div class={logColors[l.level]}>{logLine(l)}</div>{/each}</pre>
        {:else}
          <p class={muted}>Nothing logged yet</p>
        {/if}
      </Tabs.Content>
    </Tabs.Root>
  </section>

  <!-- where messages show; showModal moves it into an open popup. Top: clear of the Fetch buttons -->
  <div class="absolute" bind:this={messages}><Toaster position="top-center" duration={8000} /></div>

  {#if showAdd}
    <dialog
      use:showModal
      onclose={() => (showAdd = false)}
      aria-label="Add videos"
      class="m-auto max-h-[85dvh] w-[calc(100%-2rem)] max-w-xl space-y-4 overflow-auto rounded-xl border bg-background p-4 text-foreground backdrop:bg-black/50"
    >
      <div class="flex items-center justify-between">
        <h2 class="font-semibold">Add videos</h2>
        <Button variant="ghost" size="icon-sm" title="Close" onclick={() => (showAdd = false)}><X /></Button>
      </div>
      <Textarea autofocus class="h-48 resize-none" aria-label="Video links" bind:value={urlText} placeholder="Channel / playlist / video links, any format" />
      {#snippet fetchUrls()}
        <Button class={runBtn} onclick={() => startFetch()} disabled={running || !urlText.trim()}
          >{#if job === "urls"}{@render spinner()} Fetching…{:else}Fetch videos{/if}</Button
        >
      {/snippet}
      {@render runOptions(opts.urls, (v) => Object.assign(opts.urls, v), fetchUrls)}
    </dialog>
  {/if}

  {#if showSettings}
    <dialog
      use:showModal
      onclose={closeSettings}
      aria-label="Settings"
      class="m-auto max-h-[85dvh] w-[calc(100%-2rem)] max-w-xl space-y-4 overflow-auto rounded-xl border bg-background p-4 text-foreground backdrop:bg-black/50"
    >
      <div class="flex items-center justify-between">
        <h2 class="font-semibold">Settings</h2>
        <Button variant="ghost" size="icon-sm" title="Close" onclick={closeSettings}><X /></Button>
      </div>

      <!-- who can open this copy, as it is really set up -->
      <p class="rounded-lg p-3 text-sm {settings.local_only ? 'bg-success/12 text-success' : 'bg-warning/12 text-warning'}">
        {settings.local_only ? "Only this computer can open this app." : "Anyone on your Wi-Fi can open this app and change its keys."}
        Never open it to the internet.
      </p>

      <div class="{card} text-sm *:not-first:border-t *:not-first:pt-3">
        {@render keyBox("ai", "AI for summaries", "Use a key just for this app, with a spending limit.", settings.services.find((s) => s.id === settings.service), aiFields, () => ({ service: aiService, key: aiKey, models: aiModels }), aiKey.trim() || chosen.set)}
        {@render promptBox()}
        {@render keyBox("github", "GitHub upload", "Optional. Use a private repo, or anyone can read your summaries.", settings.github, githubFields, () => ({ key: githubKey, repo: githubRepo }), githubKey.trim() && githubRepo.trim())}
        <!-- Gmail set up the same way as in the job search app; test button as in Uptime Kuma's notification settings -->
        {@render keyBox("email", "Email summaries", "Optional. Sent from your Gmail to itself.", settings.email, emailFields, () => ({ address: mailAddress, password: mailPassword }), mailAddress.trim() && mailPassword.trim())}
      </div>

      <details class="text-sm {muted}">
        <summary class="cursor-pointer">Keys and privacy</summary>
        <ul class="mt-2 list-disc space-y-1 pl-5">
          <li>Keys are saved unencrypted on the computer running this app.</li>
          <li>Each key is only sent to its own service.</li>
          <li>Your AI service gets full transcripts. Some train on them, mostly on free plans.</li>
          <li>Key stolen? Delete it where you made it, then save a new one here.</li>
        </ul>
      </details>
    </dialog>
  {/if}

  {#if open}
    <!-- popup over the page; Esc or a click outside closes it too -->
    <dialog
      use:showModal
      onclose={() => (open = null)}
      aria-label={open.title}
      class="m-auto h-[85dvh] w-[calc(100%-2rem)] max-w-4xl rounded-xl border bg-background p-4 text-foreground backdrop:bg-black/50"
    >
      <div class="flex h-full flex-col gap-3">
        <div class="flex items-start justify-between gap-3">
          <strong>{open.title}</strong>
          <Button variant="ghost" size="icon-sm" title="Close" onclick={() => (open = null)}><X /></Button>
        </div>
        <div class="flex items-center gap-2">
          <NativeSelect aria-label="Show" bind:value={viewMode}>
            <option value="summary" disabled={!open.summary}>Summary</option>
            <option value="filtered">Filtered</option>
            <option value="full">Full text</option>
          </NativeSelect>
          <Button onclick={() => copy(viewText, "view")}>{copied === "view" ? "Copied ✓" : "Copy"}</Button>
          <Button variant="destructive" class="ml-auto" onclick={() => deleteVideos([open.id])}>Delete</Button>
        </div>
        {#if viewMode === "summary"}
          <!-- headings and bullets, like Recall's summaries. Copy still gives the plain text -->
          <div class="min-h-0 flex-1 space-y-4 overflow-auto rounded-lg bg-muted p-4 text-sm leading-relaxed">
            <div class={muted}>
              <p>{open.channel} · {open.upload_date}</p>
              {#if open.reason || !open.relevant}<p>{open.relevant ? "Relevant" : "Irrelevant"}{open.reason ? `: ${open.reason}` : ""}</p>{/if}
            </div>
            {#if open.free}<div class={prose}>{@html formatted(open.free)}</div>{/if}
            {#each open.sections as [label, items]}
              <section>
                <h3 class="font-semibold">{label}</h3>
                {#if items.length === 1}<p>{readable(items[0])}</p>
                {:else}<ul class="list-disc space-y-1 pl-5">{#each items as item}<li>{readable(item)}</li>{/each}</ul>{/if}
              </section>
            {/each}
          </div>
        {:else}
          <pre class="{box} min-h-0 flex-1">{viewText}</pre>
        {/if}
      </div>
    </dialog>
  {/if}
</main>
