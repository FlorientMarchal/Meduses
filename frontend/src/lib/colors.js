import * as d3 from 'd3'

let dark = false

const LIGHT = {
  noData: '#eeeeee',
  fadedPoint: '#888',
  pointStroke: 'rgba(40, 40, 40, 0.45)',
  refStroke: '#000',
  flowmapStroke: '#d62728',
  flowAvailable: '#4338ca',
  flowAvailableHalo: '#ffffff',
  flowMono: '#4b5563',
  flowNeutral: '#c9ced6',
  map: {
    sea: '#cfe3f1',
    land: '#ebf1f5',
    landStroke: '#a9a394',
    border: '#c9c3b3',
    radiusFill: 'rgba(0, 0, 0, 0.05)',
    radiusStroke: '#333',
    hexStroke: '#ffffff',
  },
}

const DARK = {
  noData: '#2f4256',
  fadedPoint: '#5d7388',
  pointStroke: 'rgba(15, 25, 35, 0.6)',
  refStroke: '#e7eef5',
  flowmapStroke: '#ff7f66',
  flowAvailable: '#a5a0ff',
  flowAvailableHalo: '#1b2631',
  flowMono: '#ff7f66',
  flowNeutral: '#6f8ea5',
  map: {
    sea: '#2c3e50',
    land: '#4f7c9d',
    landStroke: '#7fa6c2',
    border: '#6a93b1',
    radiusFill: 'rgba(255, 255, 255, 0.07)',
    radiusStroke: '#d6eaf5',
    hexStroke: '#2c3e50',
  },
}

export const isDark = () => dark

export let NO_DATA = LIGHT.noData
export let FADED_POINT = LIGHT.fadedPoint
export let POINT_STROKE = LIGHT.pointStroke
export let REF_STROKE = LIGHT.refStroke
export let FLOWMAP_STROKE = LIGHT.flowmapStroke
export let FLOW_AVAILABLE = LIGHT.flowAvailable
export let FLOW_AVAILABLE_HALO = LIGHT.flowAvailableHalo
export let FLOW_MONO = LIGHT.flowMono
export let FLOW_NEUTRAL = LIGHT.flowNeutral
export const MAP = { ...LIGHT.map }

export function setDark(value) {
  dark = !!value
  const t = dark ? DARK : LIGHT
  NO_DATA = t.noData
  FADED_POINT = t.fadedPoint
  POINT_STROKE = t.pointStroke
  REF_STROKE = t.refStroke
  FLOWMAP_STROKE = t.flowmapStroke
  FLOW_AVAILABLE = t.flowAvailable
  FLOW_AVAILABLE_HALO = t.flowAvailableHalo
  FLOW_MONO = t.flowMono
  FLOW_NEUTRAL = t.flowNeutral
  Object.assign(MAP, t.map)
}

const SELECTIONS = d3.schemeTableau10
export const selectionColor = i => SELECTIONS[i % SELECTIONS.length]

const soft = (interpolator, t) => dark
  ? interpolator(0.7 - 0.55 * t)
  : interpolator(0.15 + 0.8 * t)

export function countColorScale(max) {
  const interpolator = dark
    ? d3.interpolateRgbBasis(['#6fe0d0', '#9ae6b4', '#faf089', '#fbd38d', '#ff9d76'])
    : d3.interpolateYlGnBu
  return d3.scaleSequentialSqrt(interpolator).domain([0, max || 1])
}

export function categoryColor(by, value, values) {
  if (by === 'month') return soft(d3.interpolateBlues, (value - 1) / 11)
  const span = values.length - 1
  return soft(d3.interpolateGreens, span > 0 ? values.indexOf(value) / span : 0)
}

export function gapColor(gap, windowDays) {
  return dark ? d3.interpolateRdPu(0.35 + 0.5 * (1 - gap / windowDays)) : d3.interpolateRdPu(1 - 0.7 * gap / windowDays)
}

export function pointColorizer({ colorBy, colorValues, maxCount }) {
  const byCount = countColorScale(maxCount)
  return d => {
    if (colorBy === 'year') return categoryColor('year', d.year, colorValues)
    if (colorBy === 'month') return categoryColor('month', d.month, colorValues)
    if (colorBy === 'selection') return selectionColor(d.sel)
    return byCount(d.count)
  }
}

export function gradient(colorAt, steps = 12) {
  const stops = Array.from({ length: steps }, (_, i) => colorAt(i / (steps - 1)))
  return `linear-gradient(to right, ${stops.join(', ')})`
}

export const categoryGradient = by =>
  gradient(t => by === 'month'
    ? soft(d3.interpolateBlues, t)
    : soft(d3.interpolateGreens, t))

export const gapGradient = windowDays => gradient(t => gapColor(windowDays * t, windowDays))

export const heatCountScale = max => d3.scaleSequentialSqrt(crossingHeatColor).domain([0, max || 1])
export const heatCountGradient = () => gradient(crossingHeatColor)

export const countGradient = () => gradient(t => countColorScale(1)(t))

const flowScale = d3.piecewise(d3.interpolateLab, ['#1b7a3d', '#8cc63f', '#f59e0b'])
export const flowTimeColor = t => flowScale(t)
export const flowGradient = () => gradient(flowTimeColor)

export const candidateColor = weight => dark
  ? d3.interpolateYlOrRd(0.2 + 0.55 * Math.sqrt(weight))
  : d3.interpolateYlOrRd(0.35 + 0.65 * Math.sqrt(weight))
export const candidateGradient = () => gradient(candidateColor)

export const arrivalColor = t => dark ? d3.interpolateYlOrRd(0.1 + 0.6 * t) : d3.interpolateYlOrRd(0.15 + 0.8 * t)
export const arrivalGradient = () => gradient(arrivalColor)

export const crossingColor = t => dark
  ? d3.interpolateRgb('#7fd1ff', '#ff5fa2')(t)
  : d3.interpolateBuPu(0.4 + 0.6 * t)
export const crossingGradient = () => gradient(crossingColor)

export const sideColor = side => dark
  ? (side === 'A' ? '#6aa9ff' : '#4ade80')
  : (side === 'A' ? '#2563eb' : '#16a34a')

export const sideTimeColor = (side, t) => {
  const from = side === 'A' ? (dark ? '#4f8df7' : '#1d4ed8') : (dark ? '#2fbf62' : '#15803d')
  const to = dark ? '#ffffff' : (side === 'A' ? '#dbe7fb' : '#d9f2e1')
  return d3.interpolateRgb(from, to)(Math.min(1, Math.max(0, t)))
}
export const duoColor = side => dark
  ? (side === 'A' ? '#6aa9ff' : '#ffa94d')
  : (side === 'A' ? '#2563eb' : '#ea580c')

export const sideGradient = side => gradient(t => sideTimeColor(side, t))

export const crossingHeatColor = t => d3.interpolateMagma(0.3 + 0.5 * t)
export const crossingHeatGradient = () => gradient(crossingHeatColor)
