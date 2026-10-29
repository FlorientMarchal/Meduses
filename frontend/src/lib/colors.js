// Toutes les couleurs de l'application passent par ce module :
// carte, hexagones, heatmap, légendes et sélections utilisent les mêmes échelles.
import * as d3 from 'd3'

// Thème : toutes les couleurs ci-dessous existent en clair et en sombre (palette sombre dans le ton des
// figures de l'article : fond bleu ardoise, terres bleu acier, flux corail et bleu pâle).
// `setDark(true)` bascule les valeurs ; les composants redessinent ensuite ce qui est déjà affiché.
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

// Couleurs fixes (valeurs « live » : elles changent quand on bascule le thème)
export let NO_DATA = LIGHT.noData
export let FADED_POINT = LIGHT.fadedPoint
export let POINT_STROKE = LIGHT.pointStroke
export let REF_STROKE = LIGHT.refStroke
export let FLOWMAP_STROKE = LIGHT.flowmapStroke
// Anneau des stations qui ont un flowmap (indigo, plus clair en sombre) et son liseré de contraste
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

// Une couleur par sélection (carte, heatmap, puces)
const SELECTIONS = d3.schemeTableau10
export const selectionColor = i => SELECTIONS[i % SELECTIONS.length]

// t ∈ [0, 1] -> couleur, sans les extrémités trop pâles ou trop sombres
const soft = (interpolator, t) => dark
  ? interpolator(0.7 - 0.55 * t) // en sombre, les valeurs fortes sont les plus claires
  : interpolator(0.15 + 0.8 * t)

// Nombre d'observations : même échelle pour les points, les hexagones et la heatmap
export function countColorScale(max) {
  const interpolator = dark
    ? d3.interpolateRgbBasis(['#6fe0d0', '#9ae6b4', '#faf089', '#fbd38d', '#ff9d76'])
    : d3.interpolateYlGnBu
  return d3.scaleSequentialSqrt(interpolator).domain([0, max || 1])
}

// Année ou mois : mois = bleus sur 1..12, année = verts sur la liste des années affichées
export function categoryColor(by, value, values) {
  if (by === 'month') return soft(d3.interpolateBlues, (value - 1) / 11)
  const span = values.length - 1
  return soft(d3.interpolateGreens, span > 0 ? values.indexOf(value) / span : 0)
}

// Écart en jours à la date de référence (voisins)
export function gapColor(gap, windowDays) {
  return dark ? d3.interpolateRdPu(0.35 + 0.5 * (1 - gap / windowDays)) : d3.interpolateRdPu(1 - 0.7 * gap / windowDays)
}

// Couleur d'un point de la carte selon le mode choisi
export function pointColorizer({ colorBy, colorValues, maxCount }) {
  const byCount = countColorScale(maxCount)
  return d => {
    if (colorBy === 'year') return categoryColor('year', d.year, colorValues)
    if (colorBy === 'month') return categoryColor('month', d.month, colorValues)
    if (colorBy === 'selection') return selectionColor(d.sel)
    return byCount(d.count)
  }
}

// Dégradé CSS pour les légendes : colorAt(t) avec t ∈ [0, 1]
export function gradient(colorAt, steps = 12) {
  const stops = Array.from({ length: steps }, (_, i) => colorAt(i / (steps - 1)))
  return `linear-gradient(to right, ${stops.join(', ')})`
}

export const categoryGradient = by =>
  gradient(t => by === 'month'
    ? soft(d3.interpolateBlues, t)
    : soft(d3.interpolateGreens, t))

export const gapGradient = windowDays => gradient(t => gapColor(windowDays * t, windowDays))

export const countGradient = () => gradient(t => countColorScale(1)(t))

// Flowmap : t = 0 au départ (sombre) -> t = 1 à la fin (clair)
// (vert -> violet, comme dans l'exemple de flowmap fourni)
// En sombre : du corail (départ) au bleu pâle (fin), comme dans les figures
export const flowTimeColor = t => dark
  ? d3.interpolateLab('#ff7f66', '#cdeaf6')(t)
  : d3.interpolateViridis(0.75 * (1 - t))
export const flowGradient = () => gradient(flowTimeColor)

// Stations qui pourraient correspondre à un flowmap : plus le flux est fort, plus la teinte est soutenue
// (racine : un flux de quelques trajectoires reste bien visible)
export const candidateColor = weight => dark
  ? d3.interpolateYlOrRd(0.2 + 0.55 * Math.sqrt(weight))
  : d3.interpolateYlOrRd(0.35 + 0.65 * Math.sqrt(weight))
export const candidateGradient = () => gradient(candidateColor)

// Densité des arrivées (extrémités des flux) : du jaune pâle au rouge sombre
export const arrivalColor = t => dark ? d3.interpolateYlOrRd(0.1 + 0.6 * t) : d3.interpolateYlOrRd(0.15 + 0.8 * t)
export const arrivalGradient = () => gradient(arrivalColor)

// Flowmaps en une seule couleur (pour mieux voir les croisements)

// Croisements entre flowmaps : du bleu clair au violet foncé
export const crossingColor = t => dark
  ? d3.interpolateRgb('#7fd1ff', '#ff5fa2')(t)
  : d3.interpolateBuPu(0.4 + 0.6 * t)
export const crossingGradient = () => gradient(crossingColor)

// Comparaison en superposition : une couleur par choix (A, B), choisies pour se mélanger en une troisième
export const sideColor = side => dark
  ? (side === 'A' ? '#6aa9ff' : '#4ade80')
  : (side === 'A' ? '#2563eb' : '#16a34a')

// Temps le long d'un flux en superposition : de la couleur du choix (départ) vers le blanc (fin),
// bleu → blanc pour le premier choix, vert → blanc pour le second. En clair, la fin est un blanc teinté
// (un blanc pur disparaîtrait sur la carte pâle).
export const sideTimeColor = (side, t) => {
  const from = side === 'A' ? (dark ? '#4f8df7' : '#1d4ed8') : (dark ? '#2fbf62' : '#15803d')
  const to = dark ? '#ffffff' : (side === 'A' ? '#dbe7fb' : '#d9f2e1')
  return d3.interpolateRgb(from, to)(Math.min(1, Math.max(0, t)))
}
// Superposition en deux couleurs distinctes (sans échelle de temps) : bleu et orange
export const duoColor = side => dark
  ? (side === 'A' ? '#6aa9ff' : '#ffa94d')
  : (side === 'A' ? '#2563eb' : '#ea580c')

export const sideGradient = side => gradient(t => sideTimeColor(side, t))

// Flux qui ne se croisent pas (quand on colore les croisements) : gris clair

// Heatmap des croisements : du rose pâle au violet très foncé
export const crossingHeatColor = t => dark
  ? d3.interpolateRgbBasis(['#4a3b6b', '#8e4585', '#e0457b', '#ff9e5e', '#ffe08a'])(t)
  : d3.interpolateRdPu(0.2 + 0.8 * t)
export const crossingHeatGradient = () => gradient(crossingHeatColor)
