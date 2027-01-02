<script>
  // The page: what runs by itself, and where each part goes. What they share is in state/
  import { toast } from "svelte-sonner"
  import * as Tabs from "$lib/ui/tabs"
  import { Button } from "$lib/ui/button"
  import { Toaster } from "$lib/ui/sonner"
  import ListVideo from "@lucide/svelte/icons/list-video"
  import SettingsIcon from "@lucide/svelte/icons/settings"
  import Videos from "./page/Videos.svelte"
  import Channels from "./page/Channels.svelte"
  import Log from "./page/Log.svelte"
  import AddVideos from "./page/AddVideos.svelte"
  import Settings from "./page/Settings.svelte"
  import Viewer from "./page/Viewer.svelte"
  import { muted } from "./state/text.js"
  import { app, poll, stopFetch } from "./state/app.svelte.js"
  import { library, loadVideos } from "./state/library.svelte.js"
  import { loadChannels, loadSchedule } from "./state/sources.svelte.js"
  import { openSettings } from "./state/prefs.svelte.js"
  import { spinner } from "./page/parts.svelte"

  const tabBtn = "px-1 sm:px-3 data-active:text-primary!" // !: also while hovered

  $effect(() => {
    try {
      localStorage.setItem("ui", JSON.stringify({ opts: app.opts, sortBy: library.sortBy, hide: library.hide, perPage: library.perPage, expanded: library.expanded, tab: app.tab, seenLog: app.seenLog, dismissed: app.dismissed }))
    } catch {}
  })

  // a problem stays until it is closed or fixed
  $effect(() => {
    const text = app.problem
    if (!text || text === app.dismissed) toast.dismiss("problem")
    else toast.warning(text, { id: "problem", duration: Infinity, closeButton: true, onDismiss: () => app.problem === text && (app.dismissed = text) })
  })

  $effect(() => {
    if (app.tab !== "log" || !app.lastLogId) return
    app.seenLog = app.lastLogId
    if (app.logBox) app.logBox.scrollTop = app.logBox.scrollHeight
  })

  poll() // on page load: show a running job if any, and the log
  loadVideos()
  loadChannels()
  loadSchedule()
</script>

<!-- exactly as tall as the screen: the open tab takes what's left. min-h: a very low window scrolls instead -->
<main class="mx-auto flex h-dvh min-h-140 max-w-4xl flex-col gap-4 p-4 font-sans">
  <div class="flex items-center justify-between">
    <h1 class="text-xl font-bold">YT Transcripts</h1>
    <Button variant="ghost" size="icon" class="size-10 {muted}" title="Settings" aria-label="Settings" onclick={openSettings}><SettingsIcon class="size-5" /></Button>
  </div>

  <section class="flex min-h-0 flex-1 flex-col gap-3">
    <Tabs.Root class="min-h-0 flex-1" bind:value={app.tab}>
      <div class="flex flex-wrap items-center justify-between gap-2">
      <Tabs.List>
        <!-- the main tab: an icon, and bold bright text even when another tab is open -->
        <Tabs.Trigger value="videos" class="{tabBtn} font-bold not-data-active:text-foreground!"><ListVideo />Videos</Tabs.Trigger>
        <Tabs.Trigger value="channels" class={tabBtn}>Channels</Tabs.Trigger>
      </Tabs.List>
      <!-- apart from the rest: it's about the app, not your videos. Stop is here so it can be reached from every tab -->
      <div class="ml-auto flex items-center gap-2">
        {#if app.running}<Button variant="destructive" size="sm" onclick={stopFetch}>{@render spinner()} Stop</Button>{/if}
        <Tabs.List>
          <Tabs.Trigger value="log" class={tabBtn}>
            Log
            {#if app.running}<span class="size-1.5 animate-pulse rounded-full bg-primary" title="Working"></span>
            {:else if app.newError}<span class="size-1.5 rounded-full bg-destructive" title="Something went wrong"></span>{/if}
          </Tabs.Trigger>
        </Tabs.List>
      </div>
      </div>

      <Videos />
      <Channels />
      <Log />
    </Tabs.Root>
  </section>

  <!-- where messages show; showModal moves it into an open popup. Top: clear of the Fetch buttons -->
  <div class="absolute" bind:this={app.messages}><Toaster position="top-center" duration={8000} /></div>

  <AddVideos />
  <Settings />
  <Viewer />
</main>
