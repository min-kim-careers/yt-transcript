// The saved channels, and the schedule that fetches them
import { toast } from "svelte-sonner"
import { fail, getJson, poll, sendJson } from "./app.svelte.js"

class Sources {
  channels = $state([]) // saved channels for "Fetch channels"
  picking = $state(false) // after Select: tick boxes show, for removing several channels
  picked = $state([]) // links of the ticked channels
  schedule = $state(null) // schedule settings, kept on the server
  chText = $state("") // channel links to add
  chFilter = $state("") // text typed in the Channels filter
  dragging = false // a row is being dragged
  // channels matching the filter, by name or link. Select all, Remove and the top switch only touch these
  chFind = $derived(this.chFilter.trim().toLowerCase())
  chShown = $derived(this.chFind ? this.channels.filter((c) => `${c.name} ${c.url}`.toLowerCase().includes(this.chFind)) : this.channels)
  chPicked = $derived(this.chShown.filter((c) => this.picked.includes(c.url)))
}
export const sources = new Sources()

export const timezones = [...new Set(["Australia/Melbourne", "Asia/Seoul", ...Intl.supportedValuesOf("timeZone")])]

export async function loadChannels() {
  await saving
  const list = await getJson("/api/channels")
  if (sources.dragging) return // would drop the row being dragged
  sources.channels = list.map((c) => ({ ...c, id: c.url })) // the drag library needs an id
  order = sources.channels.map((c) => c.url)
}

export async function loadSchedule() {
  sources.schedule = await getJson("/api/schedule")
}

export async function updateSchedule(fields) {
  const res = await sendJson("/api/schedule", "PATCH", fields)
  if (!res.ok) fail(await res.json().catch(() => ({})), "Couldn't save the schedule")
  loadSchedule()
}

export async function addChannels() {
  const r = await (await sendJson("/api/channels", "POST", { text: sources.chText }, "Add channels")).json()
  const result = `Added ${r.added} · already listed ${r.existing}`
  if (r.rejected.length) toast.warning(result, { description: `Not a channel: ${r.rejected.join(", ")}` })
  else toast.success(result)
  if (!r.rejected.length) sources.chText = ""
  sources.chFilter = "" // so the new ones show
  loadChannels()
  poll() // shows the check of the new ones
}

export async function updateChannel(url, fields) {
  await sendJson("/api/channels", "PATCH", { url, ...fields })
  loadChannels()
}
let order = [] // channel links in the order the server has them
let saving = Promise.resolve() // moves are sent one at a time, so they can't arrive out of order

// after a drag or menu move: tell the server how many places this channel moved
export function saveMove(url) {
  const now = sources.channels.map((c) => c.url)
  const move = now.indexOf(url) - order.indexOf(url)
  order = now
  if (move) saving = saving.then(() => sendJson("/api/channels", "PATCH", { url, move })).catch(() => {})
}

export function moveToEnd(c, top) {
  const rest = sources.channels.filter((x) => x.url !== c.url)
  sources.channels = top ? [c, ...rest] : [...rest, c]
  saveMove(c.url)
}

export async function removeChannel(c) {
  if (!confirm(`Remove ${c.name || c.url}?`)) return
  await fetch(`/api/channels?url=${encodeURIComponent(c.url)}`, { method: "DELETE", headers: { "X-From": "page" } })
  loadChannels()
}

// the switch at the top: every channel shown
export async function switchAll(on) {
  for (const c of sources.chShown.filter((c) => !!c.enabled !== on)) await sendJson("/api/channels", "PATCH", { url: c.url, enabled: on })
  loadChannels()
}

export function stopPicking() {
  sources.picking = false
  sources.picked = []
}

export async function removeSelected() {
  const gone = sources.chPicked
  const what = gone.length > 5 ? `${gone.length} channels` : gone.map((c) => c.name || c.url.split("/")[3]).join(", ")
  if (!confirm(`Remove ${what}? Saved videos and summaries stay.`)) return
  for (const c of gone) await fetch(`/api/channels?url=${encodeURIComponent(c.url)}`, { method: "DELETE", headers: { "X-From": "page" } })
  stopPicking()
  loadChannels()
}
