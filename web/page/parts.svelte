<script module>
  // Small pieces of the page that more than one file draws
  import { Checkbox } from "$lib/ui/checkbox"
  import { Input } from "$lib/ui/input"
  import { check, muted } from "../state/text.js"
  import { app, ready } from "../state/app.svelte.js"

  export { runOptions, sendOptions, spinner }
</script>

{#snippet spinner()}
  <span class="inline-block size-3 animate-spin rounded-full border-2 border-current border-t-transparent"></span>
{/snippet}

<!-- bottom of the Channels tab and the Add videos popup: options for that kind of run only. o: the values, set: saves changed ones. Ones that can't work show as off,
     but your choice is kept for when they can. Turning on one that needs a key says so -->
{#snippet runOptions(o, set, runButton, note = "")}
  <!-- phone: Max new beside the note, then the tick boxes together on the left, then the button -->
  <div class="flex shrink-0 flex-wrap items-center justify-end gap-x-3 gap-y-2.5 border-t pt-3 sm:gap-x-4 sm:gap-y-3">
    {#if note}<span class="mr-auto {muted}">{note}</span>{/if}
    <label class="{check} {note ? '' : 'w-full sm:w-auto'}" title="Most new videos per run. 0 = no limit">Max new
      <Input type="number" min="0" class="w-14 sm:w-16" value={o.max_new}
        onchange={(e) => (e.target.value ? set({ max_new: Math.max(0, Math.round(+e.target.value)) }) : (e.target.value = o.max_new))} /></label>
    <div class="flex w-full flex-wrap items-center gap-x-5 gap-y-2 sm:w-auto sm:gap-x-4">
      <label class={check}><Checkbox bind:checked={() => !!o.summarize && app.has.ai, (on) => (!on || ready("ai")) && set({ summarize: on })} />Summarize</label>
      {@render sendOptions(o, set, !!o.summarize)}
    </div>
    <!-- on its own line, so the button is in the same place in both -->
    <div class="flex w-full justify-end pt-1.5 sm:pt-0">{@render runButton()}</div>
  </div>
{/snippet}
{#snippet sendOptions(o, set, summarizing)}
  {@const can = summarizing && app.has.ai}
  <label class="{check} {can ? '' : 'opacity-50'}"><Checkbox aria-label="Send to GitHub" disabled={!can} bind:checked={() => !!o.push && can && app.has.github, (on) => (!on || ready("github")) && set({ push: on })} /><span><span class="hidden sm:inline">Send to{" "}</span>GitHub</span></label>
  <label class="{check} {can ? '' : 'opacity-50'}" title="One email with all the new summaries"><Checkbox disabled={!can} bind:checked={() => !!o.email && can && app.has.email, (on) => (!on || ready("email")) && set({ email: on })} />Email me</label>
{/snippet}
