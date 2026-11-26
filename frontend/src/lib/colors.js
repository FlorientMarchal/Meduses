import * as d3 from 'd3'

let dark = false

const LIGHT = {
  noData: '#eeeeee',
  fadedPoint: '#888',
  pointStroke: 'rgba(40, 40, 40, 0.45)',
  refStroke: '#000',
  flowmapStroke: '#d62728',
  map: {
    land: '#ebf1f5',
    landStroke: '#a9a394',
    border: '#c9c3b3',
  },
}

const DARK = {
  noData: '#2f4256',
  fadedPoint: '#5d7388',
  pointStroke: 'rgba(15, 25, 35, 0.6)',
  refStroke: '#e7eef5',
  flowmapStroke: '#ff7f66',
  map: {
    land: '#4f7c9d',
    landStroke: '#7fa6c2',
    border: '#6a93b1',
  },
}

export let NO_DATA = LIGHT.noData
export let FADED_POINT = LIGHT.fadedPoint
export let POINT_STROKE = LIGHT.pointStroke
export let REF_STROKE = LIGHT.refStroke
export let FLOWMAP_STROKE = LIGHT.flowmapStroke
export const MAP = { ...LIGHT.map }

export function setDark(value) {
  dark = !!value
  const t = dark ? DARK : LIGHT
  NO_DATA = t.noData
  FADED_POINT = t.fadedPoint
  POINT_STROKE = t.pointStroke
  REF_STROKE = t.refStroke
  FLOWMAP_STROKE = t.flowmapStroke
  Object.assign(MAP, t.map)
}

export function gradient(colorAt, steps = 12) {
  const stops = Array.from({ length: steps }, (_, i) => colorAt(i / (steps - 1)))
  return `linear-gradient(to right, ${stops.join(', ')})`
}

export function countColorScale(max) {
  const interpolator = dark
    ? d3.interpolateRgbBasis(['#6fe0d0', '#9ae6b4', '#faf089', '#fbd38d', '#ff9d76'])
    : d3.interpolateYlGnBu
  return d3.scaleSequentialSqrt(interpolator).domain([0, max || 1])
}
export const countGradient = () => gradient(t => countColorScale(1)(t))

const flowScale = d3.piecewise(d3.interpolateLab, ['#1b7a3d', '#8cc63f', '#f59e0b'])
export const flowTimeColor = t => flowScale(t)
export const flowGradient = () => gradient(flowTimeColor)

export const candidateColor = weight => dark
  ? d3.interpolateYlOrRd(0.2 + 0.55 * Math.sqrt(weight))
  : d3.interpolateYlOrRd(0.35 + 0.65 * Math.sqrt(weight))
export const candidateGradient = () => gradient(candidateColor)

export const crossingHeatColor = t => d3.interpolateMagma(0.3 + 0.5 * t)
export const crossingHeatGradient = () => gradient(crossingHeatColor)

export const heatCountScale = max => d3.scaleSequentialSqrt(crossingHeatColor).domain([0, max || 1])
export const heatCountGradient = () => gradient(crossingHeatColor)
