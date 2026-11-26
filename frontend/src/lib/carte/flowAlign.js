import * as d3 from 'd3'

export const FLOW_FADE_DAYS = 10

const THICKEST_FLOW = 2

function remainingShift(time) {
  const share = 1 - time / FLOW_FADE_DAYS
  if (share < 0) {
    return 0
  }
  return share
}

export function alignStart(nodes, station) {
  const allNodes = Object.values(nodes)
  const startNode = allNodes.find(node => node.role === 'start')

  if (startNode !== undefined && station) {
    const latShift = station.lat - startNode.lat
    const lonShift = station.lon - startNode.lon
    for (const node of allNodes) {
      const share = remainingShift(node.time)
      node.lat = node.lat + latShift * share
      node.lon = node.lon + lonShift * share
    }
  }
}

function shiftOfEachNode(merged, entries) {
  const originalStarts = []
  for (const entry of entries) {
    const startNode = entry.graph.nodes.find(node => node.role === 'start')
    if (startNode !== undefined && entry.anchor) {
      originalStarts.push({ startNode: startNode, station: entry.anchor })
    }
  }

  const shifts = {}

  for (const node of merged.nodes) {
    if (node.role === 'start') {
      let closeStarts = originalStarts.filter(original =>
        Math.abs(original.startNode.lat - node.lat) < 0.0001 && Math.abs(original.startNode.lon - node.lon) < 0.0001)
      if (closeStarts.length === 0) {
        closeStarts = originalStarts.filter(original =>
          Math.abs(original.startNode.lat - node.lat) < 0.2 && Math.abs(original.startNode.lon - node.lon) < 0.2)
      }

      if (closeStarts.length === 0) {
        shifts[node.id] = [0, 0]
      } else {
        const latShift = d3.mean(closeStarts, original => original.station.lat - original.startNode.lat)
        const lonShift = d3.mean(closeStarts, original => original.station.lon - original.startNode.lon)
        shifts[node.id] = [latShift, lonShift]
      }
    }
  }

  const flowsArriving = {}
  for (const edge of merged.edges) {
    if (flowsArriving[edge.target] === undefined) {
      flowsArriving[edge.target] = []
    }
    flowsArriving[edge.target].push(edge)
  }

  const nodesByTime = [...merged.nodes].sort((first, second) => first.time - second.time)
  for (const node of nodesByTime) {
    if (shifts[node.id] === undefined) {
      let trajectories = 0
      let latSum = 0
      let lonSum = 0
      const arriving = flowsArriving[node.id] || []
      for (const edge of arriving) {
        const parentShift = shifts[edge.source]
        if (parentShift) {
          trajectories = trajectories + edge.trajectories
          latSum = latSum + parentShift[0] * edge.trajectories
          lonSum = lonSum + parentShift[1] * edge.trajectories
        }
      }

      if (trajectories > 0) {
        shifts[node.id] = [latSum / trajectories, lonSum / trajectories]
      } else {
        shifts[node.id] = [0, 0]
      }
    }
  }

  return shifts
}

export function scaleMerged(merged, key, entries) {
  const shifts = shiftOfEachNode(merged, entries)

  let biggestFlow = 1
  const entering = {}
  const leaving = {}
  for (const edge of merged.edges) {
    biggestFlow = Math.max(biggestFlow, edge.trajectories)
    entering[edge.target] = (entering[edge.target] || 0) + edge.trajectories
    leaving[edge.source] = (leaving[edge.source] || 0) + edge.trajectories
  }
  const pixelsPerTrajectory = THICKEST_FLOW / biggestFlow

  const nodes = merged.nodes.map(node => {
    const shift = shifts[node.id] || [0, 0]
    const share = remainingShift(node.time)
    const traffic = Math.max(entering[node.id] || 0, leaving[node.id] || 0)
    return {
      ...node,
      lat: node.lat + shift[0] * share,
      lon: node.lon + shift[1] * share,
      weight: traffic * pixelsPerTrajectory,
    }
  })
  const edges = merged.edges.map(edge => ({ ...edge, weight: edge.trajectories * pixelsPerTrajectory }))

  const nodeTimes = new Map()
  for (const node of nodes) {
    nodeTimes.set(String(node.id), node.time)
  }

  return {
    record: 'merged-' + key,
    anchor: null,
    offset: 0,
    times: nodeTimes,
    graph: { ...merged, nodes: nodes, edges: edges },
  }
}
