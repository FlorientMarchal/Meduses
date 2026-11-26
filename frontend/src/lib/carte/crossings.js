import { FLOW_FADE_DAYS } from './flowAlign.js'

const CELL_SIZE = 0.02
const SKIP_DAYS = 3

const cache = new Map()

function cellName(x, y) {
  return Math.floor(x / CELL_SIZE) + ',' + Math.floor(y / CELL_SIZE)
}

function buildSegments(chain) {
  const segments = []

  for (let index = 0; index < chain.length; index++) {
    const entry = chain[index]
    const nodes = {}
    for (const node of entry.graph.nodes) {
      nodes[node.id] = node
    }

    let shiftLat = 0
    let shiftLon = 0
    const start = entry.graph.nodes.find(node => node.role === 'start')
    if (start && entry.anchor) {
      shiftLat = entry.anchor.lat - start.lat
      shiftLon = entry.anchor.lon - start.lon
    }
    const position = node => {
      const share = Math.max(0, 1 - node.time / FLOW_FADE_DAYS)
      return [node.lon + shiftLon * share, node.lat + shiftLat * share]
    }

    for (const edge of entry.graph.edges) {
      const from = nodes[edge.source]
      const to = nodes[edge.target]
      if (from.time < SKIP_DAYS) continue

      const [x0, y0] = position(from)
      const [x1, y1] = position(to)
      const cos = Math.cos(((y0 + y1) / 2) * Math.PI / 180)
      segments.push({ record: entry.record, x0, y0, x1, y1, cos, weight: edge.weight ?? 1 })
    }
  }
  return segments
}

function segmentsByCell(segments) {
  const cells = {}
  for (let i = 0; i < segments.length; i++) {
    const s = segments[i]
    const longest = Math.max(Math.abs(s.x1 - s.x0), Math.abs(s.y1 - s.y0))
    const steps = Math.max(1, Math.ceil(longest / (CELL_SIZE / 2)))
    const seen = {}
    for (let k = 0; k <= steps; k++) {
      const name = cellName(s.x0 + (s.x1 - s.x0) * k / steps, s.y0 + (s.y1 - s.y0) * k / steps)
      if (seen[name]) continue
      seen[name] = true
      if (!cells[name]) cells[name] = []
      cells[name].push(i)
    }
  }
  return cells
}

function intersection(A, B) {
  const ax = (A.x1 - A.x0) * A.cos
  const ay = A.y1 - A.y0
  const bx = (B.x1 - B.x0) * A.cos
  const by = B.y1 - B.y0
  const denominator = ax * by - ay * bx
  if (denominator === 0) return null

  const dx = (B.x0 - A.x0) * A.cos
  const dy = B.y0 - A.y0
  const t = (dx * by - dy * bx) / denominator
  const u = (dx * ay - dy * ax) / denominator
  if (t < 0 || t > 1 || u < 0 || u > 1) return null
  return t
}

export function findCrossings(chain) {
  const key = chain.map(e => e.record).join(',')
  if (cache.has(key)) return cache.get(key)

  const segments = buildSegments(chain)
  const points = { n: 0, lon: [], lat: [], w: [] }

  const cells = segmentsByCell(segments)
  for (const name in cells) {
    const list = cells[name]
    for (let i = 0; i < list.length; i++) {
      for (let j = i + 1; j < list.length; j++) {
        const A = segments[list[i]]
        const B = segments[list[j]]
        if (A.record === B.record) continue

        const t = intersection(A, B)
        if (t === null) continue

        const x = A.x0 + (A.x1 - A.x0) * t
        const y = A.y0 + (A.y1 - A.y0) * t
        if (cellName(x, y) !== name) continue

        points.lon.push(x)
        points.lat.push(y)
        points.w.push(A.weight * B.weight)
        points.n++
      }
    }
  }

  const result = { points }
  cache.set(key, result)
  if (cache.size > 8) {
    cache.delete(cache.keys().next().value)
  }
  return result
}
