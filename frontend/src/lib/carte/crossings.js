import { FLOW_FADE_DAYS } from './flowAlign.js'

const CELL_SIZE = 0.02
const SKIP_DAYS = 3
const GROUP_KM = 0.5
const KM_PER_DEGREE = 111.2

const cache = new Map()

export function edgeKey(flowmapIndex, source, target) {
  return flowmapIndex + '|' + source + '|' + target
}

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
      segments.push({
        flowmap: index,
        record: entry.record,
        key: edgeKey(index, edge.source, edge.target),
        x0, y0, x1, y1,
        cos,
        km: Math.hypot((x1 - x0) * cos, y1 - y0) * KM_PER_DEGREE,
        weight: edge.weight ?? 1,
        time0: from.time,
        time1: to.time,
        hitsAt: [],
        hitsWith: [],
      })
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
  return { t, u }
}

function groupHits(segment) {
  const order = segment.hitsAt.map((_, i) => i)
  order.sort((a, b) => segment.hitsAt[a] - segment.hitsAt[b] || a - b)

  const maxGap = segment.km > 0 ? GROUP_KM / segment.km : 1
  const groups = []
  let group = null
  for (const i of order) {
    const t = segment.hitsAt[i]
    if (group && t - group.last <= maxGap) {
      group.last = t
      group.sum += t
      group.count++
      group.others.add(segment.hitsWith[i])
    } else {
      group = { last: t, sum: t, count: 1, others: new Set([segment.hitsWith[i]]) }
      groups.push(group)
    }
  }

  return groups.map(g => ({ t: g.sum / g.count, n: 1 + g.others.size }))
}

export function findCrossings(chain, version) {
  const key = version + '|' + chain.map(e => e.record).join(',')
  if (cache.has(key)) return cache.get(key)

  const segments = buildSegments(chain)
  const points = { n: 0, lon: [], lat: [], w: [], ia: [], ib: [], ta: [], tb: [] }

  const cells = segmentsByCell(segments)
  for (const name in cells) {
    const list = cells[name]
    for (let i = 0; i < list.length; i++) {
      for (let j = i + 1; j < list.length; j++) {
        const A = segments[list[i]]
        const B = segments[list[j]]
        if (A.record === B.record) continue

        const hit = intersection(A, B)
        if (hit === null) continue

        const x = A.x0 + (A.x1 - A.x0) * hit.t
        const y = A.y0 + (A.y1 - A.y0) * hit.t
        if (cellName(x, y) !== name) continue

        points.lon.push(x)
        points.lat.push(y)
        points.w.push(A.weight * B.weight)
        points.ia.push(A.flowmap)
        points.ib.push(B.flowmap)
        points.ta.push(A.time0 + (A.time1 - A.time0) * hit.t)
        points.tb.push(B.time0 + (B.time1 - B.time0) * hit.u)
        points.n++

        A.hitsAt.push(hit.t)
        A.hitsWith.push(B.flowmap)
        B.hitsAt.push(hit.u)
        B.hitsWith.push(A.flowmap)
      }
    }
  }

  const profiles = new Map()
  for (const segment of segments) {
    if (segment.hitsAt.length > 0) {
      profiles.set(segment.key, groupHits(segment))
    }
  }

  const result = { key, profiles, points }
  cache.set(key, result)
  if (cache.size > 8) {
    cache.delete(cache.keys().next().value)
  }
  return result
}

export function overlapRuns(hits, lengthPx, minCount, markPx = 6) {
  const half = markPx / Math.max(lengthPx, 1)

  const runsByCount = new Map()
  for (const hit of hits) {
    if (hit.n < minCount) continue
    if (!runsByCount.has(hit.n)) runsByCount.set(hit.n, [])
    runsByCount.get(hit.n).push([Math.max(0, hit.t - half), Math.min(1, hit.t + half)])
  }

  for (const [count, runs] of runsByCount) {
    runs.sort((a, b) => a[0] - b[0])
    const merged = []
    for (const run of runs) {
      const last = merged[merged.length - 1]
      if (last && run[0] <= last[1]) {
        last[1] = Math.max(last[1], run[1])
      } else {
        merged.push([run[0], run[1]])
      }
    }
    runsByCount.set(count, merged)
  }
  return runsByCount
}
