import * as d3 from 'd3'

// Longueur approximative d'une flèche à l'écran, en pixels
export function flowLengthPx(flow) {
  let total = 0
  for (let i = 0; i < flow.points.length - 1; i++) {
    const a = flow.points[i].point
    const b = flow.points[i + 1].point
    total += Math.hypot(b[0] - a[0], b[1] - a[1])
  }
  return total
}

// Motif de pointillé d'un tracé dont la longueur vaut 1000.
// Les tronçons de `runs` (entre 0 et 1) sont les parties visibles.
export function dashFor(runs) {
  const parts = []
  let end = 0
  for (const [start, stop] of runs) {
    parts.push((start - end) * 1000, (stop - start) * 1000)
    end = stop
  }
  parts.push(2000)
  return parts
}

export function dashText(parts) {
  return parts.map(v => (v === 2000 ? '2000' : v.toFixed(1))).join(' ')
}

// Transforme la courbe d'une flèche en liste de petits segments droits,
// pour pouvoir en dessiner seulement une partie (voir addRun)
export function curveSamples(flow) {
  if (flow.samples) return flow.samples

  const xs = []
  const ys = []
  const distances = [] // distance parcourue depuis le début de la courbe
  let length = 0

  function addPoint(x, y) {
    if (xs.length > 0) {
      length += Math.hypot(x - xs[xs.length - 1], y - ys[ys.length - 1])
    }
    xs.push(x)
    ys.push(y)
    distances.push(length)
  }

  // d3 "dessine" la courbe dans cet objet, qui enregistre les points au lieu de dessiner
  const recorder = {
    moveTo(x, y) { addPoint(x, y) },
    lineTo(x, y) { addPoint(x, y) },
    closePath() {},
    bezierCurveTo(x1, y1, x2, y2, x, y) {
      const startX = xs[xs.length - 1]
      const startY = ys[ys.length - 1]
      for (let i = 1; i <= 8; i++) {
        const t = i / 8
        const u = 1 - t
        addPoint(
          u * u * u * startX + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * x,
          u * u * u * startY + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t * t * t * y
        )
      }
    },
  }
  d3.line().curve(d3.curveBasis).context(recorder)(flow.points.map(p => p.point))

  flow.samples = { xs, ys, distances, length }
  return flow.samples
}

// Position (indice du segment, x, y) à une certaine distance du début de la courbe
function pointAtDistance(samples, distance, firstIndex) {
  const { xs, ys, distances } = samples
  let i = firstIndex
  while (i < distances.length - 2 && distances[i + 1] < distance) {
    i++
  }
  const segmentLength = distances[i + 1] - distances[i]
  let t = 0
  if (segmentLength > 0) {
    t = Math.min(1, Math.max(0, (distance - distances[i]) / segmentLength))
  }
  return [i, xs[i] + (xs[i + 1] - xs[i]) * t, ys[i] + (ys[i + 1] - ys[i]) * t]
}

// Ajoute au chemin du canvas la partie de la courbe entre `from` et `to` (entre 0 et 1)
export function addRun(context, samples, from, to) {
  if (!(samples.length > 0)) return

  const [firstIndex, x0, y0] = pointAtDistance(samples, from * samples.length, 0)
  const [lastIndex, x1, y1] = pointAtDistance(samples, to * samples.length, firstIndex)

  context.moveTo(x0, y0)
  for (let i = firstIndex + 1; i <= lastIndex; i++) {
    context.lineTo(samples.xs[i], samples.ys[i])
  }
  context.lineTo(x1, y1)
}

// Les épaisseurs sont regroupées par classes (la largeur double tous les 4 pas),
// pour dessiner d'un seul trait toutes les flèches de même épaisseur
export function widthKey(width) {
  return Math.round(Math.log2(Math.max(width, 1e-6)) * 4)
}

export function widthOf(key) {
  return Math.pow(2, key / 4)
}
