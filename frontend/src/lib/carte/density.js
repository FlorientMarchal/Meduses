import * as d3 from 'd3'
import { crossingHeatColor } from '../colors.js'

const HEAT_BANDWIDTH = 16
const HEAT_LEVELS = [0.02, 0.05, 0.09, 0.14, 0.2, 0.27, 0.35, 0.44, 0.54, 0.64, 0.74, 0.84, 0.92]
const HEAT_OPACITY = 0.5
const HEAT_MARGIN = 200
const HEAT_BIN = 2

function addMapPositions(crossings, projection) {
  if (crossings.mapProjection !== projection) {
    crossings.mapProjection = projection
    crossings.mapX = new Float32Array(crossings.n)
    crossings.mapY = new Float32Array(crossings.n)
    for (let number = 0; number < crossings.n; number++) {
      const position = projection([crossings.lon[number], crossings.lat[number]])
      crossings.mapX[number] = position[0]
      crossings.mapY[number] = position[1]
    }
  }
}

export function drawCrossHeat(target, crossings, projection, transform, box) {
  addMapPositions(crossings, projection)
  const width = box.x1 - box.x0
  const height = box.y1 - box.y0

  // Les croisements sont d'abord regroupés par case de 2 px : le calcul de densité reçoit ainsi quelques
  // dizaines de milliers de points au lieu de plusieurs millions, pour le même dessin
  const gridWidth = Math.ceil((width + 2 * HEAT_MARGIN) / HEAT_BIN) + 1
  const gridHeight = Math.ceil((height + 2 * HEAT_MARGIN) / HEAT_BIN) + 1
  const grid = new Float64Array(gridWidth * gridHeight)
  const k = transform.k
  const shiftX = transform.x - box.x0 + HEAT_MARGIN
  const shiftY = transform.y - box.y0 + HEAT_MARGIN
  const mapX = crossings.mapX
  const mapY = crossings.mapY
  const weights = crossings.w
  for (let number = 0; number < crossings.n; number++) {
    const column = Math.floor((mapX[number] * k + shiftX) / HEAT_BIN)
    const row = Math.floor((mapY[number] * k + shiftY) / HEAT_BIN)
    if (column >= 0 && column < gridWidth && row >= 0 && row < gridHeight) {
      grid[row * gridWidth + column] += weights[number]
    }
  }
  const pointsOnScreen = []
  for (let row = 0; row < gridHeight; row++) {
    for (let column = 0; column < gridWidth; column++) {
      const weight = grid[row * gridWidth + column]
      if (weight > 0) {
        pointsOnScreen.push({ x: (column + 0.5) * HEAT_BIN - HEAT_MARGIN, y: (row + 0.5) * HEAT_BIN - HEAT_MARGIN, weight: weight })
      }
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
