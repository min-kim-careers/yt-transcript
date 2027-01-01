// Shared class names and dates. Colours are named in app.css: primary = actions, on or picked; destructive = delete or stop
// fetched_at is UTC "2026-11-16 08:15:59" -> local date "2026-11-16"
export const fetchDay = (v) => new Date(v.fetched_at.replace(" ", "T") + "Z").toLocaleDateString("sv")

// unix time -> "Tomorrow 10:00 am", in the given time zone
export function dayTime(at, timeZone) {
  const day = new Date(at * 1000), date = (d) => Date.parse(new Date(d).toLocaleDateString("sv", { timeZone })), days = Math.round((date(day) - date(Date.now())) / 864e5)
  const name = { "-1": "Yesterday", 0: "Today", 1: "Tomorrow" }[days] ?? day.toLocaleDateString("en-AU", { timeZone, ...(Math.abs(days) < 7 ? { weekday: "short" } : { day: "numeric", month: "short" }) })
  return `${name} ${day.toLocaleTimeString("en-AU", { timeZone, hour: "numeric", minute: "2-digit", hour12: true })}`
}

// "2026-12-29" -> "29 Dec", with the year if it isn't this year
export const shortDate = (d) =>
  d ? new Date(d).toLocaleDateString("en-AU", { day: "numeric", month: "short", year: d.startsWith(new Date().getFullYear()) ? undefined : "numeric", timeZone: "UTC" }) : ""

// "2026-12-07" -> "26d", "3mo" or "1y" ago: for phones, like GitHub's short times
export const shortAge = (d) => {
  const t = new Date()
  const days = Math.round((Date.UTC(t.getFullYear(), t.getMonth(), t.getDate()) - new Date(d)) / 864e5)
  return days < 1 ? "today" : days < 31 ? `${days}d` : days < 365 ? `${Math.floor(days / 30.5)}mo` : `${Math.floor(days / 365)}y`
}
export const muted = "text-muted-foreground"
export const box = "whitespace-pre-wrap rounded-lg bg-muted p-3 text-sm overflow-auto"
export const card = "flex flex-col gap-3 rounded-xl border bg-card p-3 sm:p-4" // the panels, and the box in Settings
export const tabBox = card + " min-h-0" // fills the rest of the screen, so every tab is the same height. Lists scroll inside
export const check = "inline-flex items-center gap-2 text-sm whitespace-nowrap" // tick box with its label
