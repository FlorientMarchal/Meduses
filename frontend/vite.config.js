import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [svelte()],
  // La bibliothèque de flowmaps est dans ../flowmap, en dehors du dossier frontend
  server: { fs: { allow: ['..'] } },
})
