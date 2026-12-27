<script>
  // --- UI settings remembered in this browser ---
  let saved = {}
  try {
    saved = JSON.parse(localStorage.getItem("ui")) || {}
  } catch {}
  let maxNew = $state(saved.maxNew ?? 50) // cap on new videos per run (0 = no limit)
  let autoSum = $state(saved.autoSum ?? true) // summarise new videos right after fetching
  let push = $state(saved.push ?? true) // send summaries to GitHub
  // list order: "newest", or grouped by "day" fetched, or by day then "channel"
  let sortBy = $state(["newest", "day", "channel"].includes(saved.sortBy) ? saved.sortBy : "channel")
  const grouped = $derived(sortBy !== "newest")
  const byChannel = $derived(sortBy === "channel")
  let expanded = $state(saved.expanded ?? {}) // video group key -> true when unfolded
  let sections = $state(saved.sections ?? {}) // which foldable sections are open
  $effect(() => {
    try {
      localStorage.setItem("ui", JSON.stringify({ maxNew, autoSum, push, sortBy, expanded, sections }))
    } catch {}
  })

  // --- state ---
  let urlText = $state("") // URLs pasted for a manual fetch
  let has = $state({ ai: true, github: true }) // which keys the server has; features without one are greyed out
  let running = $state(false) // is a job running on the server
  let job = $state("") // which job this page started: "fetch" or "summarize"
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
  let shown = $state(1) // list pages shown: 50 videos each, or 14 fetch days each when grouped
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
  let schedule = $state(null) // daily run settings, kept on the server
  const timezones = [...new Set(["Australia/Melbourne", "Asia/Seoul", ...Intl.supportedValuesOf("timeZone")])]
  let chText = $state("") // channel links to add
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
  const visible = $derived(
    grouped
      ? sorted.filter((v) => days.indexOf(fetchDay(v)) < 14 * shown)
      : sorted.slice(0, 50 * shown),
  )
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
  // (so the daily run shows up without reloading)
  let pollTimer
  async function poll() {
    clearTimeout(pollTimer)
    const [s, lines] = await Promise.all([getJson("/api/status"), getJson("/api/log?limit=300")])
    if (lines.at(-1)?.id !== log.at(-1)?.id) { // something happened: refresh the list and the next run time
      loadVideos()
      loadSchedule()
    }
    now = Date.now()
    started = s.started * 1000
    if (!s.running) job = ""
    running = s.running
    has = s.has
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
      body: JSON.stringify({ ids: selected, push }),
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
      body: JSON.stringify({ text: urlText, max_new: maxNew || 0, summarize: autoSum, push }),
    })
    if (!res.ok) return alert((await res.json()).detail)
    job = "fetch"
    poll()
  }

  const sendJson = (url, method, body) =>
    fetch(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })

  async function loadChannels() {
    channels = await getJson("/api/channels")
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
    if (!res.ok) alert("Couldn't save the daily run settings")
    loadSchedule()
  }

  async function addChannels() {
    const r = await (await sendJson("/api/channels", "POST", { text: chText })).json()
    chResult = `Added ${r.added} · already listed ${r.existing}` +
      (r.rejected.length ? ` · not a channel ${r.rejected.length}: ${r.rejected.join(", ")}` : "")
    if (!r.rejected.length) chText = ""
    loadChannels()
  }

  async function updateChannel(url, fields) {
    await sendJson("/api/channels", "PATCH", { url, ...fields })
    loadChannels()
  }

  async function removeChannel(c) {
    if (!confirm(`Remove ${c.name || c.url}?`)) return
    await fetch(`/api/channels?url=${encodeURIComponent(c.url)}`, { method: "DELETE" })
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
    if (lastLogId && logBox) logBox.scrollTop = logBox.scrollHeight
  })

  const elapsed = $derived.by(() => {
    const sec = Math.max(0, Math.round((now - started) / 1000))
    return sec < 60 ? `${sec}s` : `${Math.floor(sec / 60)}m ${sec % 60}s`
  })

  function toggleAll(e) {
    selected = e.target.checked ? videos.map((v) => v.id) : []
  }

  async function deleteVideos(ids) {
    if (!confirm(`Delete ${ids.length} video(s)? They will be fetched again next run.`)) return
    await fetch(`/api/videos?ids=${ids.join(",")}`, { method: "DELETE" })
    if (open && ids.includes(open.id)) open = null
    selected = selected.filter((id) => !ids.includes(id))
    loadVideos()
  }

  // reusable Tailwind class strings
  const btnGray =
    "rounded bg-gray-500 px-3 py-1.5 text-sm text-white hover:bg-gray-600"
  const link = "text-blue-600 hover:underline dark:text-blue-400"
  const btnLine =
    "inline-flex items-center gap-1.5 rounded border border-gray-300 px-2 py-1 text-sm whitespace-nowrap hover:bg-gray-100 disabled:opacity-50 dark:border-gray-600 dark:hover:bg-gray-800"
  const input =
    "rounded border border-gray-300 px-2 py-1.5 text-sm dark:border-gray-600 dark:bg-gray-800"
  const box =
    "whitespace-pre-wrap rounded-lg bg-gray-100 p-3 text-sm overflow-auto dark:bg-gray-800"
  const muted = "text-gray-500 dark:text-gray-400"
  // box in the Fetch section; each sets its own fixed height
  const tile = "flex flex-col gap-3 rounded-lg border border-gray-200 bg-gray-50 p-3 dark:border-gray-700 dark:bg-gray-800/50"
  const row = "flex flex-1 items-center justify-between gap-3" // one setting in the Daily run box
  const btnSm =
    "inline-flex items-center gap-1.5 rounded bg-blue-600 px-3 py-1.5 text-sm text-white hover:bg-blue-700 disabled:opacity-50"
  const heading = "flex items-center justify-between border-b border-gray-200 pb-1 dark:border-gray-700"
  const check = "inline-flex items-center gap-2 text-sm whitespace-nowrap" // tick box with its label
  const iconBtn = muted + " hover:text-gray-900 dark:hover:text-gray-100"
  const logColors = {
    job: "mt-3 font-semibold text-blue-700 first:mt-0 dark:text-blue-400",
    info: "",
    ok: "text-green-700 dark:text-green-400",
    warn: "text-amber-700 dark:text-amber-400",
    error: "font-medium text-red-600 dark:text-red-400",
  }

  poll() // on page load: show a running job if any, and the log
  loadVideos()
  loadChannels()
  loadSchedule()
</script>

{#snippet spinner()}
  <span class="inline-block size-3 animate-spin rounded-full border-2 border-current border-t-transparent"></span>
{/snippet}

{#snippet needs(ok, what)}
  {#if !ok}<span class="text-xs {muted}">needs {what}</span>{/if}
{/snippet}

<!-- one key in Settings: its status, the boxes to enter it (hidden behind "Change" once set), and the last result -->
{#snippet keyBox(service, title, info, url, fields, body, ready)}
  <form class="space-y-2 rounded-lg border border-gray-200 p-3 text-sm dark:border-gray-700" onsubmit={(e) => (e.preventDefault(), changeKey(service, body()))}>
    <div class="flex items-center gap-3">
      <h3 class="flex-1 font-medium">{title}</h3>
      {#if info.set}
        <span class="text-green-700 dark:text-green-400">✓ {info.name ?? "Set"}{info.end ? ` (…${info.end})` : ""}</span>
        <button type="button" class={link} onclick={() => { const was = editing; resetForm(); keyMsg = {}; editing = was === service ? "" : service }}>{editing === service ? "Cancel" : "Change"}</button>
      {:else if url}
        <a class={link} href={url} target="_blank" rel="noreferrer">Get a key</a>
      {/if}
    </div>
    {#if !info.set || editing === service}
      {@render fields()}
      <div class="flex items-center justify-between">
        <button class={btnSm} disabled={!ready || busy === service}>{#if busy === service}{@render spinner()} Checking…{:else}Save{/if}</button>
        {#if (service === "ai" ? chosen : info).saved}
          <button type="button" class="text-red-600 hover:underline dark:text-red-400" onclick={() => changeKey(service === "ai" ? aiService : service)}>Remove key</button>
        {/if}
      </div>
    {/if}
    {#if keyMsg.service === service}
      <p role="status" class={keyMsg.ok ? "text-green-700 dark:text-green-400" : "text-red-600 dark:text-red-400"}>{keyMsg.text}</p>
    {/if}
  </form>
{/snippet}

{#snippet aiFields()}
  <!-- a typed key is cleared when the service changes, so it can't be sent to the wrong one -->
  <select class="{input} w-full" aria-label="AI service" bind:value={aiService} onchange={() => ((aiKey = ""), (aiModels = chosen.models))}>
    {#each settings.services as s}<option value={s.id}>{s.name}{s.set ? " ✓" : ""}</option>{/each}
  </select>
  <div class="flex items-center gap-3">
    <input type="password" autocomplete="off" class="{input} min-w-0 flex-1" aria-label="AI key" placeholder={chosen.set ? "Key saved. Paste a new one to replace it" : `Paste your ${chosen.name} key`} bind:value={aiKey} />
    <a class={link} href={chosen.get_key} target="_blank" rel="noreferrer">Get a key</a>
  </div>
  <label class="flex items-center gap-3">Model <input class="{input} min-w-0 flex-1" autocapitalize="off" bind:value={aiModels} /></label>
  <p class={muted}>Add a comma and a second model as a backup if the first is busy. Saving makes a tiny test summary with each.</p>
{/snippet}
{#snippet githubFields()}
  <input class="{input} w-full" aria-label="GitHub repo" placeholder="Repo, e.g. you/summaries" autocapitalize="off" bind:value={githubRepo} />
  <input type="password" autocomplete="off" class="{input} w-full" aria-label="GitHub token" placeholder="Paste your GitHub token" bind:value={githubKey} />
  <p class={muted}>Allow the token to use only this repo, with Contents: read and write.</p>
{/snippet}

{#snippet onOff(title, on, change, disabled = false)}
  <label class="relative inline-flex align-middle {disabled ? 'opacity-50' : 'cursor-pointer'}" {title}>
    <input type="checkbox" class="peer sr-only" aria-label={title} {disabled} checked={!!on} onchange={(e) => change(e.target.checked)} />
    <span class="h-5 w-9 rounded-full bg-gray-300 transition peer-checked:bg-blue-600 dark:bg-gray-600 after:absolute after:left-0.5 after:top-0.5 after:size-4 after:rounded-full after:bg-white after:transition peer-checked:after:translate-x-4"></span>
  </label>
{/snippet}

{#snippet fold(key, title)}
  <h2 class="flex-1">
    <button class="w-full text-left text-sm font-semibold uppercase tracking-wide {muted}" onclick={() => (sections[key] = sections[key] === false)}
      >{sections[key] === false ? "▸" : "▾"} {title}</button
    >
  </h2>
{/snippet}

<main class="mx-auto my-6 max-w-4xl space-y-8 px-4 font-sans">
  <div class="flex items-center justify-between">
    <h1 class="text-xl font-bold">YT Transcripts</h1>
    <!-- folds every section and video group; settings like Max new stay -->
    <div class="flex gap-4">
    <button class="text-sm {muted} hover:underline" onclick={openSettings}>Settings</button>
    <button class="text-sm {muted} hover:underline" onclick={() => ((sections = { fetch: false, log: false, videos: false }), (expanded = {}), (shown = 1))}
      >Collapse all</button
    >
    </div>
  </div>

  <section class="space-y-3">
    <div class={heading}>{@render fold("fetch", "Fetch")}</div>
    {#if sections.fetch !== false}
    <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
      <label class="text-sm">Max new <input type="number" min="0" class="{input} ml-1 w-16 py-1" bind:value={maxNew} /></label>
      <!-- without the key these show as off, but your choice is kept for when it is added -->
      <label class={check}><input type="checkbox" disabled={!has.ai} checked={autoSum && has.ai} onchange={(e) => (autoSum = e.target.checked)} />Summarize new {@render needs(has.ai, "AI key")}</label>
      <label class={check}><input type="checkbox" disabled={!has.github} checked={push && has.github} onchange={(e) => (push = e.target.checked)} />Send to GitHub {@render needs(has.github, "GitHub token")}</label>
      {#if running}
        <button class="{btnGray} ml-auto" onclick={stopFetch}>Stop</button>
      {/if}
    </div>
    {#if !has.ai || !has.github}
      <p class="text-sm {muted}">
        {has.ai ? "" : "Summaries need an AI key. "}{has.github ? "" : "Sending to GitHub needs a token. "}
        <button class="text-blue-600 hover:underline dark:text-blue-400" onclick={openSettings}>Add in Settings</button>. Fetching and copying work without them.
      </p>
    {/if}
    <div class="{tile} h-33">
      <h3 class="text-sm font-medium">Paste URLs</h3>
      <div class="flex min-h-0 flex-1 gap-2">
        <textarea class="{input} min-w-0 flex-1 resize-none" bind:value={urlText} placeholder="Channel / playlist / video URLs, any format"></textarea>
        <button class={btnSm} onclick={() => startFetch()} disabled={running || !urlText.trim()}>Fetch</button>
      </div>
    </div>
    <div class="grid gap-3 md:grid-cols-2">
      <div class="{tile} h-96">
        <div class="flex min-h-8 items-center justify-between">
          <h3 class="text-sm font-medium">My channels ({channels.length})</h3>
          <button class={btnSm} onclick={() => startFetch(true)} disabled={running}
            >{#if job === "fetch"}{@render spinner()} Fetching…{:else}Fetch my channels{/if}</button
          >
        </div>
        <div class="flex gap-2">
          <textarea class="{input} min-w-0 flex-1 resize-none" rows="2" bind:value={chText} placeholder="Paste channel links / @handles"></textarea>
          <button class={btnSm} onclick={addChannels} disabled={!chText.trim()}>Add</button>
        </div>
        {#if chResult}<p class="text-sm {muted}">{chResult}</p>{/if}
        <div class="min-h-0 flex-1 overflow-auto">
          <table class="w-full table-fixed text-sm">
            <tbody>
              {#each channels as c (c.url)}
                <tr class={c.enabled ? "" : "opacity-50"}>
                  <td class="w-14 whitespace-nowrap" title="Top channels are fetched and summarised first">
                    <button class="{iconBtn} px-1 text-base" onclick={() => updateChannel(c.url, { move: -1 })}>↑</button
                    ><button class="{iconBtn} px-1 text-base" onclick={() => updateChannel(c.url, { move: 1 })}>↓</button>
                  </td>
                  <td class="truncate py-1.5">
                    {#if c.status === "failed"}<span class="text-red-600" title="Last fetch failed">✗</span>{/if}
                    <a class="hover:underline" href={c.url} target="_blank">{c.name || c.url.split("/")[3]}</a>
                  </td>
                  <td class="w-12 text-center">
                    {@render onOff("Include in Fetch my channels", c.enabled, (on) => updateChannel(c.url, { enabled: on }))}
                  </td>
                  <td class="w-8 text-center">
                    <button class="{iconBtn} align-middle" title="Remove" onclick={() => removeChannel(c)}
                      ><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                        stroke-width="2" stroke-linecap="round" stroke-linejoin="round"
                        ><path d="M3 6h18" /><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6" /><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2" /></svg
                      ></button
                    >
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      </div>
      <div class="{tile} h-96">
        <div class="flex min-h-8 items-center justify-between">
          <h3 class="text-sm font-medium">Daily run</h3>
          {#if schedule}{@render onOff("Daily run on or off", schedule.enabled, (on) => updateSchedule({ enabled: on }))}{/if}
        </div>
        {#if schedule}
          <p class="text-sm {muted}">{schedule.enabled ? `Next: ${schedule.next}` : "Off"}</p>
          <!-- label left, control right. An emptied box is not saved: it goes back to the old value -->
          <div class="flex flex-1 flex-col divide-y divide-gray-200 text-sm dark:divide-gray-700 {schedule.enabled ? '' : 'opacity-50'}">
            <label class={row}>Time
              <input type="time" class="{input} py-1" value={schedule.time}
                onchange={(e) => e.target.value && updateSchedule({ time: e.target.value })}
                onblur={(e) => (e.target.value ||= schedule.time)} /></label>
            <label class={row}>Timezone
              <select class="{input} w-48 py-1" value={schedule.timezone} onchange={(e) => updateSchedule({ timezone: e.target.value })}>
                {#each timezones as tz}<option value={tz}>{tz.replaceAll("_", " ")}</option>{/each}
              </select></label>
            <label class={row}>Max new videos
              <input type="number" min="0" class="{input} w-16 py-1" title="0 = no limit" value={schedule.max_new}
                onchange={(e) => (e.target.value ? updateSchedule({ max_new: +e.target.value }) : (e.target.value = schedule.max_new))} /></label>
            <div class={row}><span>Summarize new {@render needs(has.ai, "AI key")}</span>
              {@render onOff("Summarize new videos", schedule.summarize && has.ai, (on) => updateSchedule({ summarize: on }), !has.ai)}</div>
            <div class={row}><span>Send to GitHub {@render needs(has.github, "GitHub token")}</span>
              {@render onOff("Send to GitHub", schedule.push && has.github, (on) => updateSchedule({ push: on }), !has.github)}</div>
          </div>
        {/if}
      </div>
    </div>
    {/if}
  </section>

  {#if running || log.length}
    <section class="space-y-3">
      <div class={heading}>
        {@render fold("log", "Log")}
        <button class="text-sm {muted} hover:underline disabled:opacity-40" disabled={running} onclick={clearLog}
          >Clear</button
        >
      </div>
      {#if sections.log !== false}
      {#if running}
        <p class="flex items-center gap-2 text-sm {muted}">{@render spinner()} Working… {elapsed}</p>
      {/if}
      {#if log.length}
        <div class="relative">
          <button
            class="absolute right-2 top-2 {iconBtn}"
            title="Copy log"
            onclick={() => copy(log.map(logLine).join("\n"), "log")}
            ><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
              stroke-width="2" stroke-linecap="round" stroke-linejoin="round"
              >{#if copied === "log"}<path d="M20 6 9 17l-5-5" />{:else}<rect width="14" height="14" x="8" y="8" rx="2" ry="2" /><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2" />{/if}</svg
            ></button
          >
          <pre class="{box} h-96 pr-8" bind:this={logBox}>{#each log as l (l.id)}<div class={logColors[l.level]}>{logLine(l)}</div>{/each}</pre>
        </div>
      {/if}
      {/if}
    </section>
  {/if}

  <section class="space-y-3">
    <div class={heading}>{@render fold("videos", "Videos")}</div>
    {#if sections.videos !== false}
    <!-- find videos -->
    <div class="flex gap-2">
      <input class="{input} min-w-0 flex-1" placeholder="Search videos" bind:value={q} oninput={() => ((shown = 1), loadVideos())} />
      <select class={input} aria-label="List order" bind:value={sortBy} onchange={() => (shown = 1)}>
        <option value="newest">Newest</option>
        <option value="day">By day fetched</option>
        <option value="channel">By day and channel</option>
      </select>
    </div>
    <!-- act on the ticked videos; with none ticked, the copy buttons take everything listed -->
    <div class="flex min-h-8 flex-wrap items-center gap-x-4 gap-y-2">
      <label class="{check} {muted}">
        <input type="checkbox" checked={videos.length > 0 && videos.every((v) => selected.includes(v.id))} onchange={toggleAll} />
        {selected.length ? `${selected.length} selected` : `Select all ${videos.length}`}
      </label>
      {#if selected.length}
        <button class="ml-auto text-sm text-red-600 hover:underline sm:order-last sm:ml-0 dark:text-red-400" onclick={() => deleteVideos(selected)}>Delete</button>
      {/if}
      <div class="flex w-full flex-wrap gap-2 sm:ml-auto sm:w-auto">
        {#if selected.length || job === "summarize"}
          <button class={btnLine} onclick={summarize} disabled={running || !has.ai}
            >{#if job === "summarize"}{@render spinner()} Summarizing…{:else}Summarize{has.ai ? "" : " (needs AI key)"}{/if}</button
          >
        {/if}
        <button class={btnLine} onclick={() => copyAll("summaries", "&summaries=true")} disabled={busy === "summaries"}
          >{#if busy === "summaries"}{@render spinner()}{/if}{copied === "summaries" ? "Copied ✓" : "Copy summaries"}</button
        >
        <button class={btnLine} onclick={() => copyAll("copy")} disabled={busy === "copy"}
          >{#if busy === "copy"}{@render spinner()}{/if}{copied === "copy" ? "Copied ✓" : "Copy text"}</button
        >
      </div>
    </div>
    <ul class="divide-y divide-gray-200 border-t border-gray-200 dark:divide-gray-700 dark:border-gray-700">
      {#each visible as v, i (v.id)}
        {@const day = fetchDay(v)}
        {@const ch = chKey(v)}
        {@const prev = visible[i - 1]}
        {#if grouped && (!prev || fetchDay(prev) !== day)}
          <li class="flex items-center gap-2 py-2.5">
            <input
              type="checkbox"
              checked={groupIds(day).every((id) => selected.includes(id))}
              onchange={(e) => tickGroup(day, e.target.checked)}
            />
            <button class="flex-1 text-left text-sm font-semibold {muted}" onclick={() => toggle(day)}
              >{expanded[day] ? "▾" : "▸"} Fetched {day} ({counts[day]})</button
            >
          </li>
        {/if}
        {#if grouped && byChannel && expanded[day] && (!prev || chKey(prev) !== ch)}
          <li class="flex items-center gap-2 py-2.5 pl-5">
            <input
              type="checkbox"
              checked={groupIds(ch).every((id) => selected.includes(id))}
              onchange={(e) => tickGroup(ch, e.target.checked)}
            />
            <button class="flex-1 text-left text-sm font-medium" onclick={() => toggle(ch)}
              >{expanded[ch] ? "▾" : "▸"} {v.channel || "(unknown channel)"} ({counts[ch]})</button
            >
          </li>
        {/if}
        {#if !grouped || (expanded[day] && (!byChannel || expanded[ch]))}
        <li class="flex items-start gap-2 py-2 {grouped ? (byChannel ? 'pl-10' : 'pl-5') : ''}">
          <input type="checkbox" class="mt-1" value={v.id} bind:group={selected} />
          <div class="min-w-0 flex-1">
            <button
              class="block text-left text-sm text-blue-700 hover:underline disabled:text-gray-400 disabled:no-underline dark:text-blue-400 dark:disabled:text-gray-500"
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
    {#if visible.length < sorted.length}
      <button class="w-full rounded py-2 text-sm {muted} hover:bg-gray-100 dark:hover:bg-gray-800" onclick={() => shown++}
        >Show more ({sorted.length - visible.length} hidden)</button
      >
    {/if}
    {/if}
  </section>

  {#if showSettings}
    <dialog
      use:showModal
      onclose={closeSettings}
      aria-label="Settings"
      class="m-auto max-h-[85dvh] w-[calc(100%-2rem)] max-w-xl space-y-4 overflow-auto rounded-lg bg-white p-4 text-gray-900 backdrop:bg-black/50 dark:bg-gray-900 dark:text-gray-100"
    >
      <div class="flex items-center justify-between">
        <h2 class="font-semibold">Settings</h2>
        <button class="{iconBtn} px-1" title="Close" onclick={closeSettings}>✕</button>
      </div>

      <!-- how this copy is really set up -->
      {#if settings.local_only}
        <p class="rounded-lg bg-green-50 p-3 text-sm text-green-900 dark:bg-green-950 dark:text-green-200">✓ Only this computer can open the app.</p>
      {:else}
        <p class="rounded-lg bg-amber-50 p-3 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">
          ⚠ Anyone on your Wi-Fi can open this app and change these keys. Only use it on Wi-Fi you trust.
        </p>
      {/if}

      {@render keyBox("ai", "AI for summaries", settings.services.find((s) => s.id === settings.service), "", aiFields, () => ({ service: aiService, key: aiKey, models: aiModels }), aiKey.trim() || chosen.set)}
      {@render keyBox("github", "GitHub upload (optional)", settings.github, "https://github.com/settings/personal-access-tokens/new", githubFields, () => ({ key: githubKey, repo: githubRepo }), githubKey.trim() && githubRepo.trim())}

      <div class="space-y-2 rounded-lg border border-gray-200 p-3 text-sm dark:border-gray-700">
        <div class="flex items-center gap-3">
          <h3 class="flex-1 font-medium">Summary prompt</h3>
          <span class={muted}>{prompt.own ? "Yours" : "Default"}</span>
          <button class={link} onclick={() => ((promptText = prompt.text), (keyMsg = {}), (editing = editing === "prompt" ? "" : "prompt"))}>{editing === "prompt" ? "Cancel" : "Change"}</button>
        </div>
        {#if editing === "prompt"}
          <p class={muted}>
            Tell the AI what you want from each video. Each line under "Fields:" becomes a section of the summary, e.g. <code>- key_points: up to 5 main points</code>.
            Keep the two "relevan…" lines: they decide which summaries go to GitHub.
          </p>
          <textarea class="{input} h-80 w-full" aria-label="Summary prompt" maxlength="10000" bind:value={promptText}></textarea>
          <div class="flex items-center justify-between">
            <button class={btnSm} disabled={!promptText.trim() || promptText.trim() === prompt.text} onclick={() => savePrompt(promptText)}>Save</button>
            {#if prompt.own}
              <button class="text-red-600 hover:underline dark:text-red-400" onclick={() => savePrompt("")}>Reset to default</button>
            {/if}
          </div>
        {/if}
        {#if keyMsg.service === "prompt"}
          <p role="status" class={keyMsg.ok ? "text-green-700 dark:text-green-400" : "text-red-600 dark:text-red-400"}>{keyMsg.text}</p>
        {/if}
      </div>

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
      class="m-auto h-[85dvh] w-[calc(100%-2rem)] max-w-4xl rounded-lg bg-white p-4 text-gray-900 backdrop:bg-black/50 dark:bg-gray-900 dark:text-gray-100"
    >
      <div class="flex h-full flex-col gap-3">
        <div class="flex items-start justify-between gap-3">
          <strong>{open.title}</strong>
          <button class="{iconBtn} px-1" title="Close" onclick={() => (open = null)}>✕</button>
        </div>
        <div class="flex items-center gap-2">
          <select class="{input} py-1" bind:value={viewMode}>
            <option value="summary" disabled={!open.summary}>Summary</option>
            <option value="filtered">Filtered</option>
            <option value="full">Full text</option>
          </select>
          <button class={btnSm} onclick={() => copy(viewText, "view")}>{copied === "view" ? "Copied ✓" : "Copy"}</button>
          <button class="ml-auto text-sm text-red-600 hover:underline dark:text-red-400" onclick={() => deleteVideos([open.id])}>Delete</button>
        </div>
        <pre class="{box} min-h-0 flex-1">{viewText}</pre>
      </div>
    </dialog>
  {/if}
</main>
