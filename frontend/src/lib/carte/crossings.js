import { FLOW_FADE_DAYS } from './flowAlign.js'

const CELL_SIZE = 0.02
const IGNORED_DAYS = 3

const crossingsCache = new Map()

// Clé numérique de la case (plus rapide qu'un texte) ; colonne et ligne restent très en dessous de 2^20
function cellOf(lon, lat) {
  const column = Math.floor(lon / CELL_SIZE) + 1048576
  const row = Math.floor(lat / CELL_SIZE) + 1048576
  return column * 2097152 + row
}

function segmentsOfFlowmaps(entries) {
  const segments = []

  for (const entry of entries) {
    const nodeById = {}
    for (const node of entry.graph.nodes) {
      nodeById[node.id] = node
    }

    let latShift = 0
    let lonShift = 0
    const startNode = entry.graph.nodes.find(node => node.role === 'start')
    if (startNode !== undefined && entry.anchor) {
      latShift = entry.anchor.lat - startNode.lat
      lonShift = entry.anchor.lon - startNode.lon
    }

    const placeOfNode = node => {
      let share = 1 - node.time / FLOW_FADE_DAYS
      if (share < 0) {
        share = 0
      }
      return [node.lon + lonShift * share, node.lat + latShift * share]
    }

    for (const edge of entry.graph.edges) {
      const fromNode = nodeById[edge.source]
      const toNode = nodeById[edge.target]
      if (fromNode.time >= IGNORED_DAYS) {
        const fromPlace = placeOfNode(fromNode)
        const toPlace = placeOfNode(toNode)
        const middleLat = (fromPlace[1] + toPlace[1]) / 2
        let weight = 1
        if (edge.weight !== undefined) {
          weight = edge.weight
        }
        segments.push({
          record: entry.record,
          fromLon: fromPlace[0],
          fromLat: fromPlace[1],
          toLon: toPlace[0],
          toLat: toPlace[1],
          lonScale: Math.cos(middleLat * Math.PI / 180),
          weight: weight,
        })
      }
    }
  }
  return segments
}

function segmentsPerCell(segments) {
  const cells = new Map()
  for (let number = 0; number < segments.length; number++) {
    const segment = segments[number]
    const lonLength = Math.abs(segment.toLon - segment.fromLon)
    const latLength = Math.abs(segment.toLat - segment.fromLat)
    const steps = Math.max(1, Math.ceil(Math.max(lonLength, latLength) / (CELL_SIZE / 2)))
    let lastCell = null
    const cellsAlreadyDone = new Set()
    for (let step = 0; step <= steps; step++) {
      const lon = segment.fromLon + (segment.toLon - segment.fromLon) * step / steps
      const lat = segment.fromLat + (segment.toLat - segment.fromLat) * step / steps
      const cell = cellOf(lon, lat)
      if (cell !== lastCell && !cellsAlreadyDone.has(cell)) {
        cellsAlreadyDone.add(cell)
        let list = cells.get(cell)
        if (!list) {
          list = []
          cells.set(cell, list)
        }
        list.push(number)
      }
      lastCell = cell
    }
  }
  return cells
}

// Where the first segment is crossed by the second one, as a share of the first segment (0 to 1), or null
function crossingPosition(first, second) {
  const firstLon = (first.toLon - first.fromLon) * first.lonScale
  const firstLat = first.toLat - first.fromLat
  const secondLon = (second.toLon - second.fromLon) * first.lonScale
  const secondLat = second.toLat - second.fromLat
  const denominator = firstLon * secondLat - firstLat * secondLon

  let position = null
  if (denominator !== 0) {
    const gapLon = (second.fromLon - first.fromLon) * first.lonScale
    const gapLat = second.fromLat - first.fromLat
    const onFirst = (gapLon * secondLat - gapLat * secondLon) / denominator
    const onSecond = (gapLon * firstLat - gapLat * firstLon) / denominator
    if (onFirst >= 0 && onFirst <= 1 && onSecond >= 0 && onSecond <= 1) {
      position = onFirst
    }
  }
  return position
}

function grown(array, size) {
  const bigger = new Float32Array(size)
  bigger.set(array)
  return bigger
}

// Calcul pur (sans cache) : utilisé tel quel dans le worker, ou dans la page si le worker n'est pas disponible
export function computeCrossings(entries) {
  const segments = segmentsOfFlowmaps(entries)
  let capacity = 1 << 16
  let lons = new Float32Array(capacity)
  let lats = new Float32Array(capacity)
  let weights = new Float32Array(capacity)
  let count = 0

  const cells = segmentsPerCell(segments)
  for (const [cell, numbers] of cells) {
    for (let i = 0; i < numbers.length; i++) {
      const first = segments[numbers[i]]
      for (let j = i + 1; j < numbers.length; j++) {
        const second = segments[numbers[j]]
        if (first.record !== second.record) {
          const position = crossingPosition(first, second)
          if (position !== null) {
            const lon = first.fromLon + (first.toLon - first.fromLon) * position
            const lat = first.fromLat + (first.toLat - first.fromLat) * position
            if (cellOf(lon, lat) === cell) {
              if (count === capacity) {
                capacity *= 2
                lons = grown(lons, capacity)
                lats = grown(lats, capacity)
                weights = grown(weights, capacity)
              }
              lons[count] = lon
              lats[count] = lat
              weights[count] = first.weight * second.weight
              count++
            }
          }
        }
      }
    }
  }
  return { n: count, lon: lons.slice(0, count), lat: lats.slice(0, count), w: weights.slice(0, count) }
}

const keyOf = entries => entries.map(entry => `${entry.record}@${entry.anchor?.lat},${entry.anchor?.lon}`).join(',')

// Mémoire : le cache est limité en nombre total de croisements (≈ 20 octets chacun avec leurs positions écran)
const MAX_CACHED_POINTS = 40_000_000

function remember(key, points) {
  crossingsCache.set(key, { points })
  let total = 0
  for (const entry of crossingsCache.values()) {
    total += entry.points.n
  }
  while (total > MAX_CACHED_POINTS && crossingsCache.size > 1) {
    const oldest = crossingsCache.keys().next().value
    total -= crossingsCache.get(oldest).points.n
    crossingsCache.delete(oldest)
  }
}

export function findCrossings(entries) {
  const key = keyOf(entries)
  let result = crossingsCache.get(key)
  if (result === undefined) {
    remember(key, computeCrossings(entries))
    result = crossingsCache.get(key)
  }
  return result
}

// Version qui ne fige pas la page : le calcul se fait dans un worker. Sans worker (ou en cas d'erreur), calcul dans la page.
let worker = null
let workerBroken = false
let nextJob = 0
const jobs = new Map()
const running = new Map()

function startWorker() {
  if (worker || workerBroken || typeof Worker === 'undefined') {
    return worker
  }
  try {
    worker = new Worker(new URL('./crossings.worker.js', import.meta.url), { type: 'module' })
    worker.onmessage = event => {
      const job = jobs.get(event.data.id)
      jobs.delete(event.data.id)
      if (job) {
        event.data.error ? job.reject(new Error(event.data.error)) : job.resolve(event.data.points)
      }
    }
    worker.onerror = () => {
      workerBroken = true
      worker = null
      for (const job of jobs.values()) {
        job.reject(new Error('worker'))
      }
      jobs.clear()
    }
  } catch (e) {
    workerBroken = true
    worker = null
  }
  return worker
}

// Seules les données utiles sont envoyées (copiables sans risque, même si les entrées sont des objets réactifs)
function plainEntries(entries) {
  return entries.map(entry => ({
    record: entry.record,
    anchor: entry.anchor ? { lat: entry.anchor.lat, lon: entry.anchor.lon } : null,
    graph: {
      nodes: entry.graph.nodes.map(node => ({ id: node.id, role: node.role, lat: node.lat, lon: node.lon, time: node.time })),
      edges: entry.graph.edges.map(edge => ({ source: edge.source, target: edge.target, weight: edge.weight })),
    },
  }))
}

export function findCrossingsAsync(entries) {
  const key = keyOf(entries)
  const cached = crossingsCache.get(key)
  if (cached) {
    return Promise.resolve(cached)
  }
  if (running.has(key)) {
    return running.get(key)
  }
  const promise = (async () => {
    let points = null
    if (startWorker()) {
      try {
        points = await new Promise((resolve, reject) => {
          const id = ++nextJob
          jobs.set(id, { resolve, reject })
          worker.postMessage({ id, entries: plainEntries(entries) })
        })
      } catch (e) {
        points = null
      }
    }
    if (!points) {
      points = computeCrossings(entries)
    }
    remember(key, points)
    return crossingsCache.get(key) ?? { points }
  })()
  running.set(key, promise)
  promise.then(() => running.delete(key), () => running.delete(key))
  return promise
}
