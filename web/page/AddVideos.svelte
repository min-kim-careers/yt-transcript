<script>
  // The Add videos popup
  import { Button } from "$lib/ui/button"
  import { Textarea } from "$lib/ui/textarea"
  import X from "@lucide/svelte/icons/x"
  import { app, showModal, startFetch } from "../state/app.svelte.js"
  import { library } from "../state/library.svelte.js"
  import { runOptions, spinner } from "./parts.svelte"

  const runBtn = "w-full sm:w-auto" // full width on a phone
</script>

{#if library.showAdd}
  <dialog
    use:showModal
    onclose={() => (library.showAdd = false)}
    aria-label="Add videos"
    class="m-auto max-h-[85dvh] w-[calc(100%-2rem)] max-w-xl space-y-4 overflow-auto rounded-xl border bg-background p-4 text-foreground backdrop:bg-black/50"
  >
    <div class="flex items-center justify-between">
      <h2 class="font-semibold">Add videos</h2>
      <Button variant="ghost" size="icon-sm" title="Close" onclick={() => (library.showAdd = false)}><X /></Button>
    </div>
    <Textarea autofocus class="h-48 resize-none" aria-label="Video links" bind:value={library.urlText} placeholder="Channel / playlist / video links, any format" />
    {#snippet fetchUrls()}
      <Button class={runBtn} onclick={() => startFetch()} disabled={app.running || !library.urlText.trim()}
        >{#if app.job === "urls"}{@render spinner()} Fetching…{:else}Fetch videos{/if}</Button
      >
    {/snippet}
    {@render runOptions(app.opts.urls, (v) => Object.assign(app.opts.urls, v), fetchUrls)}
  </dialog>
{/if}
