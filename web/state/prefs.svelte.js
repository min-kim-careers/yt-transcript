// The Settings popup: keys and the summary prompt
import { toast } from "svelte-sonner"
import { app, fail, getJson, poll, sendJson } from "./app.svelte.js"

class Prefs {
  settings = $state(null) // which keys are set (never the keys), loaded when the Settings popup opens
  showSettings = $state(false)
  editing = $state("") // what is being changed in Settings: "ai", "github", "email" or "prompt"
  prompt = $state(null) // summary prompt: { text, own }
  promptText = $state("") // the prompt being edited
  aiService = $state("gemini") // AI service being set up in Settings
  aiKey = $state("")
  aiModels = $state("")
  chosen = $derived(this.settings?.services.find((s) => s.id === this.aiService))
  githubKey = $state("") // typed in Settings, cleared once saved
  githubRepo = $state("")
  mailAddress = $state("")
  mailPassword = $state("")
}
export const prefs = new Prefs()

export async function openSettings() {
  ;[prefs.settings, prefs.prompt] = await Promise.all([getJson("/api/settings"), getJson("/api/prompt")])
  resetForm()
  prefs.showSettings = true
}

// boxes back to what is saved; never keeps a typed key
export function resetForm() {
  prefs.aiKey = prefs.githubKey = prefs.mailPassword = prefs.editing = ""
  prefs.aiService = prefs.settings.service
  prefs.aiModels = prefs.settings.services.find((s) => s.id === prefs.aiService).models
  prefs.githubRepo = prefs.settings.repo
  prefs.mailAddress = prefs.settings.address
}

export function closeSettings() {
  prefs.showSettings = false
  resetForm()
}

// save (body given) or remove a key; service: "github", "email", "ai" (save) or the AI service's id (remove)
export async function changeKey(service, body) {
  if (!body && !confirm("Remove this key from the app?")) return
  app.busy = service
  const res = await sendJson(`/api/settings/${service}`, body ? "PUT" : "DELETE", body, "Settings")
  const r = await res.json().catch(() => ({}))
  app.busy = ""
  if (res.ok) {
    prefs.settings = await getJson("/api/settings")
    resetForm()
    poll() // switches the features that need the key on or off
  }
  if (res.ok) toast.success(r.msg)
  else fail(r)
}

export async function testEmail() {
  app.busy = "testEmail"
  const res = await sendJson("/api/settings/email/test", "POST")
  const r = await res.json().catch(() => ({}))
  app.busy = ""
  if (res.ok) toast.success(r.msg)
  else fail(r)
}

// save the summary prompt; "" goes back to the default
export async function savePrompt(text) {
  if (!text && !confirm("Go back to the default prompt? Yours will be deleted.")) return
  const res = await sendJson("/api/prompt", "PUT", { text })
  const r = await res.json().catch(() => ({}))
  if (res.ok) {
    prefs.prompt = r
    prefs.editing = ""
    toast.success("Saved. Used from the next summary.")
  } else fail(r, "Not saved. The prompt is too long.")
}
