import * as d3 from 'd3'
import { crossingHeatColor } from '../colors.js'

const HEAT_BANDWIDTH = 16
const HEAT_LEVELS = [0.02, 0.05, 0.09, 0.14, 0.2, 0.27, 0.35, 0.44, 0.54, 0.64, 0.74, 0.84, 0.92]
const HEAT_OPACITY = 0.5
const HEAT_MARGIN = 200

function addMapPositions(crossings, projection) {
  if (crossings.mapProjection !== projection) {
    crossings.mapProjection = projection
    crossings.mapX = []
    crossings.mapY = []
    for (let number = 0; number < crossings.n; number++) {
      const position = projection([crossings.lon[number], crossings.lat[number]])
      crossings.mapX.push(position[0])
      crossings.mapY.push(position[1])
    }
  }
}

export function drawCrossHeat(target, crossings, projection, transform, box) {
  addMapPositions(crossings, projection)
  const width = box.x1 - box.x0
  const height = box.y1 - box.y0

  const pointsOnScreen = []
  for (let number = 0; number < crossings.n; number++) {
    const x = crossings.mapX[number] * transform.k + transform.x - box.x0
    const y = crossings.mapY[number] * transform.k + transform.y - box.y0
    const farAway = x < -HEAT_MARGIN || x > width + HEAT_MARGIN || y < -HEAT_MARGIN || y > height + HEAT_MARGIN
    if (!farAway) {
      pointsOnScreen.push({ x: x, y: y, weight: crossings.w[number] })
    }
  }

  if (pointsOnScreen.length > 0) {
    const density = d3.contourDensity()
      .x(point => point.x)
      .y(point => point.y)
      .weight(point => point.weight)
      .size([width, height])
      .cellSize(2)
      .bandwidth(HEAT_BANDWIDTH)

    const peak = d3.max(density.thresholds(40)(pointsOnScreen), contour => contour.value) || 1
    const levels = HEAT_LEVELS.map(part => part * peak)
    const contours = density.thresholds(levels)(pointsOnScreen)

    target.selectAll('path')
      .data(contours)
      .join('path')
      .attr('d', d3.geoPath())
      .attr('fill', (contour, number) => crossingHeatColor((number + 1) / contours.length))
      .attr('fill-opacity', HEAT_OPACITY)
  }
}
