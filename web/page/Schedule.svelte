<script>
  // The schedule button beside Fetch channels, and its popup
  import { Popover } from "bits-ui"
  import { Button } from "$lib/ui/button"
  import { Input } from "$lib/ui/input"
  import { Switch } from "$lib/ui/switch"
  import CalendarClock from "@lucide/svelte/icons/calendar-clock"
  import { dayTime } from "../state/text.js"
  import { app, ready } from "../state/app.svelte.js"
  import { sources, loadSchedule, timezones, updateSchedule } from "../state/sources.svelte.js"
</script>

<!-- the schedule: same design as in the job search app, beside the button it presses for you. Seven equal days in one row, and every row ends at the same edges -->
<Popover.Root onOpenChange={(open) => open && loadSchedule()}>
  <Popover.Trigger>
    {#snippet child({ props })}<Button {...props} variant="outline" size="icon" aria-label="Fetch schedule" title="Fetch schedule"><CalendarClock /></Button>{/snippet}
  </Popover.Trigger>
  <Popover.Portal>
    <Popover.Content side="top" align="end" sideOffset={6} collisionPadding={12} class="z-50 max-h-(--bits-popover-content-available-height) w-80 max-w-[calc(100vw-1.5rem)] space-y-2 overflow-auto rounded-xl border bg-popover p-3 font-sans text-sm shadow-lg outline-none">
      {#if sources.schedule}
        <div class="flex items-center justify-between gap-3">
          <p class="text-base font-semibold">{!sources.schedule.enabled ? "The schedule is off" : sources.schedule.next_at ? `Next run ${dayTime(sources.schedule.next_at, sources.schedule.timezone)}` : sources.schedule.days ? "Pick a time" : "Pick at least one day"}</p>
          <Switch aria-label="Run on a schedule" title={sources.schedule.enabled ? "Turn off" : "Turn on"} bind:checked={() => !!sources.schedule.enabled, (enabled) => updateSchedule({ enabled })} />
        </div>
        <div class="grid gap-2">
          <div class="grid grid-cols-7 gap-1">
            {#each ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as name, n}
              {@const on = sources.schedule.days.includes(n)}
              <Button variant={on ? "default" : "outline"} size="sm" class="w-full min-w-0 px-0 {on ? "bg-clip-border" : "text-muted-foreground hover:bg-transparent dark:hover:bg-transparent"}" title={on ? `Don't run on ${name}` : `Run on ${name}`} aria-pressed={on} onclick={() => updateSchedule({ days: on ? sources.schedule.days.replace(n, "") : sources.schedule.days + n })}>{name}</Button>
            {/each}
          </div>
          <Input type="time" class="w-full" aria-label="Time" value={sources.schedule.times[0] ?? ""} onchange={(e) => e.target.value && updateSchedule({ times: [e.target.value] })} />
          <select class="h-8 w-full min-w-0 rounded-lg border border-input bg-card px-2 outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50" title="Timezone" aria-label="Timezone" value={sources.schedule.timezone} onchange={(e) => updateSchedule({ timezone: e.target.value })}>
            {#each timezones as zone}<option value={zone}>{zone.replaceAll("_", " ")}</option>{/each}
            {#if !timezones.includes(sources.schedule.timezone)}<option value={sources.schedule.timezone}>{sources.schedule.timezone}</option>{/if}
          </select>
        </div>
        <!-- what a scheduled run does: name on the left, control on the right, like the first row -->
        {@const can = !!sources.schedule.summarize && app.has.ai}
        <div class="grid gap-1 border-t pt-2 *:flex *:h-8 *:items-center *:justify-between">
          <label title="Most new videos per run. 0 = no limit">Max new
            <Input type="number" min="0" class="w-16" value={sources.schedule.max_new}
              onchange={(e) => (e.target.value ? updateSchedule({ max_new: Math.max(0, Math.round(+e.target.value)) }) : (e.target.value = sources.schedule.max_new))} /></label>
          <label>Summarize <Switch bind:checked={() => !!sources.schedule.summarize && app.has.ai, (on) => (!on || ready("ai")) && updateSchedule({ summarize: on })} /></label>
          <label>Send to GitHub <Switch disabled={!can} bind:checked={() => !!sources.schedule.push && can && app.has.github, (on) => (!on || ready("github")) && updateSchedule({ push: on })} /></label>
          <label title="One email with all the new summaries">Email me <Switch disabled={!can} bind:checked={() => !!sources.schedule.email && can && app.has.email, (on) => (!on || ready("email")) && updateSchedule({ email: on })} /></label>
        </div>
      {/if}
    </Popover.Content>
  </Popover.Portal>
</Popover.Root>
