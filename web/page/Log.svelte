<script>
  // The Log tab
  import * as Tabs from "$lib/ui/tabs"
  import { Button } from "$lib/ui/button"
  import Check from "@lucide/svelte/icons/check"
  import Copy from "@lucide/svelte/icons/copy"
  import { box, muted, tabBox } from "../state/text.js"
  import { app, clearLog, copy } from "../state/app.svelte.js"
  import { spinner } from "./parts.svelte"

  const logTime = (l) => new Date(l.time * 1000).toLocaleString("sv")
  const logIcons = { info: "•", ok: "✓", warn: "⚠", error: "✗" }
  // one log line as text: a divider for each job's title, else "time icon message"
  const logLine = (l) =>
    l.level === "job"
      ? `── ${l.msg} · ${new Date(l.time * 1000).toLocaleString("en-AU", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} ──`
      : `${logTime(l)}  ${logIcons[l.level] || "•"} ${l.msg}`
  const logColors = {
    job: "mt-3 font-semibold text-primary first:mt-0",
    info: "",
    ok: "text-success",
    warn: "text-warning",
    error: "font-medium text-destructive",
  }
</script>

<Tabs.Content value="log" class={tabBox}>
  {#if app.log.length}
    <div class="flex min-h-7 shrink-0 items-center gap-1 {muted}">
      {#if app.running}{@render spinner()} Working… {app.elapsed}{/if}
      <Button variant="ghost" size="icon-sm" class="ml-auto" title="Copy log" onclick={() => copy(app.log.map(logLine).join("\n"), "log")}
        >{#if app.copied === "log"}<Check />{:else}<Copy />{/if}</Button
      >
      {#if !app.running}<Button variant="ghost" size="sm" onclick={clearLog}>Clear</Button>{/if}
    </div>
    <pre class="{box} min-h-0 flex-1" bind:this={app.logBox}>{#each app.log as l (l.id)}<div class={logColors[l.level]}>{logLine(l)}</div>{/each}</pre>
  {:else}
    <p class={muted}>Nothing logged yet</p>
  {/if}
</Tabs.Content>
