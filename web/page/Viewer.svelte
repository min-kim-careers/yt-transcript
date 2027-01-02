<script>
  // The popup that shows one video's summary or text
  import { marked } from "marked"
  import DOMPurify from "dompurify"
  import { Button } from "$lib/ui/button"
  import { NativeSelect } from "$lib/ui/native-select"
  import X from "@lucide/svelte/icons/x"
  import { box, muted } from "../state/text.js"
  import { app, copy, showModal } from "../state/app.svelte.js"
  import { library, deleteVideos } from "../state/library.svelte.js"

  // "rates | worsening | not given | Bloomberg" -> "rates · worsening · Bloomberg"
  const readable = (item) => item.split(" | ").filter((part) => part.trim() && part.trim().toLowerCase() !== "not given").join(" · ") || item
  // a free-form answer (Markdown) -> HTML. Only formatting gets through: no links, images, styles or scripts
  const formatted = (text) => DOMPurify.sanitize(marked.parse(text, { breaks: true }), {
    ALLOWED_TAGS: ["h1", "h2", "h3", "h4", "h5", "h6", "p", "br", "hr", "strong", "em", "del", "ul", "ol", "li", "blockquote", "code", "pre", "table", "thead", "tbody", "tr", "th", "td"],
    ALLOWED_ATTR: [], ALLOW_DATA_ATTR: false, ALLOW_ARIA_ATTR: false,
  })
  // formatted text from a free-form answer
  const prose = "space-y-3 [&_:is(h1,h2,h3,h4,h5,h6)]:font-semibold [&_h1]:text-base [&_h2]:text-base [&_ul]:list-disc [&_ol]:list-decimal [&_:is(ul,ol)]:space-y-1 [&_:is(ul,ol)]:pl-5 [&_blockquote]:border-l-2 [&_blockquote]:pl-3 [&_pre]:overflow-auto [&_:is(th,td)]:border [&_:is(th,td)]:px-2 [&_:is(th,td)]:py-1 [&_th]:text-left"
</script>

{#if library.open}
  <!-- popup over the page; Esc or a click outside closes it too -->
  <dialog
    use:showModal
    onclose={() => (library.open = null)}
    aria-label={library.open.title}
    class="m-auto h-[85dvh] w-[calc(100%-2rem)] max-w-4xl rounded-xl border bg-background p-4 text-foreground backdrop:bg-black/50"
  >
    <div class="flex h-full flex-col gap-3">
      <div class="flex items-start justify-between gap-3">
        <strong>{library.open.title}</strong>
        <Button variant="ghost" size="icon-sm" title="Close" onclick={() => (library.open = null)}><X /></Button>
      </div>
      <div class="flex items-center gap-2">
        <NativeSelect aria-label="Show" bind:value={library.viewMode}>
          <option value="summary" disabled={!library.open.summary}>Summary</option>
          <option value="filtered">Filtered</option>
          <option value="full">Full text</option>
        </NativeSelect>
        <Button onclick={() => copy(library.viewText, "view")}>{app.copied === "view" ? "Copied ✓" : "Copy"}</Button>
        <Button variant="destructive" class="ml-auto" onclick={() => deleteVideos([library.open.id])}>Delete</Button>
      </div>
      {#if library.viewMode === "summary"}
        <!-- headings and bullets, like Recall's summaries. Copy still gives the plain text -->
        <div class="min-h-0 flex-1 space-y-4 overflow-auto rounded-lg bg-muted p-4 text-sm leading-relaxed">
          <div class={muted}>
            <p>{library.open.channel} · {library.open.upload_date}</p>
            {#if library.open.reason || !library.open.relevant}<p>{library.open.relevant ? "Relevant" : "Irrelevant"}{library.open.reason ? `: ${library.open.reason}` : ""}</p>{/if}
          </div>
          {#if library.open.free}<div class={prose}>{@html formatted(library.open.free)}</div>{/if}
          {#each library.open.sections as [label, items]}
            <section>
              <h3 class="font-semibold">{label}</h3>
              {#if items.length === 1}<p>{readable(items[0])}</p>
              {:else}<ul class="list-disc space-y-1 pl-5">{#each items as item}<li>{readable(item)}</li>{/each}</ul>{/if}
            </section>
          {/each}
        </div>
      {:else}
        <pre class="{box} min-h-0 flex-1">{library.viewText}</pre>
      {/if}
    </div>
  </dialog>
{/if}
