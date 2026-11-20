import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

// https://vite.dev/config/
// La bibliothèque de flowmaps crée ses workers avec `new URL(variable, import.meta.url)` : Vite ne le repère pas et
// n'embarque pas worker.js dans le build. On réécrit cette ligne à la compilation (sans toucher à la bibliothèque).
const flowmapWorker = {
  name: 'flowmap-worker-url',
  enforce: 'pre',
  transform(code, id) {
    if (!id.endsWith('flowpat-layout/workerPool.js')) return null
    return code.replace('new URL(scriptURL, import.meta.url)', "new URL('./worker.js', import.meta.url)")
  },
}

export default defineConfig({
  plugins: [flowmapWorker, svelte()],
  // La bibliothèque de flowmaps est dans ../flowmap, en dehors du dossier frontend
  server: { fs: { allow: ['..'] } },
})
