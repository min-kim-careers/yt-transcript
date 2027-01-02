<script>
  // The Settings popup: keys and the summary prompt
  import { Button } from "$lib/ui/button"
  import { Input } from "$lib/ui/input"
  import { NativeSelect } from "$lib/ui/native-select"
  import { Textarea } from "$lib/ui/textarea"
  import X from "@lucide/svelte/icons/x"
  import { card, muted } from "../state/text.js"
  import { app, showModal } from "../state/app.svelte.js"
  import { prefs, changeKey, closeSettings, resetForm, savePrompt, testEmail } from "../state/prefs.svelte.js"
  import { spinner } from "./parts.svelte"

  const link = "text-primary underline-offset-4 hover:underline"
</script>

<!-- one row in Settings, like shadcn's Item: title and description on the left, what is set and its button on the right -->
{#snippet settingRow(title, about, status, name, toggle)}
  <div class="flex items-center gap-3">
    <div class="min-w-0 flex-1">
      <h3 class="font-medium">{title}</h3>
      <p class={muted}>{about}</p>
    </div>
    {#if status}
      <span class="shrink-0 {muted}">{status}</span>
      <Button variant="outline" size="sm" aria-label="{prefs.editing === name ? 'Cancel' : 'Change'} {title}" onclick={toggle}>{prefs.editing === name ? "Cancel" : "Change"}</Button>
    {/if}
  </div>
{/snippet}

<!-- one key in Settings: its row, and the boxes to enter it (hidden behind "Change" once set) -->
{#snippet keyBox(service, title, about, info, fields, body, ready)}
  <form class="space-y-3" onsubmit={(e) => (e.preventDefault(), changeKey(service, body()))}>
    {@render settingRow(title, about, info.set && `${info.name ?? "On"}${info.end ? ` (…${info.end})` : ""}`, service,
      () => { const was = prefs.editing; resetForm(); prefs.editing = was === service ? "" : service })}
    {#if !info.set || prefs.editing === service}
      {@render fields()}
      <div class="flex items-center justify-between">
        <Button type="submit" disabled={!ready || app.busy === service}>{#if app.busy === service}{@render spinner()} Checking…{:else}Save{/if}</Button>
        {#if (service === "ai" ? prefs.chosen : info).saved}
          <Button variant="destructive" onclick={() => changeKey(service === "ai" ? prefs.aiService : service)}>Remove key</Button>
        {/if}
      </div>
    {:else if service === "email"}
      <Button variant="outline" size="sm" disabled={app.busy === "testEmail"} onclick={testEmail}>{#if app.busy === "testEmail"}{@render spinner()} Sending…{:else}Send test email{/if}</Button>
    {/if}
  </form>
{/snippet}

{#snippet aiFields()}
  {#if !prefs.chosen.set}
    <p class={muted}>Not sure which to pick? Gemini has a free plan.</p>
  {/if}
  <!-- a typed key is cleared when the service changes, so it can't be sent to the wrong one -->
  <NativeSelect class="w-full" aria-label="AI service" bind:value={prefs.aiService} onchange={() => ((prefs.aiKey = ""), (prefs.aiModels = prefs.chosen.models))}>
    {#each prefs.settings.services as s}<option value={s.id}>{s.name}{s.set ? " ✓" : ""}</option>{/each}
  </NativeSelect>
  <div class="flex items-center gap-3">
    <Input type="password" autocomplete="off" class="flex-1" aria-label="AI key" placeholder={prefs.chosen.set ? "Key saved. Paste a new one to replace it" : `Paste your ${prefs.chosen.name} key`} bind:value={prefs.aiKey} />
    <a class={link} href={prefs.chosen.get_key} target="_blank" rel="noreferrer">Get a key</a>
  </div>
  <label class="flex items-center gap-3">Model <Input class="flex-1" autocapitalize="off" bind:value={prefs.aiModels} /></label>
  <p class={muted}>Add a backup model after a comma. Saving runs a tiny test on each.</p>
{/snippet}
{#snippet promptBox()}
  <div class="space-y-3">
    {@render settingRow("Summary prompt", "What the AI looks for in each video.", prefs.prompt.own ? "Yours" : "Default", "prompt",
      () => ((prefs.promptText = prefs.prompt.text), (prefs.editing = prefs.editing === "prompt" ? "" : "prompt")))}
    {#if prefs.editing === "prompt"}
      <p class={muted}>
        Each line under "Fields:" becomes a section. Without "Fields:", the AI's answer is shown as written.
        A "relevant" field decides what gets sent. Without it, everything is.
      </p>
      <Textarea class="h-80" aria-label="Summary prompt" maxlength="10000" bind:value={prefs.promptText} />
      <div class="flex items-center justify-between">
        <Button disabled={!prefs.promptText.trim() || prefs.promptText.trim() === prefs.prompt.text} onclick={() => savePrompt(prefs.promptText)}>Save</Button>
        {#if prefs.prompt.own}
          <Button variant="destructive" onclick={() => savePrompt("")}>Reset to default</Button>
        {/if}
      </div>
    {/if}
  </div>
{/snippet}
{#snippet githubFields()}
  <p class={muted}>An AI assistant can then read your summaries there. A private repo also gets a daily backup.</p>
  <ol class="list-decimal space-y-1 pl-5">
    <li><a class={link} href="https://github.com/new?name=yt-summaries&visibility=private" target="_blank" rel="noreferrer">Create a private repo</a>.</li>
    <li>
      <a class={link} href="https://github.com/settings/personal-access-tokens/new?name=YT+Transcripts&contents=write&expires_in=366" target="_blank" rel="noreferrer">Create a token</a>.
      Choose <b>Only select repositories</b>, pick that repo, then <b>Generate token</b>.
    </li>
    <li>Paste both here and save. This adds a small test file to the repo.</li>
  </ol>
  <Input aria-label="GitHub repo" placeholder="Repo name or link, e.g. you/yt-summaries" autocapitalize="off" bind:value={prefs.githubRepo} />
  <Input type="password" autocomplete="off" aria-label="GitHub token" placeholder="Paste your GitHub token" bind:value={prefs.githubKey} />
  <p class={muted}>The token lasts up to a year.</p>
{/snippet}
{#snippet emailFields()}
  <ol class="list-decimal space-y-1 pl-5">
    <li><a class={link} href="https://myaccount.google.com/signinoptions/two-step-verification" target="_blank" rel="noreferrer">Turn on 2-Step Verification</a>.</li>
    <li><a class={link} href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">Make an app password</a> and paste it here.</li>
  </ol>
  <Input type="email" autocomplete="off" aria-label="Gmail address" placeholder="Gmail address" bind:value={prefs.mailAddress} />
  <Input type="password" autocomplete="off" aria-label="App password" placeholder="App password (16 letters)" bind:value={prefs.mailPassword} />
{/snippet}

{#if prefs.showSettings}
  <dialog
    use:showModal
    onclose={closeSettings}
    aria-label="Settings"
    class="m-auto max-h-[85dvh] w-[calc(100%-2rem)] max-w-xl space-y-4 overflow-auto rounded-xl border bg-background p-4 text-foreground backdrop:bg-black/50"
  >
    <div class="flex items-center justify-between">
      <h2 class="font-semibold">Settings</h2>
      <Button variant="ghost" size="icon-sm" title="Close" onclick={closeSettings}><X /></Button>
    </div>

    <!-- who can open this copy, as it is really set up -->
    <p class="rounded-lg p-3 text-sm {prefs.settings.local_only ? 'bg-success/12 text-success' : 'bg-warning/12 text-warning'}">
      {prefs.settings.local_only ? "Only this computer can open this app." : "Anyone on your Wi-Fi can open this app and change its keys."}
      Never open it to the internet.
    </p>

    <div class="{card} text-sm *:not-first:border-t *:not-first:pt-3">
      {@render keyBox("ai", "AI for summaries", "Use a key just for this app, with a spending limit.", prefs.settings.services.find((s) => s.id === prefs.settings.service), aiFields, () => ({ service: prefs.aiService, key: prefs.aiKey, models: prefs.aiModels }), prefs.aiKey.trim() || prefs.chosen.set)}
      {@render promptBox()}
      {@render keyBox("github", "GitHub upload", "Optional. Use a private repo, or anyone can read your summaries.", prefs.settings.github, githubFields, () => ({ key: prefs.githubKey, repo: prefs.githubRepo }), prefs.githubKey.trim() && prefs.githubRepo.trim())}
      <!-- Gmail set up the same way as in the job search app; test button as in Uptime Kuma's notification settings -->
      {@render keyBox("email", "Email summaries", "Optional. Sent from your Gmail to itself.", prefs.settings.email, emailFields, () => ({ address: prefs.mailAddress, password: prefs.mailPassword }), prefs.mailAddress.trim() && prefs.mailPassword.trim())}
    </div>

    <details class="text-sm {muted}">
      <summary class="cursor-pointer">Keys and privacy</summary>
      <ul class="mt-2 list-disc space-y-1 pl-5">
        <li>Keys are saved unencrypted on the computer running this app.</li>
        <li>Each key is only sent to its own service.</li>
        <li>Your AI service gets full transcripts. Some train on them, mostly on free plans.</li>
        <li>Key stolen? Delete it where you made it, then save a new one here.</li>
      </ul>
    </details>
  </dialog>
{/if}
