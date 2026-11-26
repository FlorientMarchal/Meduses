import * as d3 from 'd3'

export const FLOW_FADE_DAYS = 10

const MERGED_THICKEST = 2

function fadeShare(time) {
  return Math.max(0, 1 - time / FLOW_FADE_DAYS)
}

export function alignStart(nodes, anchor) {
  const list = Object.values(nodes)
  const start = list.find(node => node.role === 'start')
  if (!start || !anchor) return

  const shiftLat = anchor.lat - start.lat
  const shiftLon = anchor.lon - start.lon
  for (const node of list) {
    const share = fadeShare(node.time)
    node.lat += shiftLat * share
    node.lon += shiftLon * share
  }
}

function computeShifts(merged, chain) {
  const starts = []
  for (const entry of chain) {
    const start = entry.graph.nodes.find(node => node.role === 'start')
    if (start && entry.anchor) {
      starts.push({ start, anchor: entry.anchor })
    }
  }

  const shifts = {}

  for (const node of merged.nodes) {
    if (node.role !== 'start') continue

    const closeTo = limit => starts.filter(s =>
      Math.abs(s.start.lat - node.lat) < limit && Math.abs(s.start.lon - node.lon) < limit)
    let near = closeTo(1e-4)
    if (near.length === 0) {
      near = closeTo(0.2)
    }

    if (near.length === 0) {
      shifts[node.id] = [0, 0]
    } else {
      shifts[node.id] = [
        d3.mean(near, s => s.anchor.lat - s.start.lat),
        d3.mean(near, s => s.anchor.lon - s.start.lon),
      ]
    }
  }

  const incoming = {}
  for (const edge of merged.edges) {
    if (!incoming[edge.target]) incoming[edge.target] = []
    incoming[edge.target].push(edge)
  }
  const byTime = [...merged.nodes].sort((a, b) => a.time - b.time)
  for (const node of byTime) {
    if (shifts[node.id]) continue

    let total = 0
    let sumLat = 0
    let sumLon = 0
    for (const edge of incoming[node.id] || []) {
      const parentShift = shifts[edge.source]
      if (!parentShift) continue
      total += edge.trajectories
      sumLat += parentShift[0] * edge.trajectories
      sumLon += parentShift[1] * edge.trajectories
    }
    shifts[node.id] = total > 0 ? [sumLat / total, sumLon / total] : [0, 0]
  }

  return shifts
}

export function scaleMerged(merged, key, chain) {
  const shifts = computeShifts(merged, chain)

  let maxTrajectories = 1
  const incoming = {}
  const outgoing = {}
  for (const edge of merged.edges) {
    maxTrajectories = Math.max(maxTrajectories, edge.trajectories)
    incoming[edge.target] = (incoming[edge.target] || 0) + edge.trajectories
    outgoing[edge.source] = (outgoing[edge.source] || 0) + edge.trajectories
  }
  const factor = MERGED_THICKEST / maxTrajectories

  const nodes = merged.nodes.map(node => {
    const [shiftLat, shiftLon] = shifts[node.id] || [0, 0]
    const share = fadeShare(node.time)
    const traffic = Math.max(incoming[node.id] || 0, outgoing[node.id] || 0)
    return {
      ...node,
      lat: node.lat + shiftLat * share,
      lon: node.lon + shiftLon * share,
      weight: traffic * factor,
    }
  })
  const edges = merged.edges.map(edge => ({ ...edge, weight: edge.trajectories * factor }))

  const times = new Map()
  for (const node of nodes) {
    times.set(String(node.id), node.time)
  }

  return {
    record: 'merged-' + key,
    anchor: null,
    offset: 0,
    times,
    graph: { ...merged, nodes, edges },
  }
}
