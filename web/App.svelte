<script>
  import { flip } from "svelte/animate"
  import { dragHandle, dragHandleZone } from "svelte-dnd-action"
  import * as DropdownMenu from "$lib/ui/dropdown-menu"
  import * as Pagination from "$lib/ui/pagination"
  import * as Table from "$lib/ui/table"
  import * as Tabs from "$lib/ui/tabs"
  import { Button } from "$lib/ui/button"
  import { Checkbox } from "$lib/ui/checkbox"
  import { Input } from "$lib/ui/input"
  import { NativeSelect } from "$lib/ui/native-select"
  import { Switch } from "$lib/ui/switch"
  import { Textarea } from "$lib/ui/textarea"
  import Check from "@lucide/svelte/icons/check"
  import Copy from "@lucide/svelte/icons/copy"
  import Ellipsis from "@lucide/svelte/icons/ellipsis"
  import GripVertical from "@lucide/svelte/icons/grip-vertical"
  import Trash from "@lucide/svelte/icons/trash-2"
  import SettingsIcon from "@lucide/svelte/icons/settings"
  import X from "@lucide/svelte/icons/x"

  // --- UI settings remembered in this browser ---
  let saved = {}
  try {
    saved = JSON.parse(localStorage.getItem("ui")) || {}
  } catch {}
  // run options for each way of starting a run (the schedule keeps its own on the server). max_new 0 = no limit
  const base = { max_new: saved.maxNew ?? 50, summarize: saved.autoSum ?? true, push: saved.push ?? true }
  let opts = $state({ urls: { ...base, ...saved.opts?.urls }, channels: { ...base, ...saved.opts?.channels }, videos: { push: base.push, ...saved.opts?.videos } })
  // list order: "newest", or grouped by "day" fetched, or by day then "channel"
  let sortBy = $state(["newest", "day", "channel"].includes(saved.sortBy) ? saved.sortBy : "channel")
  const grouped = $derived(sortBy !== "newest")
  const byChannel = $derived(sortBy === "channel")
  // videos on a page, or fetch days on a page when grouped
  const pageSizes = { videos: [20, 50, 100], days: [7, 14, 30] }
  let perPage = $state(Object.fromEntries(Object.entries(pageSizes).map(([k, sizes]) => [k, sizes.includes(saved.perPage?.[k]) ? saved.perPage[k] : sizes[0]])))
  let expanded = $state(saved.expanded ?? {}) // video group key -> true when unfolded
  let dismissed = $state(saved.dismissed ?? "") // problem message closed by the user; a new one shows again
  let tab = $state(saved.tab ?? "urls") // open tab at the top: "urls", "channels", "schedule" or "log"
  let seenLog = $state(saved.seenLog ?? 0) // newest log line when the Log tab was last open
  $effect(() => {
    try {
      localStorage.setItem("ui", JSON.stringify({ opts, sortBy, perPage, expanded, tab, seenLog, dismissed }))
    } catch {}
  })

  // --- state ---
  let urlText = $state("") // URLs pasted for a manual fetch
  let has = $state({ ai: true, github: true }) // which keys the server has; features without one are greyed out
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
  let listTop = $state() // the row above the video list, scrolled to when the page changes
  let channels = $state([]) // saved channels for "Fetch my channels"
  let settings = $state(null) // which keys are set (never the keys), loaded when the Settings popup opens
  let showSettings = $state(false)
  let editing = $state("") // what is being changed in Settings: "ai", "github" or "prompt"
  let prompt = $state(null) // summary prompt: { text, own }
  let promptText = $state("") // the prompt being edited
  let aiService = $state("gemini"), aiKey = $state(""), aiModels = $state("") // AI service being set up in Settings
  const chosen = $derived(settings?.services.find((s) => s.id === aiService))
  let githubKey = $state(""), githubRepo = $state("") // typed in Settings, cleared once saved
  let keyMsg = $state({}) // result of the last save or remove: { service, ok, text }
  let newTime = $state("") // time being added to the schedule
  let schedule = $state(null) // schedule settings, kept on the server
  const timezones = [...new Set(["Australia/Melbourne", "Asia/Seoul", ...Intl.supportedValuesOf("timeZone")])]
  let chText = $state("") // channel links to add
  let chFilter = $state("") // text typed in the My channels filter
  let chResult = $state("") // result of the last Add

  // fetched_at is UTC "2026-11-16 08:15:59" -> local date "2026-11-16"
  const fetchDay = (v) => new Date(v.fetched_at.replace(" ", "T") + "Z").toLocaleDateString("sv")
  const byDate = (a, b) => b.upload_date.localeCompare(a.upload_date)
  // newest fetched_at per day|channel group, so groups show in fetch order
  const groupLatest = $derived.by(() => {
    const latest = {}
    for (const v of videos) {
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
  const sorted = $derived([...videos].sort(grouped ? sorters.fetched : sorters.newest))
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
    listTop?.scrollIntoView({ block: "start" })
  }
  // "Recently fetched" groups: day, and day|channel. Folded until clicked.
  const toggle = (key) => (expanded[key] = !expanded[key])
  const chKey = (v) => fetchDay(v) + "|" + v.channel
  // ids in a group; key is a day ("2026-11-16") or a day|channel
  const groupIds = (key) =>
    videos.filter((v) => fetchDay(v) === key || chKey(v) === key).map((v) => v.id)
  function tickGroup(key, on) {
    const ids = groupIds(key)
    selected = on ? [...new Set([...selected, ...ids])] : selected.filter((id) => !ids.includes(id))
  }
  const counts = $derived.by(() => {
    const c = {}
    for (const v of videos) for (const k of [fetchDay(v), chKey(v)]) c[k] = (c[k] || 0) + 1
    return c
  })

  // export URL: the ticked videos, or everything matching the search if none ticked
  const exportUrl = $derived(
    "/api/export?" +
      (selected.length
        ? `ids=${selected.join(",")}`
        : `q=${encodeURIComponent(q)}`),
  )

  const viewText = $derived(
    open ? { summary: open.summary, filtered: open.filtered_text, full: open.full_text }[viewMode] : "",
  )

  const getJson = async (url) => (await fetch(url)).json()

  async function loadVideos() {
    videos = await getJson(`/api/videos?q=${encodeURIComponent(q)}`)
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
    await fetch("/api/log", { method: "DELETE" })
    poll()
  }

  async function summarize() {
    const res = await fetch("/api/summarize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids: selected, push: opts.videos.push }),
    })
    if (!res.ok) return alert((await res.json()).detail)
    job = "summarize"
    poll()
  }

  async function stopFetch() {
    await fetch("/api/stop", { method: "POST" })
  }

  // fetch the pasted URLs, or (channels=true) the enabled channels
  async function startFetch(channels = false) {
    const res = await fetch(channels ? "/api/fetch-channels" : "/api/fetch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: urlText, ...(channels ? opts.channels : opts.urls) }),
    })
    if (!res.ok) return alert((await res.json()).detail)
    job = channels ? "channels" : "urls"
    poll()
  }

  const sendJson = (url, method, body) =>
    fetch(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })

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
    keyMsg = {}
    showSettings = true
  }

  // boxes back to what is saved; never keeps a typed key
  function resetForm() {
    aiKey = githubKey = editing = ""
    aiService = settings.service
    aiModels = settings.services.find((s) => s.id === aiService).models
    githubRepo = settings.repo
  }

  function closeSettings() {
    showSettings = false
    resetForm()
  }

  // save (body given) or remove a key; service: "github", "ai" (save) or the AI service's id (remove)
  async function changeKey(service, body) {
    if (!body && !confirm("Remove this key from the app?")) return
    busy = service
    const res = await sendJson(`/api/settings/${service}`, body ? "PUT" : "DELETE", body)
    const r = await res.json().catch(() => ({}))
    busy = ""
    if (res.ok) {
      settings = await getJson("/api/settings")
      resetForm()
      poll() // switches the features that need the key on or off
    }
    keyMsg = { service: service === "github" ? service : "ai", ok: res.ok, text: r.msg || (typeof r.detail === "string" ? r.detail : "Something went wrong") }
  }

  // save the summary prompt; "" goes back to the default
  async function savePrompt(text) {
    if (!text && !confirm("Go back to the default prompt? Yours will be deleted.")) return
    const res = await sendJson("/api/prompt", "PUT", { text })
    const r = await res.json().catch(() => ({}))
    if (res.ok) {
      prompt = r
      editing = ""
    }
    keyMsg = { service: "prompt", ok: res.ok, text: res.ok ? "Saved. Used from the next summary." : typeof r.detail === "string" ? r.detail : "Not saved. The prompt is too long." }
  }

  async function loadSchedule() {
    schedule = await getJson("/api/schedule")
  }

  async function updateSchedule(fields) {
    const res = await sendJson("/api/schedule", "PATCH", fields)
    if (!res.ok) {
      const { detail } = await res.json().catch(() => ({}))
      alert(typeof detail === "string" ? detail : "Couldn't save the schedule")
    }
    loadSchedule()
  }

  async function addChannels() {
    const r = await (await sendJson("/api/channels", "POST", { text: chText })).json()
    chResult = `Added ${r.added} · already listed ${r.existing}` +
      (r.rejected.length ? ` · not a channel ${r.rejected.length}: ${r.rejected.join(", ")}` : "")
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
    await fetch(`/api/channels?url=${encodeURIComponent(c.url)}`, { method: "DELETE" })
    loadChannels()
  }

  async function removeSelected() {
    const picked = chShown.filter((c) => c.enabled)
    const what = picked.length > 5 ? `${picked.length} channels` : picked.map((c) => c.name || c.url.split("/")[3]).join(", ")
    if (!confirm(`Remove ${what}? Saved videos and summaries stay.`)) return
    for (const c of picked) await fetch(`/api/channels?url=${encodeURIComponent(c.url)}`, { method: "DELETE" })
    loadChannels()
  }

  async function view(id) {
    open = await getJson(`/api/videos/${id}`)
    viewMode = open.summary ? "summary" : "filtered"
  }

  const showModal = (dialog) => dialog.showModal()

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
      if (!ok) return alert("Copy failed. Try again.")
    }
    copied = key
    setTimeout(() => (copied = ""), 2000)
  }

  async function copyAll(key, extra = "") {
    busy = key
    const text = await (await fetch(exportUrl + extra)).text()
    busy = ""
    if (!text) return alert("Nothing to copy (no summaries yet?)")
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
    await fetch(`/api/videos?ids=${ids.join(",")}`, { method: "DELETE" })
    if (open && ids.includes(open.id)) open = null
    selected = selected.filter((id) => !ids.includes(id))
    loadVideos()
    loadChannels()
  }

  // reusable Tailwind class strings
  // colours are named in app.css: primary = actions, on or picked; destructive = delete or stop
  const link = "text-primary underline-offset-4 hover:underline"
  const tabBtn = "px-1 sm:px-3 data-active:text-primary!" // !: also while hovered
  const picked = "border-primary/25 bg-primary/12 text-primary hover:bg-primary/20 hover:text-primary dark:border-primary/25 dark:bg-primary/12 dark:hover:bg-primary/20" // a chosen day or time
  const muted = "text-muted-foreground"
  const box = "whitespace-pre-wrap rounded-lg bg-muted p-3 text-sm overflow-auto"
  const card = "flex flex-col gap-3 rounded-xl border bg-card p-3 sm:p-4" // the panels, and boxes in Settings
  const tabBox = card + " h-110 flex-none md:h-84" // every tab is the same height, so the page doesn't jump
  // My channels table. Phone: handle, number, tick, name, latest, menu. Wider: also relevant
  const chRow = "grid items-center gap-x-2 px-2 grid-cols-[1.75rem_1.25rem_1rem_minmax(0,1fr)_5.5rem_1.75rem] sm:grid-cols-[1.75rem_1.25rem_1rem_minmax(0,1fr)_5.5rem_4.5rem_1.75rem]"
  const chHead = `h-auto p-0 font-normal ${muted}`
  const chNum = `p-0 text-right tabular-nums ${muted}`
  const setRow = "flex flex-auto shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 py-2" // one setting in Schedule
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

<!-- bottom of each Fetch tab: options for that kind of run only. o: the values, set: saves changed ones. Ones that can't work show as off,
     but your choice is kept for when they can -->
{#snippet runOptions(o, set, runButton)}
  <div class="flex shrink-0 flex-wrap items-center justify-end gap-x-3 gap-y-2 border-t pt-3 sm:gap-x-4">
    <span class="w-full sm:mr-auto sm:w-auto {muted}">These apply to this tab only</span>
    <label class={check} title="Most new videos per run. 0 = no limit">Max new
      <Input type="number" min="0" class="w-14 sm:w-16" value={o.max_new}
        onchange={(e) => (e.target.value ? set({ max_new: Math.max(0, Math.round(+e.target.value)) }) : (e.target.value = o.max_new))} /></label>
    <label class={check}><Checkbox disabled={!has.ai} bind:checked={() => !!o.summarize && has.ai, (on) => set({ summarize: on })} />Summarize</label>
    {@render pushOption(o, set, !!o.summarize)}
    {@render runButton?.()}
  </div>
{/snippet}
{#snippet pushOption(o, set, summarizing)}
  {@const can = summarizing && has.ai && has.github}
  <label class="{check} {can ? '' : 'opacity-50'}"><Checkbox aria-label="Send to GitHub" disabled={!can} bind:checked={() => !!o.push && can, (on) => set({ push: on })} /><span><span class="hidden sm:inline">Send to{" "}</span>GitHub</span></label>
{/snippet}

<!-- one key in Settings: its status, the boxes to enter it (hidden behind "Change" once set), the last result, and any extra row (more) -->
{#snippet keyBox(service, title, info, url, fields, body, ready, more)}
  <div class="{card} text-sm">
  <form class="space-y-2" onsubmit={(e) => (e.preventDefault(), changeKey(service, body()))}>
    <div class="flex items-center gap-3">
      <h3 class="flex-1 font-medium">{title}</h3>
      {#if info.set}
        <span class="text-success">✓ {info.name ?? "Set"}{info.end ? ` (…${info.end})` : ""}</span>
        <Button variant="outline" size="sm" onclick={() => { const was = editing; resetForm(); keyMsg = {}; editing = was === service ? "" : service }}>{editing === service ? "Cancel" : "Change"}</Button>
      {:else if url}
        <a class={link} href={url} target="_blank" rel="noreferrer">Get a key</a>
      {/if}
    </div>
    {#if !info.set || editing === service}
      {@render fields()}
      <div class="flex items-center justify-between">
        <Button type="submit" disabled={!ready || busy === service}>{#if busy === service}{@render spinner()} Checking…{:else}Save{/if}</Button>
        {#if (service === "ai" ? chosen : info).saved}
          <Button variant="destructive" onclick={() => changeKey(service === "ai" ? aiService : service)}>Remove key</Button>
        {/if}
      </div>
    {/if}
    {#if keyMsg.service === service}
      <p role="status" class={keyMsg.ok ? "text-success" : "text-destructive"}>{keyMsg.text}</p>
    {/if}
  </form>
  {@render more?.()}
  </div>
{/snippet}

{#snippet aiFields()}
  {#if !chosen.set}
    <p class={muted}>
      A key lets the app use an AI service to write your summaries. Not sure which to choose? Gemini has a free plan.
      Press <b>Get a key</b>, sign in, create a key, then paste it here and save.
    </p>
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
  <p class={muted}>Add a comma and a second model as a backup if the first is busy. Saving makes a tiny test summary with each.</p>
{/snippet}
{#snippet promptBox()}
  <div class="space-y-2 border-t pt-3">
    <div class="flex items-center gap-3">
      <h3 class="flex-1 font-medium">Summary prompt</h3>
      <span class={muted}>{prompt.own ? "Yours" : "Default"}</span>
      <Button variant="outline" size="sm" onclick={() => ((promptText = prompt.text), (keyMsg = {}), (editing = editing === "prompt" ? "" : "prompt"))}>{editing === "prompt" ? "Cancel" : "Change"}</Button>
    </div>
    {#if editing === "prompt"}
      <p class={muted}>
        Tell the AI what you want from each video. Each line under "Fields:" becomes a section of the summary, e.g. <code>- key_points: up to 5 main points</code>.
        Keep the two "relevan…" lines: they decide which summaries go to GitHub.
      </p>
      <Textarea class="h-80" aria-label="Summary prompt" maxlength="10000" bind:value={promptText} />
      <div class="flex items-center justify-between">
        <Button disabled={!promptText.trim() || promptText.trim() === prompt.text} onclick={() => savePrompt(promptText)}>Save</Button>
        {#if prompt.own}
          <Button variant="destructive" onclick={() => savePrompt("")}>Reset to default</Button>
        {/if}
      </div>
    {/if}
    {#if keyMsg.service === "prompt"}
      <p role="status" class={keyMsg.ok ? "text-success" : "text-destructive"}>{keyMsg.text}</p>
    {/if}
  </div>
{/snippet}
{#snippet githubFields()}
  <p class={muted}>
    Mainly so an AI assistant can read your summaries: connect it to this repo, and you don't have to copy and paste them.
    A private repo also gets a daily backup of your summaries, channels, prompt and schedule. Skip this if you only read summaries here.
  </p>
  <ol class="list-decimal space-y-1 pl-5">
    <li><a class={link} href="https://github.com/new?name=yt-summaries&visibility=private" target="_blank" rel="noreferrer">Create a private repo</a> (needs a free GitHub account).</li>
    <li>
      <a class={link} href="https://github.com/settings/personal-access-tokens/new?name=YT+Transcripts&contents=write&expires_in=366" target="_blank" rel="noreferrer">Create a token</a>.
      Choose <b>Only select repositories</b>, pick that repo, then <b>Generate token</b>. The rest is filled in.
    </li>
    <li>Paste both here and save. The app adds a small test file to check it works.</li>
  </ol>
  <Input aria-label="GitHub repo" placeholder="Repo name or link, e.g. you/yt-summaries" autocapitalize="off" bind:value={githubRepo} />
  <Input type="password" autocomplete="off" aria-label="GitHub token" placeholder="Paste your GitHub token" bind:value={githubKey} />
  <p class={muted}>The token lasts up to a year. The app tells you when it stops working.</p>
{/snippet}

<main class="mx-auto my-6 max-w-4xl space-y-4 px-4 font-sans">
  <div class="flex items-center justify-between">
    <h1 class="text-xl font-bold">YT Transcripts</h1>
    <Button variant="ghost" size="icon" class="size-10 {muted}" title="Settings" aria-label="Settings" onclick={openSettings}><SettingsIcon class="size-5" /></Button>
  </div>

  {#if problem && problem !== dismissed}
    <div role="alert" class="flex items-start gap-3 rounded-xl bg-warning/12 py-2 pr-2 pl-4 text-sm text-warning">
      <p class="min-w-0 flex-1 py-1 break-words">⚠ {problem}</p>
      <Button variant="ghost" size="icon-sm" title="Hide" onclick={() => (dismissed = problem)}><X /></Button>
    </div>
  {/if}

  <section class="space-y-3">
    {#if !has.ai || !has.github}
      <p class="text-sm {muted}">
        {has.ai ? "" : "Summaries need an AI key. "}{has.github ? "" : "Sending to GitHub needs a token. "}
        <button class={link} onclick={openSettings}>Add in Settings</button>. Fetching and copying work without them.
      </p>
    {/if}
    <Tabs.Root bind:value={tab}>
      <div class="flex flex-wrap items-center justify-between gap-2">
      <Tabs.List class="w-full sm:w-fit">
        <Tabs.Trigger value="urls" class={tabBtn}>Paste URLs</Tabs.Trigger>
        <Tabs.Trigger value="channels" class={tabBtn}>My channels</Tabs.Trigger>
        <Tabs.Trigger value="schedule" class={tabBtn}>
          Schedule
          {#if schedule?.enabled}<span class="size-1.5 rounded-full bg-primary" title="On"></span>{/if}
        </Tabs.Trigger>
        <Tabs.Trigger value="log" class={tabBtn}>
          Log
          {#if running}<span class="size-1.5 animate-pulse rounded-full bg-primary" title="Working"></span>
          {:else if newError}<span class="size-1.5 rounded-full bg-destructive" title="Something went wrong"></span>{/if}
        </Tabs.Trigger>
      </Tabs.List>
      <!-- here so it can be reached from every tab -->
      {#if running}<Button variant="destructive" size="sm" class="ml-auto" onclick={stopFetch}>{@render spinner()} Stop</Button>{/if}
      </div>

      <Tabs.Content value="urls" class={tabBox}>
        <div class="flex min-h-0 flex-1 flex-col gap-2 sm:flex-row sm:items-end">
          <Textarea class="min-h-0 flex-1 resize-none sm:h-full" bind:value={urlText} placeholder="Channel / playlist / video URLs, any format" />
          <Button class={runBtn} onclick={() => startFetch()} disabled={running || !urlText.trim()}
            >{#if job === "urls"}{@render spinner()} Fetching…{:else}Fetch{/if}</Button
          >
        </div>
        {@render runOptions(opts.urls, (v) => Object.assign(opts.urls, v))}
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
              aria-label="My channels"
              use:dragHandleZone={{ items: chShown, dragDisabled: !!chFind, flipDurationMs: 150, dropTargetStyle: {}, zoneTabIndex: -1 }}
              onconsider={(e) => ((dragging = true), (channels = e.detail.items))}
              onfinalize={(e) => ((dragging = false), (channels = e.detail.items), saveMove(e.detail.info.id))}
            >
            {#each chShown as c (c.id)}
              <tr class="{chRow} group h-9 border-b bg-card text-sm last:border-0 hover:bg-muted" aria-label={c.name || c.url} animate:flip={{ duration: 150 }}>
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
        {#if chResult}<p class={muted}>{chResult}</p>{/if}
        {#snippet fetchChannels()}
          <div class="flex w-full flex-col items-center gap-x-3 gap-y-1 sm:w-auto sm:flex-row">
            {#if lastFetch}<span class="text-xs {muted}">{lastFetch.name === "run_failed" ? "Last fetch had a problem" : "Last fetched"} {whenText(lastFetch.time)}</span>{/if}
            <Button class={runBtn} onclick={() => startFetch(true)} disabled={running}
              >{#if job === "channels"}{@render spinner()} Fetching…{:else}Fetch my channels{/if}</Button
            >
          </div>
        {/snippet}
        {@render runOptions(opts.channels, (v) => Object.assign(opts.channels, v), fetchChannels)}
      </Tabs.Content>

      <!-- a list of settings: label left, control right; the rows share the height. Scrolls if there are many times -->
      <Tabs.Content value="schedule" class={tabBox}>
        {#if schedule}
          {@const dim = schedule.enabled ? "" : "*:opacity-50"}
          <div class="-my-2 flex min-h-0 flex-1 flex-col divide-y overflow-auto">
          <label class={setRow}>
            <span>
              <span class="font-medium">Fetch my channels automatically</span>
              <span class="block {muted}">{!schedule.enabled ? "Off" : schedule.next ? `Next: ${schedule.next}` : "Pick a day and time"}</span>
            </span>
            <Switch aria-label="Fetch my channels automatically" bind:checked={() => !!schedule.enabled, (on) => updateSchedule({ enabled: on })} />
          </label>
          <div class="{setRow} {dim}">
            <span class="hidden sm:inline">Days</span>
            <div class="flex w-full gap-1 sm:w-auto">
              {#each ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as day, n}
                {@const on = schedule.days.includes(n)}
                <Button variant="outline" aria-pressed={on} class="flex-1 px-0 sm:w-12 sm:flex-none {on ? picked : muted}"
                  onclick={() => updateSchedule({ days: on ? schedule.days.replace(n, "") : schedule.days + n })}>{day}</Button>
              {/each}
            </div>
          </div>
          <div class="{setRow} {dim}">
            <span class="hidden sm:inline">Times</span>
            <div class="flex flex-1 flex-wrap items-center gap-2 sm:justify-end">
              {#each schedule.times as t (t)}
                <span class="inline-flex h-8 items-center rounded-lg bg-primary/12 pl-2.5 font-medium text-primary">{t}
                  <Button variant="ghost" size="icon-sm" class="hover:text-destructive" title="Remove {t}" onclick={() => updateSchedule({ times: schedule.times.filter((x) => x !== t) })}><X /></Button></span>
              {/each}
              <form class="flex items-center gap-2" onsubmit={async (e) => (e.preventDefault(), await updateSchedule({ times: [...schedule.times, newTime] }), (newTime = ""))}>
                <Input type="time" class="w-auto" aria-label="Time to add" bind:value={newTime} />
                <Button type="submit" variant="outline" disabled={!newTime}>Add time</Button>
              </form>
            </div>
            {#if schedule.times.length > 4}
              <p class="w-full text-warning">More than 4 runs a day makes a YouTube block more likely.</p>
            {/if}
          </div>
          <div class="{setRow} {dim}">
            <span>Timezone</span>
            <NativeSelect class="w-52" aria-label="Timezone" value={schedule.timezone} onchange={(e) => updateSchedule({ timezone: e.target.value })}>
              {#each timezones as tz}<option value={tz}>{tz.replaceAll("_", " ")}</option>{/each}
            </NativeSelect>
          </div>
          </div>
          {@render runOptions(schedule, updateSchedule)}
        {/if}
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

  <section class={card} aria-label="Videos">
    <!-- find videos -->
    <div class="flex gap-2">
      <Input class="flex-1" placeholder="Search videos" bind:value={q} oninput={() => ((wantedPage = 1), loadVideos())} />
      <NativeSelect aria-label="List order" bind:value={sortBy} onchange={() => (wantedPage = 1)}>
        <option value="newest">Newest</option>
        <option value="day">By day fetched</option>
        <option value="channel">By day and channel</option>
      </NativeSelect>
    </div>
    <!-- act on the ticked videos; with none ticked, the copy buttons take everything listed -->
    <div class="flex min-h-8 scroll-mt-4 flex-wrap items-center gap-x-4 gap-y-2" bind:this={listTop}>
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
          <Button onclick={summarize} disabled={running || !has.ai}
            >{#if job === "summarize"}{@render spinner()} Summarizing…{:else}Summarize{has.ai ? "" : " (needs AI key)"}{/if}</Button
          >
        {/if}
        {#if selected.length}{@render pushOption(opts.videos, (v) => Object.assign(opts.videos, v), true)}{/if}
        <Button variant="outline" onclick={() => copyAll("summaries", "&summaries=true")} disabled={busy === "summaries"}
          >{#if busy === "summaries"}{@render spinner()}{/if}{copied === "summaries" ? "Copied ✓" : "Copy summaries"}</Button
        >
        <Button variant="outline" onclick={() => copyAll("copy")} disabled={busy === "copy"}
          >{#if busy === "copy"}{@render spinner()}{/if}{copied === "copy" ? "Copied ✓" : "Copy text"}</Button
        >
      </div>
    </div>
    <ul class="divide-y border-t">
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
        <li class="py-6 text-center text-sm {muted}">No videos found</li>
      {/each}
    </ul>
    {#if total > pageSizes[unit][0]}
      <div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 text-sm {muted}">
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
  </section>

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

      <!-- how this copy is really set up -->
      {#if settings.local_only}
        <p class="rounded-lg bg-success/12 p-3 text-sm text-success">✓ Only this computer can open the app.</p>
      {:else}
        <p class="rounded-lg bg-warning/12 p-3 text-sm text-warning">
          ⚠ Anyone on your Wi-Fi can open this app and change these keys. Only use it on Wi-Fi you trust.
        </p>
      {/if}

      {@render keyBox("ai", "AI for summaries", settings.services.find((s) => s.id === settings.service), "", aiFields, () => ({ service: aiService, key: aiKey, models: aiModels }), aiKey.trim() || chosen.set, promptBox)}
      {@render keyBox("github", "GitHub upload (optional)", settings.github, "", githubFields, () => ({ key: githubKey, repo: githubRepo }), githubKey.trim() && githubRepo.trim())}

      <div class="space-y-2 text-sm">
        <h3 class="font-medium">Stay safe</h3>
        <ul class="list-disc space-y-1 pl-5">
          <li>Use a new key just for this app. If you pay for the AI service, set a spending limit: a stolen key can cost you money.</li>
          <li>Keep your GitHub repo private, or anyone can read your summaries.</li>
          <li>Never open this app to the internet. Strangers could delete your videos and use your keys.</li>
          <li>Key stolen? Delete it where you made it, then save a new one here.</li>
        </ul>
        <details>
          <summary class="cursor-pointer {muted}">Where do my keys and videos go?</summary>
          <ul class="mt-1 list-disc space-y-1 pl-5 {muted}">
            <li>Keys stay in a file on the computer running this app. The file isn't encrypted.</li>
            <li>Each key is only sent to the service it belongs to.</li>
            <li>To make a summary, the full transcript is sent to the AI service you chose. Some may use it to improve their products, most often on free plans. Check the one you choose.</li>
          </ul>
        </details>
      </div>
    </dialog>
  {/if}

  {#if open}
    <!-- popup over the page; Esc closes it too -->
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
        <pre class="{box} min-h-0 flex-1">{viewText}</pre>
      </div>
    </dialog>
  {/if}
</main>
