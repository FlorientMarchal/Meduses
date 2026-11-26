import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

const flowmapWorker = {
  name: 'flowmap-worker-url',
  enforce: 'pre',
  transform(code, id) {
    if (!id.endsWith('flowpat-layout/workerPool.js')) {
      return null
    }
    return code.replace('new URL(scriptURL, import.meta.url)', "new URL('./worker.js', import.meta.url)")
  },
}

export default defineConfig({
  plugins: [flowmapWorker, svelte()],
  server: { fs: { allow: ['..'] } },
})
