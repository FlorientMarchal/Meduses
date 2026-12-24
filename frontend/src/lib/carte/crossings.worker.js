import { computeCrossings } from './crossings.js'

self.onmessage = event => {
  const { id, entries } = event.data
  try {
    const points = computeCrossings(entries)
    self.postMessage({ id, points }, [points.lon.buffer, points.lat.buffer, points.w.buffer])
  } catch (e) {
    self.postMessage({ id, error: String(e?.message ?? e) })
  }
}
