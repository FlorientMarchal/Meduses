import { FLOW_FADE_DAYS } from './flowAlign.js'

const CELL_SIZE = 0.02
const IGNORED_DAYS = 3

const crossingsCache = new Map()

function cellOf(lon, lat) {
  const column = Math.floor(lon / CELL_SIZE)
  const row = Math.floor(lat / CELL_SIZE)
  return column + ',' + row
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
  const cells = {}
  for (let number = 0; number < segments.length; number++) {
    const segment = segments[number]
    const lonLength = Math.abs(segment.toLon - segment.fromLon)
    const latLength = Math.abs(segment.toLat - segment.fromLat)
    const steps = Math.max(1, Math.ceil(Math.max(lonLength, latLength) / (CELL_SIZE / 2)))
    const cellsAlreadyDone = {}
    for (let step = 0; step <= steps; step++) {
      const lon = segment.fromLon + (segment.toLon - segment.fromLon) * step / steps
      const lat = segment.fromLat + (segment.toLat - segment.fromLat) * step / steps
      const cell = cellOf(lon, lat)
      if (!cellsAlreadyDone[cell]) {
        cellsAlreadyDone[cell] = true
        if (!cells[cell]) {
          cells[cell] = []
        }
        cells[cell].push(number)
      }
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

export function findCrossings(entries) {
  const cacheKey = entries.map(entry => `${entry.record}@${entry.anchor?.lat},${entry.anchor?.lon}`).join(',')
  let result = crossingsCache.get(cacheKey)

  if (result === undefined) {
    const segments = segmentsOfFlowmaps(entries)
    const points = { n: 0, lon: [], lat: [], w: [] }

    const cells = segmentsPerCell(segments)
    for (const cell in cells) {
      const numbers = cells[cell]
      for (let i = 0; i < numbers.length; i++) {
        for (let j = i + 1; j < numbers.length; j++) {
          const first = segments[numbers[i]]
          const second = segments[numbers[j]]
          if (first.record !== second.record) {
            const position = crossingPosition(first, second)
            if (position !== null) {
              const lon = first.fromLon + (first.toLon - first.fromLon) * position
              const lat = first.fromLat + (first.toLat - first.fromLat) * position
              if (cellOf(lon, lat) === cell) {
                points.lon.push(lon)
                points.lat.push(lat)
                points.w.push(first.weight * second.weight)
                points.n++
              }
            }
          }
        }
      }
    }

    result = { points: points }
    crossingsCache.set(cacheKey, result)
    if (crossingsCache.size > 8) {
      crossingsCache.delete(crossingsCache.keys().next().value)
    }
  }
  return result
}
