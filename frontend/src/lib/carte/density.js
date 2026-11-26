import * as d3 from 'd3'
import { crossingHeatColor } from '../colors.js'

const HEAT_BANDWIDTH = 16
const HEAT_LEVELS = [0.02, 0.05, 0.09, 0.14, 0.2, 0.27, 0.35, 0.44, 0.54, 0.64, 0.74, 0.84, 0.92]
const HEAT_OPACITY = 0.5
const HEAT_MARGIN = 200

function projectedPoints(points, projection) {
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
