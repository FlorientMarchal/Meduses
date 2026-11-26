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

// Heatmap temporelle (mois / années) : même échelle que la heatmap des croisements
export const heatCountScale = max => d3.scaleSequentialSqrt(crossingHeatColor).domain([0, max || 1])
export const heatCountGradient = () => gradient(crossingHeatColor)

export const countGradient = () => gradient(t => countColorScale(1)(t))

// Échelle de temps des flowmaps, relevée sur le logo : orange (départ) -> bleu glace (arrivée), même échelle en clair et en sombre
// (ancienne : sombre d3.interpolateLab('#ff7f66', '#cdeaf6')(t) ; clair d3.interpolateViridis(0.75 * (1 - t)))
// Même échelle en clair et en sombre : orange du logo (#ff8068) -> bleu franc, assez soutenu pour se voir sur les deux fonds
// essai : magma tronqué (pêche -> rose -> violet), même échelle en clair et en sombre, cohérente avec les heatmaps
// (essai précédent : d3.interpolateLab('#ff8068', '#2f9cf0')(t))
// (essai précédent : d3.interpolateMagma(0.8 - 0.5 * t), trop proche des heatmaps)
// (essai précédent : citron vert -> vert -> violet : ['#d4f23c', '#2fc47a', '#7a45d6'])
// (essai précédent : jaune -> vert foncé : ['#ffe94d', '#6cc24a', '#1b7a3d'])
// (essai précédent : vert foncé -> jaune : ['#1b7a3d', '#6cc24a', '#ffe94d'], jaune trop pâle en mode clair)
// vert foncé -> vert clair -> ambre, même échelle en clair et en sombre
// (essai écarté : vert -> magenta ['#1fa054', '#9bd13f', '#e0399a'])
const flowScale = d3.piecewise(d3.interpolateLab, ['#1b7a3d', '#8cc63f', '#f59e0b'])
export const flowTimeColor = t => flowScale(t)
export const flowGradient = () => gradient(flowTimeColor)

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

// Échelle de la heatmap des croisements et de la heatmap temporelle : magma (violet -> rose -> pêche),
// sans les extrémités trop sombres ou trop claires, lisible en mode clair comme en mode sombre
export const crossingHeatColor = t => d3.interpolateMagma(0.3 + 0.5 * t)
export const crossingHeatGradient = () => gradient(crossingHeatColor)
