<script>
  import * as d3 from 'd3'
  import { API_URL } from './config.js'
  import { NO_DATA, selectionColor, countColorScale, countGradient, setDark } from './colors.js'

  const API = API_URL
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
    'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

  const CELL_W = 12
  // Colonne des noms de mois (en pixels écran) : elle fait partie de la largeur de la heatmap, donc elle ne dépasse plus
  // à gauche de la carte. Le dessin garde ses unités : LEFT = LABEL_PX converti en unités du dessin
  const LABEL_PX = 46

  let { selections, multiple, onselect, view = null, species = '', yearFirst, yearLast, dark = false, marks = [] } = $props()

  let years = $derived(d3.range(yearFirst, yearLast + 1))
  let counts = $state({})
  let yearCounts = $state({})
  let loaded = $state(false)
  let hoverYear = $state(null)
  let hoverMonth = $state(null)

  let monthMax = $state(0)
  let yearMax = $state(0)
  // Les échelles dépendent du thème (clair / sombre) : elles sont recalculées quand il change
  // `theme` bascule les couleurs du module AVANT que le dessin ne les lise
  let theme = $derived.by(() => { setDark(dark); return dark })
  let monthColor = $derived.by(() => { theme; return countColorScale(monthMax) })
  let yearColor = $derived.by(() => { theme; return countColorScale(yearMax) })

  let request = 0

  async function load(v, sp) {
    request++
    const myRequest = request
    let url = `${API}/calendar?species=${sp}`
    if (v) {
      for (const [key, value] of Object.entries(v)) {
        url += `&${key}=${value}`
      }
    }
    const response = await fetch(url)
    const data = await response.json()
    if (myRequest !== request) return
    const c = {}
    const yc = {}
    for (const d of data) {
      c[`${d.year}-${d.month}`] = d.count
      yc[d.year] = (yc[d.year] || 0) + d.count
    }

    monthMax = d3.max(data, d => d.count) || 1
    yearMax = d3.max(Object.values(yc)) || 1

    counts = c
    yearCounts = yc
    loaded = true
  }

  $effect(() => {
    load(view, species)
  })

  function cellColor(year, m) {
    const n = counts[`${year}-${m}`]
    return n ? monthColor(n) : (theme, NO_DATA)
  }

  function yearCellColor(year) {
    const n = yearCounts[year]
    return n ? yearColor(n) : (theme, NO_DATA)
  }

  let anchorYear = $state(null)
  let anchorMonth = $state(null)
  let dragRect = $state(null)

  function makeRectangle(year, m) {
    let m1 = 1
    let m2 = 12
    if (anchorMonth !== 0) {
      const end = m === 0 ? 12 : m
      m1 = Math.min(anchorMonth, end)
      m2 = Math.max(anchorMonth, end)
    }
    return {
      y1: Math.min(anchorYear, year), y2: Math.max(anchorYear, year),
      m1: m1, m2: m2
    }
  }

  function isSameRectangle(a, b) {
    return a.y1 === b.y1 && a.y2 === b.y2 && a.m1 === b.m1 && a.m2 === b.m2
  }

  let frames = $derived.by(() => {
    if (dragRect === null) return selections
    if (multiple) return [...selections, dragRect]
    return [dragRect]
  })

  // Comparaison : les périodes des deux côtés sont marquées par des cadres colorés (`marks`) et remplacent le cadre
  // noir habituel ; les cases hors de ces périodes restent estompées
  let lit = $derived(marks.length > 0 ? [] : frames)

  function isSelected(year, m) {
    return lit.some(r => year >= r.y1 && year <= r.y2 && m >= r.m1 && m <= r.m2)
  }

  let svgEl = $state()

  // Le dessin est mis à l'échelle de la largeur disponible : pour que les textes (mois, années) aient la même taille
  // que les textes du panneau de gauche (16 px), on convertit cette taille en unités du dessin
  const TEXT_PX = 16
  let unitPx = $state(3.5)
  let LEFT = $derived(LABEL_PX / unitPx)

  // Hauteur d'une ligne de mois : au moins MIN_ROW_PX pixels, même quand la heatmap est étroite
  // (sinon elle s'écrase, car son dessin garde les mêmes proportions que sa largeur)
  // Sur grand écran (projecteur…), on passe à 20 px : assez pour afficher les 12 mois sans qu'ils se touchent
  const MIN_ROW_PX = 14
  const BIG_ROW_PX = 20
  let rowPx = $derived.by(() => {
    const widthPx = unitPx * (years.length * CELL_W) + LABEL_PX // largeur de la heatmap
    const big = Math.min(1, Math.max(0, (widthPx - 1100) / 300)) // 0 en dessous de 1100 px, 1 à partir de 1400 px
    return MIN_ROW_PX + (BIG_ROW_PX - MIN_ROW_PX) * big
  })
  let cellH = $derived(Math.max(3, rowPx / unitPx))
  let monthsH = $derived(12 * cellH)
  let yearRow = $derived(monthsH + 3)

  // Étiquettes : on n'affiche que celles qui tiennent (un mois / une année sur N selon la largeur disponible)
  // jamais moins d'un mois sur deux
  let monthStep = $derived(Math.min(2, Math.max(1, Math.ceil(TEXT_PX * 1.2 / (cellH * unitPx)))))
  // Années : une étiquette (« 2024 » ≈ 3 × TEXT_PX de large) doit tenir dans ses N colonnes. On compte à partir de la dernière
  // année, qui est donc toujours affichée, et les autres sont régulièrement espacées
  let yearStep = $derived(Math.max(1, Math.ceil(TEXT_PX * 3 / (CELL_W * unitPx))))
  let showYear = $derived.by(() => {
    const step = yearStep
    return year => (yearLast - year) % step === 0
  })

  $effect(() => {
    if (!svgEl) return
    const update = () => {
      const w = svgEl.getBoundingClientRect().width
      if (w > LABEL_PX) unitPx = (w - LABEL_PX) / (years.length * CELL_W)
    }
    update()
    const observer = new ResizeObserver(update)
    observer.observe(svgEl)
    return () => observer.disconnect()
  })
  let tip = $state(null)

  function getTipText(year, m) {
    if (m === 0) return `${year} : ${yearCounts[year] || 0} observations`
    return `${MONTHS[m - 1]} ${year} : ${counts[`${year}-${m}`] || 0} observations`
  }

  let box = null

  function measureBox() {
    box = svgEl.getBoundingClientRect()
  }

  function getCellAt(event, clamp) {
    if (box === null) measureBox()
    const viewBox = svgEl.viewBox.baseVal
    const p = {
      x: (event.clientX - box.left) * viewBox.width / box.width,
      y: (event.clientY - box.top) * viewBox.height / box.height
    }

    let i = Math.floor((p.x - LEFT) / CELL_W)
    if (clamp) i = Math.min(years.length - 1, Math.max(0, i))
    if (i < 0 || i >= years.length) return null

    let m = null
    if (p.y >= 0 && p.y < monthsH) m = Math.floor(p.y / cellH) + 1
    else if (p.y >= yearRow - 1.5 && p.y < yearRow + cellH) m = 0
    else if (clamp && p.y >= monthsH) m = 0
    else if (clamp) m = 1
    if (m === null) return null
    return { year: years[i], month: m }
  }

  function onMouseDown(event) {
    measureBox()
    const cell = getCellAt(event, false)
    if (cell === null) return
    event.preventDefault()
    startDrag(cell.year, cell.month)
  }

  function onMouseMove(event) {
    const cell = getCellAt(event, anchorYear !== null)
    if (cell === null) {
      hoverYear = null
      hoverMonth = null
      tip = null
      return
    }
    hoverYear = cell.year
    hoverMonth = cell.month
    moveDrag(cell.year, cell.month)
    tip = { x: event.clientX - box.left, y: event.clientY - box.top, text: getTipText(cell.year, cell.month) }
  }

  function onMouseLeave() {
    if (anchorYear === null) box = null
    hoverYear = null
    hoverMonth = null
    tip = null
  }

  function onWindowMouseMove(event) {
    if (anchorYear === null) return
    if (svgEl.contains(event.target)) return
    const cell = getCellAt(event, true)
    if (cell) moveDrag(cell.year, cell.month)
  }

  function startDrag(year, m) {
    anchorYear = year
    anchorMonth = m
    dragRect = makeRectangle(year, m)
  }

  function moveDrag(year, m) {
    if (anchorYear !== null) dragRect = makeRectangle(year, m)
  }

  function endDrag() {
    if (anchorYear === null) return
    const rect = dragRect
    anchorYear = null
    anchorMonth = null
    dragRect = null

    const single = rect.y1 === rect.y2 && rect.m1 === rect.m2
    const already = selections.some(r => isSameRectangle(r, rect))

    if (multiple) {
      if (already && single) onselect(selections.filter(r => !isSameRectangle(r, rect)))
      else if (already) return
      else onselect([...selections, rect])
    } else {
      if (already && single && selections.length === 1) onselect([])
      else onselect([rect])
    }
  }
</script>

<svelte:window onmouseup={endDrag} onmousemove={onWindowMouseMove} />

{#if loaded}
<div class="wrap">
  <svg bind:this={svgEl} style="font-size: {TEXT_PX / unitPx}px" onmouseenter={measureBox} onmousedown={onMouseDown} onmousemove={onMouseMove} onmouseleave={onMouseLeave} role="presentation" viewBox={`0 0 ${LEFT + years.length * CELL_W} ${yearRow + cellH + 10}`}>
    {#each MONTHS as name, i}
      {#if i % monthStep === monthStep - 1}
        <text x={LEFT - 3} y={i * cellH + cellH - 1} text-anchor="end">{name}</text>
      {/if}
    {/each}
    <text x={LEFT - 3} y={yearRow + cellH - 1} text-anchor="end">Year</text>

    {#each years as year, i}
      {#each MONTHS as name, m}
        <rect
          x={LEFT + i * CELL_W}
          y={m * cellH}
          width={CELL_W - 0.5}
          height={cellH - 0.5}
          fill={cellColor(year, m + 1)}
          fill-opacity={lit.length === 0 || isSelected(year, m + 1) ? 1 : 0.25}
        />
      {/each}

      <rect
        x={LEFT + i * CELL_W}
        y={yearRow}
        width={CELL_W - 0.5}
        height={cellH - 0.5}
        fill={yearCellColor(year)}
        fill-opacity={lit.length === 0 || lit.some(r => year >= r.y1 && year <= r.y2) ? 1 : 0.25}
      />

      {#if year === hoverYear || (showYear(year) && (hoverYear === null || Math.abs(year - hoverYear) >= yearStep))}
        <text x={LEFT + i * CELL_W + (CELL_W - 0.5) / 2} y={yearRow + cellH + 8} text-anchor="middle"
          class:hover={year === hoverYear}>{year}</text>
      {/if}
    {/each}

    {#each marks.length > 0 ? [] : frames as r, i}
      <rect class="frame" style={multiple ? `stroke: ${selectionColor(i)}` : ''}
        x={LEFT + (r.y1 - years[0]) * CELL_W}
        y={(r.m1 - 1) * cellH}
        width={(r.y2 - r.y1 + 1) * CELL_W - 0.5}
        height={(r.m2 - r.m1 + 1) * cellH - 0.5} />
    {/each}

    <!-- Comparaison : un cadre coloré par côté, avec sa lettre -->
    {#each marks as r}
      <rect class="mark" style="stroke: {r.color}" rx="0.8"
        x={LEFT + (r.y1 - years[0]) * CELL_W - 0.3}
        y={(r.m1 - 1) * cellH - 0.3}
        width={(r.y2 - r.y1 + 1) * CELL_W + 0.1}
        height={(r.m2 - r.m1 + 1) * cellH + 0.1} />
    {/each}

    {#if hoverYear !== null}
      <rect class="band" x={LEFT + (hoverYear - years[0]) * CELL_W} y={0}
        width={CELL_W} height={yearRow + cellH} />
      <rect class="band" x={LEFT} y={hoverMonth === 0 ? yearRow : (hoverMonth - 1) * cellH}
        width={years.length * CELL_W} height={cellH} />
    {/if}
  </svg>
  {#if tip}
    <div class="tip" style="left: {tip.x + 12}px; top: {tip.y - 30}px">{tip.text}</div>
  {/if}
  <div class="legend">
    <span class="swatch"><i class="empty"></i>No data</span>
    <span>0</span>
    <div class="bar" style="background: {(theme, countGradient())}"></div>
    <span>{monthMax} obs. / month · {yearMax} obs. / year</span>
  </div>
</div>
{:else}
  <p>Loading…</p>
{/if}

<style>
  .wrap {
    position: relative;
    contain: layout;
  }
  .tip {
    position: absolute;
    pointer-events: none;
    padding: 4px 8px;
    background: rgba(30, 30, 30, 0.9);
    color: #fff;
    font-size: 12px;
    white-space: nowrap;
    z-index: 2;
  }
  .legend {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 4px 8px;
    margin-top: 4px;
    font-size: 16px;
    color: var(--text);
  }
  .swatch {
    display: flex;
    align-items: center;
    gap: 4px;
    margin-right: 8px;
  }
  .swatch i {
    width: 12px;
    height: 12px;
    background: var(--nodata);
    border: 1px solid var(--border);
  }
  .bar {
    width: 140px;
    height: 10px;
  }
  svg {
    display: block;
    overflow: visible;
    width: 100%;
    height: auto;
    fill: var(--text);
    -webkit-user-select: none;
    user-select: none;
  }
  rect {
    cursor: pointer;
  }
  rect.band {
    fill: var(--text);
    fill-opacity: 0.08;
    pointer-events: none;
  }
  text.hover {
    font-weight: bold;
    fill: var(--text);
  }
  rect:hover {
    stroke: var(--text);
    stroke-width: 0.8;
  }
  rect.mark {
    fill: none;
    stroke-width: 1.1;
    pointer-events: none;
  }
  rect.frame {
    fill: none;
    stroke: var(--text);
    stroke-width: 0.8;
    pointer-events: none;
  }
</style>