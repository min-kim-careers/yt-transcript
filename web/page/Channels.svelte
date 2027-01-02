<script>
  // The Channels tab: the table, adding channels and fetching them by hand
  import { flip } from "svelte/animate"
  import { dragHandle, dragHandleZone } from "svelte-dnd-action"
  import * as DropdownMenu from "$lib/ui/dropdown-menu"
  import * as Table from "$lib/ui/table"
  import * as Tabs from "$lib/ui/tabs"
  import { Button } from "$lib/ui/button"
  import { Checkbox } from "$lib/ui/checkbox"
  import { Input } from "$lib/ui/input"
  import { Switch } from "$lib/ui/switch"
  import { Textarea } from "$lib/ui/textarea"
  import Ellipsis from "@lucide/svelte/icons/ellipsis"
  import GripVertical from "@lucide/svelte/icons/grip-vertical"
  import MoveVertical from "@lucide/svelte/icons/move-vertical"
  import Schedule from "./Schedule.svelte"
  import { muted, shortAge, shortDate, tabBox } from "../state/text.js"
  import { app, startFetch } from "../state/app.svelte.js"
  import { sources, addChannels, moveToEnd, removeChannel, removeSelected, saveMove, stopPicking, switchAll, updateChannel } from "../state/sources.svelte.js"
  import { runOptions, spinner } from "./parts.svelte"

  // unix time -> "today, 12:00 pm", "yesterday, 12:00 pm" or "Tue 29 Dec, 12:00 pm", in this browser's time zone
  function whenText(time) {
    const d = new Date(time * 1000), yesterday = new Date(app.now)
    yesterday.setDate(yesterday.getDate() - 1)
    const day = d.toDateString() === new Date(app.now).toDateString() ? "today"
      : d.toDateString() === yesterday.toDateString() ? "yesterday"
      : d.toLocaleDateString("en-AU", { weekday: "short", day: "numeric", month: "short" })
    return `${day}, ${d.toLocaleTimeString("en-AU", { hour: "numeric", minute: "2-digit" })}`
  }
  // Channels table. Phone: handle (or tick), number, name, latest, switch, menu. Wider: also relevant
  const chRow = "grid items-center gap-x-2 px-2 sm:gap-x-3 grid-cols-[1.75rem_1.25rem_minmax(0,1fr)_3rem_2rem_1.75rem] sm:grid-cols-[1.75rem_1.5rem_minmax(0,1fr)_7rem_6rem_5rem_1.75rem]"
  const chHead = `h-auto p-0 font-normal ${muted}`
  const chNum = `p-0 text-right tabular-nums ${muted}`
</script>

<Tabs.Content value="channels" class={tabBox}>
  <div class="flex shrink-0 items-center gap-2">
    <Input type="search" class="min-w-0 flex-1" bind:value={sources.chFilter} placeholder="Filter channels" aria-label="Filter channels"
      onkeydown={(e) => e.key === "Escape" && (sources.chFilter = "")} />
    {#if sources.picking}
      <Button variant="destructive" disabled={app.running || !sources.chPicked.length} onclick={removeSelected}>Remove</Button>
      <Button variant="outline" onclick={stopPicking}>Cancel</Button>
    {:else}
      <Button variant="outline" title="Select channels to remove" disabled={!sources.chShown.length} onclick={() => (sources.picking = true)}>Select</Button>
    {/if}
  </div>
  <div class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border">
  <div class="min-h-0 flex-1 overflow-auto *:data-[slot=table-container]:overflow-visible">
    <!-- laid out like Feedly's sources table: name, then facts. The switch sets whether a channel is fetched. Drag the handle on the left, the rest is in the ⋯ menu.
         Select (as in Apple Mail) puts tick boxes where the handles are and hides the switches, only for removing several. Keyboard: Enter on the handle, arrows, Enter.
         tbody and tr are plain tags because dragging can't be attached to a component -->
    <Table.Root class="block">
      <Table.Header class="sticky top-0 z-10 block bg-card">
        <Table.Row class="{chRow} h-9 hover:bg-transparent">
          {#if sources.picking}
            <Table.Head class="{chHead} flex justify-center">
              <Checkbox title="Select all" aria-label="Select all" disabled={!sources.chShown.length} bind:checked={() => sources.chShown.length > 0 && sources.chPicked.length === sources.chShown.length, (on) => (sources.picked = on ? sources.chShown.map((c) => c.url) : [])} bind:indeterminate={() => sources.chPicked.length > 0 && sources.chPicked.length < sources.chShown.length, () => {}} />
            </Table.Head>
          {:else}
            <Table.Head class="{chHead} flex justify-center {sources.chFind ? 'invisible' : ''}" title="Drag to reorder" aria-label="Reorder"><MoveVertical class="size-4 opacity-60" /></Table.Head>
          {/if}
          <Table.Head class="{chHead} col-span-2 whitespace-nowrap sm:col-span-1 sm:col-start-3">
            {sources.picking ? `${sources.chPicked.length} selected` : `${sources.chShown.length} channels`}
          </Table.Head>
          <Table.Head class="{chHead} text-right" title="Upload date of the newest video found">Latest</Table.Head>
          <Table.Head class="{chHead} hidden text-right sm:block" title="Summaries the AI marked relevant">Relevant</Table.Head>
          <Table.Head class="{chHead} flex items-center justify-center">
            {#if !sources.picking}<Switch class="after:-inset-x-2" title="Fetch all" aria-label="Fetch all channels" disabled={!sources.chShown.length} bind:checked={() => sources.chShown.length > 0 && sources.chShown.every((c) => c.enabled), switchAll} />{/if}
          </Table.Head>
        </Table.Row>
      </Table.Header>
      <tbody
        class="block"
        aria-label="Channels"
        use:dragHandleZone={{ items: sources.chShown, dragDisabled: !!sources.chFind || sources.picking, flipDurationMs: 150, dropTargetStyle: {}, zoneTabIndex: -1 }}
        onconsider={(e) => ((sources.dragging = true), (sources.channels = e.detail.items))}
        onfinalize={(e) => ((sources.dragging = false), (sources.channels = e.detail.items), saveMove(e.detail.info.id))}
      >
      {#each sources.chShown as c (c.id)}
        <tr class="{chRow} group h-9 border-b bg-card text-sm hover:bg-muted" aria-label={c.name || c.url} animate:flip={{ duration: 150 }}>
          <Table.Cell class="p-0">
            {#if sources.picking}
            <span class="flex h-9 items-center justify-center">
              <Checkbox aria-label="Select {c.name || c.url}" bind:checked={() => sources.picked.includes(c.url), (on) => (sources.picked = on ? [...sources.picked, c.url] : sources.picked.filter((u) => u !== c.url))} />
            </span>
            {:else}
            <!-- hidden while filtering: a place among only some rows means nothing -->
            <span use:dragHandle class="flex h-9 items-center justify-center {muted} {sources.chFind ? 'invisible' : ''}" title="Drag to reorder. Top channels are fetched first" aria-label="Move {c.name || c.url}">
              <GripVertical class="size-4 opacity-60" />
            </span>
            {/if}
          </Table.Cell>
          <!-- place in the full list, also while filtering -->
          <Table.Cell class="p-0 text-center tabular-nums {muted}">{sources.channels.findIndex((x) => x.id === c.id) + 1}</Table.Cell>
          <Table.Cell class="flex items-center gap-2 p-0">
            <a class="min-w-0 truncate hover:underline {c.enabled ? '' : 'opacity-50'}" href={c.url} target="_blank">{c.name || c.url.split("/")[3]}</a>
            <!-- nothing if it works -->
            {#if c.status === "failed"}<span class="shrink-0 text-xs text-destructive">✗ {c.note || "Couldn't open it"}</span>
            {:else if !c.status}<span class="flex shrink-0 items-center gap-1 text-xs {muted}">{#if app.checking}{@render spinner()} Checking…{:else}Not checked yet{/if}</span>{/if}
          </Table.Cell>
          <!-- phone: how long ago, with the full date for screen readers -->
          <Table.Cell class="{chNum} relative">
            {#if c.latest}<span class="sm:hidden" aria-hidden="true">{shortAge(c.latest)}</span><span class="sr-only sm:not-sr-only">{shortDate(c.latest)}</span>{:else}–{/if}
          </Table.Cell>
          <Table.Cell class="{chNum} hidden sm:block">{c.summarised ? `${c.relevant} of ${c.summarised}` : "–"}</Table.Cell>
          <Table.Cell class="flex items-center justify-center p-0">{#if !sources.picking}<Switch class="after:-inset-x-2" title="Fetch new videos" aria-label="Fetch {c.name || c.url}" bind:checked={() => !!c.enabled, (on) => updateChannel(c.url, { enabled: on })} />{/if}</Table.Cell>
          <Table.Cell class="p-0">
          <DropdownMenu.Root>
            <DropdownMenu.Trigger>
              {#snippet child({ props })}
                <Button {...props} variant="ghost" size="icon-sm" class="{muted} pointer-fine:opacity-0 pointer-fine:group-hover:opacity-100 pointer-fine:focus-visible:opacity-100 pointer-fine:aria-expanded:opacity-100" aria-label="More"><Ellipsis /></Button>
              {/snippet}
            </DropdownMenu.Trigger>
            <DropdownMenu.Content align="end" class="w-auto">
              <DropdownMenu.Item disabled={c.id === sources.channels[0]?.id} onSelect={() => moveToEnd(c, true)}>Move to top</DropdownMenu.Item>
              <DropdownMenu.Item disabled={c.id === sources.channels.at(-1)?.id} onSelect={() => moveToEnd(c, false)}>Move to bottom</DropdownMenu.Item>
              <DropdownMenu.Item variant="destructive" onSelect={() => removeChannel(c)}>Remove</DropdownMenu.Item>
            </DropdownMenu.Content>
          </DropdownMenu.Root>
          </Table.Cell>
        </tr>
      {/each}
      </tbody>
    </Table.Root>
    {#if sources.chFind && !sources.chShown.length}<p class="p-3 text-sm {muted}">No matches</p>{/if}
  </div>
  <div class="flex shrink-0 justify-between gap-3 border-t px-2 py-1 text-xs tabular-nums {muted}">
    <span class="min-w-0 truncate">{#if app.lastFetch}{app.lastFetch.name === "run_failed" ? "Last fetch had a problem" : "Last fetched"} {whenText(app.lastFetch.time)}{/if}</span>
    <span class="shrink-0">{sources.channels.filter((c) => c.enabled).length} of {sources.channels.length} <span class="hidden sm:inline">channels</span> {sources.schedule?.enabled ? "scheduled" : "active · schedule off"}</span>
  </div>
  </div>
  <div class="flex flex-wrap items-start gap-2">
    <Textarea class="max-h-20 min-h-8 flex-1 resize-none py-1" rows="1" bind:value={sources.chText} placeholder="Add channel links / @handles" />
    <Button variant="outline" onclick={addChannels} disabled={!sources.chText.trim()}>Add</Button>
  </div>
  {#snippet fetchChannels()}
      <div class="flex w-full items-center gap-2 sm:w-auto">
        <Schedule />
        <Button class="flex-1" onclick={() => startFetch(true)} disabled={app.running}
          >{#if app.job === "channels"}{@render spinner()} Fetching…{:else}Fetch channels{/if}</Button
        >
      </div>
  {/snippet}
  {@render runOptions(app.opts.channels, (v) => Object.assign(app.opts.channels, v), fetchChannels, "Manual fetch")}
</Tabs.Content>
