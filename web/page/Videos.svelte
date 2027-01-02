<script>
  // The Videos tab: search, Display, the list and what to do with the ticked ones
  import * as DropdownMenu from "$lib/ui/dropdown-menu"
  import * as Pagination from "$lib/ui/pagination"
  import * as Tabs from "$lib/ui/tabs"
  import { Button } from "$lib/ui/button"
  import { Checkbox } from "$lib/ui/checkbox"
  import { Input } from "$lib/ui/input"
  import { NativeSelect } from "$lib/ui/native-select"
  import Plus from "@lucide/svelte/icons/plus"
  import SlidersHorizontal from "@lucide/svelte/icons/sliders-horizontal"
  import { check, fetchDay, muted, tabBox } from "../state/text.js"
  import { app, summarize } from "../state/app.svelte.js"
  import { library, chKey, copyAll, deleteVideos, goToPage, groupIds, isIrrelevant, isOld, loadVideos, pageSizes, tickGroup, toggle, toggleAll, untickHidden, view } from "../state/library.svelte.js"
  import { sendOptions, spinner } from "./parts.svelte"
</script>

<Tabs.Content value="videos" class={tabBox}>
  <!-- find or add videos. Order and what to hide share one menu, like Todoist's Display -->
  <div class="flex shrink-0 gap-2">
    <Input class="flex-1" placeholder="Search videos" bind:value={library.q} oninput={() => ((library.wantedPage = 1), loadVideos())} />
    <DropdownMenu.Root>
      <DropdownMenu.Trigger>
        {#snippet child({ props })}
          <Button {...props} variant="outline" aria-label="Display">
            <SlidersHorizontal /><span class="hidden sm:inline">Display</span>
            {#if library.hide.old || library.hide.irrelevant}<span class="size-1.5 rounded-full bg-primary" title="Some videos are hidden"></span>{/if}
          </Button>
        {/snippet}
      </DropdownMenu.Trigger>
      <DropdownMenu.Content align="end" class="w-52">
        <DropdownMenu.Label>Order</DropdownMenu.Label>
        <DropdownMenu.RadioGroup bind:value={() => library.sortBy, (by) => ((library.sortBy = by), (library.wantedPage = 1))}>
          <DropdownMenu.RadioItem value="newest">Newest</DropdownMenu.RadioItem>
          <DropdownMenu.RadioItem value="day">By day fetched</DropdownMenu.RadioItem>
          <DropdownMenu.RadioItem value="channel">By day and channel</DropdownMenu.RadioItem>
        </DropdownMenu.RadioGroup>
        <DropdownMenu.Separator />
        <DropdownMenu.Label>Hide</DropdownMenu.Label>
        {#each [["old", "Old", isOld], ["irrelevant", "Irrelevant", isIrrelevant]] as [kind, name, is] (kind)}
          <DropdownMenu.CheckboxItem bind:checked={() => library.hide[kind], (on) => ((library.hide[kind] = on), (library.wantedPage = 1), untickHidden())}>
            {name} <span class={muted}>{library.videos.filter(is).length}</span>
          </DropdownMenu.CheckboxItem>
        {/each}
      </DropdownMenu.Content>
    </DropdownMenu.Root>
    <Button onclick={() => (library.showAdd = true)}><Plus />Add videos</Button>
  </div>
  <!-- act on the ticked videos; with none ticked, the copy buttons take everything listed -->
  <div class="flex min-h-8 shrink-0 flex-wrap items-center gap-x-4 gap-y-2">
    <label class="{check} {muted}">
      <Checkbox bind:checked={() => library.visible.length > 0 && library.visible.every((v) => library.selected.includes(v.id)), toggleAll} />
      {library.selected.length ? `${library.selected.length} selected${library.offPage ? `, ${library.offPage} not on this page` : ""}` : `Select all ${library.visible.length} on this page`}
    </label>
    {#if library.offPage}<Button variant="ghost" size="sm" onclick={() => (library.selected = [])}>Clear</Button>{/if}
    {#if library.selected.length}
      <Button variant="destructive" class="ml-auto sm:order-last sm:ml-0" onclick={() => deleteVideos(library.selected)}>Delete</Button>
    {/if}
    <div class="flex w-full flex-wrap gap-2 sm:ml-auto sm:w-auto">
      {#if library.selected.length || app.job === "summarize"}
        <Button onclick={summarize} disabled={app.running}
          >{#if app.job === "summarize"}{@render spinner()} Summarizing…{:else}Summarize{/if}</Button
        >
      {/if}
      {#if library.selected.length}{@render sendOptions(app.opts.videos, (v) => Object.assign(app.opts.videos, v), true)}{/if}
      <Button variant="ghost" onclick={() => copyAll("summaries", "&summaries=true")} disabled={app.busy === "summaries"}
        >{#if app.busy === "summaries"}{@render spinner()}{/if}{app.copied === "summaries" ? "Copied ✓" : "Copy summaries"}</Button
      >
      <Button variant="ghost" onclick={() => copyAll("copy")} disabled={app.busy === "copy"}
        >{#if app.busy === "copy"}{@render spinner()}{/if}{app.copied === "copy" ? "Copied ✓" : "Copy text"}</Button
      >
    </div>
  </div>
  <ul class="min-h-0 flex-1 overflow-auto border-y *:border-b" bind:this={library.videoList}>
    {#each library.visible as v, i (v.id)}
      {@const day = fetchDay(v)}
      {@const ch = chKey(v)}
      {@const prev = library.visible[i - 1]}
      {#if library.grouped && (!prev || fetchDay(prev) !== day)}
        <li class="flex items-center gap-2 py-2.5">
          <Checkbox bind:checked={() => groupIds(day).every((id) => library.selected.includes(id)), (on) => tickGroup(day, on)} />
          <button class="flex-1 text-left text-sm font-semibold {muted}" onclick={() => toggle(day)}
            >{library.expanded[day] ? "▾" : "▸"} Fetched {day} ({library.counts[day]})</button
          >
        </li>
      {/if}
      {#if library.grouped && library.byChannel && library.expanded[day] && (!prev || chKey(prev) !== ch)}
        <li class="flex items-center gap-2 py-2.5 pl-5">
          <Checkbox bind:checked={() => groupIds(ch).every((id) => library.selected.includes(id)), (on) => tickGroup(ch, on)} />
          <button class="flex-1 text-left text-sm font-medium" onclick={() => toggle(ch)}
            >{library.expanded[ch] ? "▾" : "▸"} {v.channel || "(unknown channel)"} ({library.counts[ch]})</button
          >
        </li>
      {/if}
      {#if !library.grouped || (library.expanded[day] && (!library.byChannel || library.expanded[ch]))}
      <li class="flex items-start gap-2 py-2 {library.grouped ? (library.byChannel ? 'pl-10' : 'pl-5') : ''}">
        <Checkbox class="mt-0.5" aria-label="Select {v.title}" bind:checked={() => library.selected.includes(v.id), (on) => (library.selected = on ? [...library.selected, v.id] : library.selected.filter((id) => id !== v.id))} />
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
      <li class="py-6 text-center text-sm {muted}">{library.videos.length ? "All hidden. Change it in Display" : "No videos found"}</li>
    {/each}
  </ul>
  {#if library.total > pageSizes[library.unit][0]}
    <div class="flex shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 text-sm {muted}">
      {#key library.unit}
        <NativeSelect aria-label="{library.unit} per page" bind:value={() => library.perPage[library.unit], (n) => { library.perPage[library.unit] = n; library.wantedPage = 1 }}>
          {#each pageSizes[library.unit] as n (n)}<option value={n}>{n} {library.unit} per page</option>{/each}
        </NativeSelect>
      {/key}
      <Pagination.Root class="mx-0 w-auto" count={library.total} perPage={library.perPage[library.unit]} bind:page={() => library.page, goToPage}>
        <Pagination.Content>
          <Pagination.Item><Pagination.Previous class="h-10 min-w-10" /></Pagination.Item>
          <Pagination.Item class="px-2 tabular-nums">{library.grouped ? "Days " : ""}{library.from + 1}–{library.to} of {library.total}</Pagination.Item>
          <Pagination.Item><Pagination.Next class="h-10 min-w-10" /></Pagination.Item>
        </Pagination.Content>
      </Pagination.Root>
    </div>
  {/if}
</Tabs.Content>
