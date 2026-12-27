import { defineConfig } from 'vite'
import { svelte } from '@sveltejs/vite-plugin-svelte'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [svelte(), tailwindcss()],
  resolve: { alias: { $lib: new URL('./lib', import.meta.url).pathname } }, // shadcn components live in lib/
  // During `pnpm dev`, send /api calls to the FastAPI server
  // (API_URL is set by compose.dev.yaml, where the server is called "api")
  // changeOrigin off: the server compares the page's address with Origin to refuse requests from other websites
  server: {
    proxy: { '/api': { target: process.env.API_URL || 'http://localhost:8000', changeOrigin: false } },
    // other websites can't show this app inside their own page and trick you into clicking it
    headers: { 'X-Frame-Options': 'DENY', 'Content-Security-Policy': "frame-ancestors 'none'" },
  },
})