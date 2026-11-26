import { projectedPoints } from './density.js'

const CROSS_CELL_PX = 6
const DAY = 86400000

// Trouve le centre (en pixels écran) de la zone où il y a le plus de croisements.
// On range les croisements dans des cases de 6 px, puis on cherche la case dont
// le total (avec ses 8 voisines) est le plus grand.
// `near` ({ x, y, r }) limite la recherche autour d'un clic ; null = toute la carte.
export function findPeak(points, transform, projection, near) {
  projectedPoints(points, projection)

  const cells = {}
  for (let i = 0; i < points.n; i++) {
    const x = transform.x + points.mx[i] * transform.k
    const y = transform.y + points.my[i] * transform.k
    if (near && Math.hypot(x - near.x, y - near.y) > near.r + CROSS_CELL_PX * 2) continue

    const cx = Math.floor(x / CROSS_CELL_PX)
    const cy = Math.floor(y / CROSS_CELL_PX)
    const name = cx + ',' + cy
    if (!cells[name]) cells[name] = { cx, cy, sum: 0 }
    cells[name].sum += points.w[i]
  }

  let best = null
  let bestSum = 0
  for (const name in cells) {
    const { cx, cy } = cells[name]
    const x = (cx + 0.5) * CROSS_CELL_PX
    const y = (cy + 0.5) * CROSS_CELL_PX
    if (near && Math.hypot(x - near.x, y - near.y) > near.r) continue

    let sum = 0
    for (let dx = -1; dx <= 1; dx++) {
      for (let dy = -1; dy <= 1; dy++) {
        const neighbor = cells[(cx + dx) + ',' + (cy + dy)]
        if (neighbor) sum += neighbor.sum
      }
    }
    if (sum > bestSum) {
      bestSum = sum
      best = { x, y }
    }
  }
  return best
}

// Date de l'observation moins `days` jours, en millisecondes (null si pas de date)
export function shiftDate(date, days) {
  const time = Date.parse(date)
  if (Number.isNaN(time)) return null
  return time - Math.round(days) * DAY
}

export function isoDay(milliseconds) {
  return new Date(milliseconds).toISOString().slice(0, 10)
}

export function kmBetween(aLon, aLat, bLon, bLat) {
  const dx = (bLon - aLon) * Math.cos(((aLat + bLat) / 2) * Math.PI / 180)
  return Math.hypot(dx, bLat - aLat) * 111.2
}

// Croisements à moins de radiusKm du point (lon, lat)
function crossingsInside(points, lon, lat, radiusKm) {
  const result = []
  for (let i = 0; i < points.n; i++) {
    if (kmBetween(lon, lat, points.lon[i], points.lat[i]) <= radiusKm) result.push(i)
  }
  return result
}

// Résumé d'une zone de croisements : centre, nombre de croisements, dates, et détail par flowmap
export function buildCrossZone(points, chain, lon0, lat0, radiusKm) {
  // Le centre est la moyenne des croisements de la zone, pondérée
  let members = crossingsInside(points, lon0, lat0, radiusKm)
  let sumW = 0
  let sumLon = 0
  let sumLat = 0
  for (const i of members) {
    sumW += points.w[i]
    sumLon += points.w[i] * points.lon[i]
    sumLat += points.w[i] * points.lat[i]
  }
  const lon = sumW > 0 ? sumLon / sumW : lon0
  const lat = sumW > 0 ? sumLat / sumW : lat0
  members = crossingsInside(points, lon, lat, radiusKm)

  // Par flowmap : le nombre de croisements et la date à laquelle son flux passe là
  // (date de l'observation moins les jours de trajet)
  const perFlowmap = new Map()
  let weight = 0
  let dateMin = Infinity
  let dateMax = -Infinity
  let dateSum = 0
  let dateWeight = 0

  function addCrossing(index, days, w) {
    const ms = shiftDate(chain[index].date, days)
    if (!perFlowmap.has(index)) perFlowmap.set(index, { n: 0, days: 0, ms: 0, w: 0, dated: 0 })
    const item = perFlowmap.get(index)
    item.n++
    item.days += days * w
    item.w += w
    if (ms !== null) {
      item.ms += ms * w
      item.dated += w
      dateMin = Math.min(dateMin, ms)
      dateMax = Math.max(dateMax, ms)
      dateSum += ms * w
      dateWeight += w
    }
  }

  for (const i of members) {
    weight += points.w[i]
    addCrossing(points.ia[i], points.ta[i], points.w[i])
    addCrossing(points.ib[i], points.tb[i], points.w[i])
  }

  const items = []
  for (const [index, item] of perFlowmap) {
    items.push({
      record: chain[index].record,
      species: chain[index].species,
      observation_date: chain[index].date ?? null,
      crossing_date: item.dated > 0 ? isoDay(item.ms / item.dated) : null,
      days_before_observation: +(item.days / item.w).toFixed(1),
      crossings: item.n,
    })
  }
  items.sort((a, b) => b.crossings - a.crossings)

  return {
    lon: +lon.toFixed(5),
    lat: +lat.toFixed(5),
    radius_km: +radiusKm.toFixed(1),
    crossings: members.length,
    weight: +weight.toFixed(3),
    flowmaps: items.length,
    date_mean: dateWeight > 0 ? isoDay(dateSum / dateWeight) : null,
    date_min: dateMin < Infinity ? isoDay(dateMin) : null,
    date_max: dateMax > -Infinity ? isoDay(dateMax) : null,
    items,
  }
}
