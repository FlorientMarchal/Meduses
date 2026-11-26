import * as d3 from 'd3'
import { arrivalColor, crossingHeatColor } from '../colors.js'

// Les deux cartes de chaleur sont dessinées en pixels écran avec d3.contourDensity :
// chaque point "pèse" autour de lui, et on trace les courbes de niveau de la somme.

const HEAT_BANDWIDTH = 16
const HEAT_LEVELS = [0.02, 0.05, 0.09, 0.14, 0.2, 0.27, 0.35, 0.44, 0.54, 0.64, 0.74, 0.84, 0.92]
const HEAT_OPACITY = 0.5
const HEAT_MARGIN = 200 // les points trop loin de l'écran ne comptent pas

const ARRIVAL_BANDWIDTH = 12
const ARRIVAL_LEVELS = [0.05, 0.3, 0.65]
const ISOLATED_DISTANCE = 24 // un point sans voisin à moins de 24 px est "isolé"
const ISOLATED_RADIUS = 18
const ISOLATED_LEVEL = 0.3

// Position (avant zoom) de chaque croisement. On la calcule une seule fois.
export function projectedPoints(points, projection) {
  if (!points.mx) {
    points.mx = []
    points.my = []
    for (let i = 0; i < points.n; i++) {
      const [x, y] = projection([points.lon[i], points.lat[i]])
      points.mx.push(x)
      points.my.push(y)
    }
  }
  return points
}

// Carte de chaleur des croisements
export function drawCrossHeat(target, crossings, projection, transform, box) {
  const points = projectedPoints(crossings, projection)
  const width = box.x1 - box.x0
  const height = box.y1 - box.y0

  const screenPoints = []
  for (let i = 0; i < points.n; i++) {
    const x = points.mx[i] * transform.k + transform.x - box.x0
    const y = points.my[i] * transform.k + transform.y - box.y0
    const farAway = x < -HEAT_MARGIN || x > width + HEAT_MARGIN || y < -HEAT_MARGIN || y > height + HEAT_MARGIN
    if (!farAway) {
      screenPoints.push({ x, y, w: points.w[i] })
    }
  }
  if (screenPoints.length === 0) return

  const density = d3.contourDensity()
    .x(p => p.x)
    .y(p => p.y)
    .weight(p => p.w)
    .size([width, height])
    .cellSize(2)
    .bandwidth(HEAT_BANDWIDTH)

  // les niveaux sont des parts du maximum de densité
  const peak = d3.max(density.thresholds(40)(screenPoints), c => c.value) || 1
  const levels = HEAT_LEVELS.map(part => part * peak)
  const contours = density.thresholds(levels)(screenPoints)

  target.selectAll('path')
    .data(contours)
    .join('path')
    .attr('d', d3.geoPath())
    .attr('fill', (c, i) => crossingHeatColor((i + 1) / contours.length))
    .attr('fill-opacity', HEAT_OPACITY)
}

// Un point est isolé si aucun autre point n'est à moins de ISOLATED_DISTANCE pixels
function findIsolated(points) {
  // on range les points par cases, pour ne regarder que les voisins proches
  const cells = {}
  for (const p of points) {
    const name = Math.floor(p.x / ISOLATED_DISTANCE) + ',' + Math.floor(p.y / ISOLATED_DISTANCE)
    if (!cells[name]) cells[name] = []
    cells[name].push(p)
  }

  const isolated = []
  for (const p of points) {
    const cx = Math.floor(p.x / ISOLATED_DISTANCE)
    const cy = Math.floor(p.y / ISOLATED_DISTANCE)
    let hasNeighbor = false
    for (let i = cx - 1; i <= cx + 1; i++) {
      for (let j = cy - 1; j <= cy + 1; j++) {
        for (const q of cells[i + ',' + j] || []) {
          if (q !== p && Math.hypot(q.x - p.x, q.y - p.y) < ISOLATED_DISTANCE) {
            hasNeighbor = true
          }
        }
      }
    }
    if (!hasNeighbor) {
      isolated.push(p)
    }
  }
  return isolated
}

// Carte de chaleur des arrivées (les extrémités des flowmaps)
export function drawArrivalShapes(target, chain, projection, transform, box) {
  const width = box.x1 - box.x0
  const height = box.y1 - box.y0

  const points = []
  for (const entry of chain) {
    for (const node of entry.graph.nodes) {
      if (node.role !== 'end') continue
      const [x, y] = transform.apply(projection([node.lon, node.lat]))
      points.push({ x: x - box.x0, y: y - box.y0, w: node.trajectories })
    }
  }

  const isolated = findIsolated(points)
  const isolatedSet = new Set(isolated)
  const grouped = points.filter(p => !isolatedSet.has(p))

  const density = d3.contourDensity()
    .x(p => p.x)
    .y(p => p.y)
    .weight(p => p.w)
    .size([width, height])
    .cellSize(2)
    .bandwidth(ARRIVAL_BANDWIDTH)
  const peak = d3.max(density.thresholds(40)(grouped), c => c.value) || 1

  // le niveau le plus bas est la moitié de l'effet d'un seul point
  const onePoint = d3.contourDensity()
    .x(p => p.x)
    .y(p => p.y)
    .weight(p => p.w)
    .size([200, 200])
    .cellSize(2)
    .bandwidth(ARRIVAL_BANDWIDTH)
  const onePointPeak = d3.max(onePoint.thresholds(30)([{ x: 100, y: 100, w: 1 }]), c => c.value) || 0

  // on enlève les niveaux nuls ou trop proches du précédent
  const allLevels = [0.5 * onePointPeak, ...ARRIVAL_LEVELS.map(part => part * peak)]
  const levels = []
  for (let i = 0; i < allLevels.length; i++) {
    const tooClose = i > 0 && allLevels[i] <= allLevels[i - 1] * 1.05
    if (allLevels[i] > 0 && !tooClose) {
      levels.push(allLevels[i])
    }
  }

  let contours = []
  if (grouped.length > 0) {
    contours = density.thresholds(levels)(grouped)
  }

  target.selectAll('path')
    .data(contours)
    .join('path')
    .attr('d', d3.geoPath())
    .attr('fill', (c, i) => arrivalColor((i + 1) / levels.length))
    .attr('fill-opacity', 0.55)
    .attr('stroke', (c, i) => arrivalColor((i + 1) / levels.length))
    .attr('stroke-width', 0.8)

  target.selectAll('circle')
    .data(isolated)
    .join('circle')
    .attr('cx', p => p.x)
    .attr('cy', p => p.y)
    .attr('r', ISOLATED_RADIUS)
    .attr('fill', arrivalColor(ISOLATED_LEVEL))
    .attr('fill-opacity', 0.55)
}
