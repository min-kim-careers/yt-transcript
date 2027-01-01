// What this browser remembers of the page: the tab, options and filters. App.svelte saves it
export let saved = {}
try {
  saved = JSON.parse(localStorage.getItem("ui")) || {}
} catch {}
