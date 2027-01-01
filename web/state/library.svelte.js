// The saved videos: the list, its order and pages, ticks, and the video that is open
import { toast } from "svelte-sonner"
import { saved } from "./saved.js"
import { fetchDay } from "./text.js"
import { app, copy, getJson } from "./app.svelte.js"
import { loadChannels } from "./sources.svelte.js"

// videos on a page, or fetch days on a page when grouped
export const pageSizes = { videos: [20, 50, 100], days: [7, 14, 30] }

class Library {
  // list order: "newest", or grouped by "day" fetched, or by day then "channel"
  sortBy = $state(["newest", "day", "channel"].includes(saved.sortBy) ? saved.sortBy : "channel")
  // kinds of video left out of the list. old: too old when a channel run found it, so it has no transcript
  hide = $state({ old: false, irrelevant: false, ...saved.hide })
  grouped = $derived(this.sortBy !== "newest")
  byChannel = $derived(this.sortBy === "channel")
  perPage = $state(Object.fromEntries(Object.entries(pageSizes).map(([k, sizes]) => [k, sizes.includes(saved.perPage?.[k]) ? saved.perPage[k] : sizes[0]])))
  expanded = $state(saved.expanded ?? {}) // video group key -> true when unfolded
  urlText = $state("") // URLs pasted for a manual fetch, kept when the popup closes
  showAdd = $state(false) // the Add videos popup
  q = $state("") // search box
  videos = $state([]) // stored videos (no text)
  open = $state(null) // video being viewed, with text
  viewMode = $state("filtered") // viewer: summary, filtered or full text
  selected = $state([]) // ids ticked for copying together
  wantedPage = $state(1) // page of the video list last asked for
  videoList = $state() // the video <ul>, back to its top when the page changes
  listed = $derived(this.videos.filter((v) => !isHidden(v)))
  // newest fetched_at per day|channel group, so groups show in fetch order
  groupLatest = $derived.by(() => {
    const latest = {}
    for (const v of this.listed) {
      const k = fetchDay(v) + "|" + v.channel
      if (!(latest[k] > v.fetched_at)) latest[k] = v.fetched_at
    }
    return latest
  })
  sorted = $derived([...this.listed].sort(this.grouped ? sorters.fetched : sorters.newest))
  days = $derived([...new Set(this.sorted.map(fetchDay))]) // newest first when grouped
  unit = $derived(this.grouped ? "days" : "videos") // what pages count
  total = $derived(this.grouped ? this.days.length : this.sorted.length)
  page = $derived(Math.min(this.wantedPage, Math.max(1, Math.ceil(this.total / this.perPage[this.unit])))) // the last page if the list got shorter
  from = $derived((this.page - 1) * this.perPage[this.unit])
  to = $derived(Math.min(this.from + this.perPage[this.unit], this.total))
  // videos on this page
  visible = $derived.by(() => {
    if (!this.grouped) return this.sorted.slice(this.from, this.to)
    const pageDays = this.days.slice(this.from, this.to)
    return this.sorted.filter((v) => pageDays.includes(fetchDay(v)))
  })
  offPage = $derived(this.selected.filter((id) => !this.visible.some((v) => v.id === id)).length) // ticked, but not on this page
  counts = $derived.by(() => {
    const c = {}
    for (const v of this.listed) for (const k of [fetchDay(v), chKey(v)]) c[k] = (c[k] || 0) + 1
    return c
  })
  // export URL: the ticked videos, or everything listed if none ticked ("old" ones have no text to leave out)
  exportUrl = $derived(
    "/api/export?" +
      (this.selected.length
        ? `ids=${this.selected.join(",")}`
        : `q=${encodeURIComponent(this.q)}${this.hide.irrelevant ? "&irrelevant=false" : ""}`),
  )
  viewText = $derived(
    this.open ? { summary: this.open.summary, filtered: this.open.filtered_text, full: this.open.full_text }[this.viewMode] : "",
  )
}
export const library = new Library()

export const isOld = (v) => v.status === "old", isIrrelevant = (v) => v.relevant === 0
const isHidden = (v) => (library.hide.old && isOld(v)) || (library.hide.irrelevant && isIrrelevant(v))
const byDate = (a, b) => b.upload_date.localeCompare(a.upload_date)
const sorters = {
  newest: byDate,
  // newest fetch day first; within it, channel groups by their newest fetch, then newest fetch first
  fetched: (a, b) => {
    const ka = fetchDay(a) + "|" + a.channel, kb = fetchDay(b) + "|" + b.channel
    return (
      fetchDay(b).localeCompare(fetchDay(a)) ||
      (!library.byChannel && b.fetched_at.localeCompare(a.fetched_at)) ||
      library.groupLatest[kb].localeCompare(library.groupLatest[ka]) ||
      ka.localeCompare(kb) ||
      b.fetched_at.localeCompare(a.fetched_at)
    )
  },
}
export function goToPage(n) {
  library.wantedPage = n
  if (library.videoList) library.videoList.scrollTop = 0
}
// "Recently fetched" groups: day, and day|channel. Folded until clicked.
export const toggle = (key) => (library.expanded[key] = !library.expanded[key])
export const chKey = (v) => fetchDay(v) + "|" + v.channel
// ids in a group; key is a day ("2026-11-16") or a day|channel
export const groupIds = (key) =>
  library.listed.filter((v) => fetchDay(v) === key || chKey(v) === key).map((v) => v.id)
export function tickGroup(key, on) {
  const ids = groupIds(key)
  library.selected = on ? [...new Set([...library.selected, ...ids])] : library.selected.filter((id) => !ids.includes(id))
}

export async function loadVideos() {
  library.videos = await getJson(`/api/videos?q=${encodeURIComponent(library.q)}`)
  untickHidden()
}

// a hidden video never stays ticked, so Delete and Copy can't touch it
export function untickHidden() {
  const ids = library.videos.filter(isHidden).map((v) => v.id)
  library.selected = library.selected.filter((id) => !ids.includes(id))
}

export async function view(id) {
  library.open = await getJson(`/api/videos/${id}`)
  library.viewMode = library.open.summary ? "summary" : "filtered"
}

export async function copyAll(key, extra = "") {
  app.busy = key
  const text = await (await fetch(library.exportUrl + extra)).text()
  app.busy = ""
  if (!text) return toast.warning("Nothing to copy (no summaries yet?)")
  copy(text, key)
}

export function toggleAll(on) {
  const ids = library.visible.map((v) => v.id) // this page only; ticks on other pages stay
  library.selected = on ? [...new Set([...library.selected, ...ids])] : library.selected.filter((id) => !ids.includes(id))
}

export async function deleteVideos(ids) {
  if (!confirm(`Delete ${ids.length} video(s)? They will be fetched again next run.`)) return
  await fetch(`/api/videos?ids=${ids.join(",")}`, { method: "DELETE", headers: { "X-From": "page" } })
  if (library.open && ids.includes(library.open.id)) library.open = null
  library.selected = library.selected.filter((id) => !ids.includes(id))
  loadVideos()
  loadChannels()
}
