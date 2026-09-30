<script>
  import * as d3 from 'd3'

  const API = 'http://127.0.0.1:8000/api'
  const MONTHS = ['Jan', 'Fév', 'Mar', 'Avr', 'Mai', 'Juin',
    'Juil', 'Août', 'Sep', 'Oct', 'Nov', 'Déc']

  const CELL_W = 12
  const CELL_H = 3
  const LEFT = 22
  const MONTHS_H = 12 * CELL_H
  const PALETTE = d3.schemeTableau10
  const YEAR_ROW = MONTHS_H + 3

  let { selections, multiple, onselect, bounds, yearFirst, yearLast, neighborCenter = null, neighborRadius = null } = $props()

  let years = $derived(d3.range(yearFirst, yearLast + 1))
  let counts = $state({})
  let yearCounts = $state({})
  let loaded = $state(false)
  let hoverYear = $state(null)
  let hoverMonth = $state(null)

  let monthColor
  let yearColor

  let request = 0

  async function load(b, center, radius) {
    request++
    const myRequest = request

    let url = `${API}/calendar`
    if (center) {
      url += `?center_lat=${center.lat}&center_lon=${center.lon}&radius=${radius}`
    } else if (b) {
      url += `?lat_max=${b.lat_max}&lon_min=${b.lon_min}&lat_min=${b.lat_min}&lon_max=${b.lon_max}`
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

    monthColor = d3.scaleSequentialSqrt(d3.interpolateYlGnBu)
      .domain([0, d3.max(data, d => d.count) || 1])

    yearColor = d3.scaleSequentialSqrt(d3.interpolateYlGnBu)
      .domain([0, d3.max(Object.values(yc)) || 1])

    counts = c
    yearCounts = yc
    loaded = true
  }

  $effect(() => {
    load(bounds, neighborCenter, neighborRadius)
  })

  function cellColor(year, m) {
    const n = counts[`${year}-${m}`]
    return n ? monthColor(n) : '#eeeeee'
  }

  function yearCellColor(year) {
    const n = yearCounts[year]
    return n ? yearColor(n) : '#eeeeee'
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

  function isSelected(year, m) {
    return frames.some(r => year >= r.y1 && year <= r.y2 && m >= r.m1 && m <= r.m2)
  }

  let svgEl = $state()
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
    if (p.y >= 0 && p.y < MONTHS_H) m = Math.floor(p.y / CELL_H) + 1
    else if (p.y >= YEAR_ROW - 1.5 && p.y < YEAR_ROW + CELL_H) m = 0
    else if (clamp && p.y >= MONTHS_H) m = 0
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
  <svg bind:this={svgEl} onmouseenter={measureBox} onmousedown={onMouseDown} onmousemove={onMouseMove} onmouseleave={onMouseLeave} role="presentation" viewBox={`0 0 ${LEFT + years.length * CELL_W} ${YEAR_ROW + CELL_H + 10}`}>
    {#each MONTHS as name, i}
      {#if i % 2 === 1}
        <text x={LEFT - 3} y={i * CELL_H + CELL_H - 1} text-anchor="end">{name}</text>
      {/if}
    {/each}
    <text x={LEFT - 3} y={YEAR_ROW + CELL_H - 1} text-anchor="end">Année</text>

    {#each years as year, i}
      {#each MONTHS as name, m}
        <rect
          x={LEFT + i * CELL_W}
          y={m * CELL_H}
          width={CELL_W - 0.5}
          height={CELL_H - 0.5}
          fill={cellColor(year, m + 1)}
          fill-opacity={frames.length === 0 || isSelected(year, m + 1) ? 1 : 0.25}
        />
      {/each}

      <rect
        x={LEFT + i * CELL_W}
        y={YEAR_ROW}
        width={CELL_W - 0.5}
        height={CELL_H - 0.5}
        fill={yearCellColor(year)}
        fill-opacity={frames.length === 0 || frames.some(r => year >= r.y1 && year <= r.y2) ? 1 : 0.25}
      />

      {#if year % 2 === 0 || year === hoverYear}
        <text x={LEFT + i * CELL_W} y={YEAR_ROW + CELL_H + 8}
          class:hover={year === hoverYear}>{year}</text>
      {/if}
    {/each}

    {#each frames as r, i}
      <rect class="frame" style={multiple ? `stroke: ${PALETTE[i % PALETTE.length]}` : ''}
        x={LEFT + (r.y1 - years[0]) * CELL_W}
        y={(r.m1 - 1) * CELL_H}
        width={(r.y2 - r.y1 + 1) * CELL_W - 0.5}
        height={(r.m2 - r.m1 + 1) * CELL_H - 0.5} />
    {/each}

    {#if hoverYear !== null}
      <rect class="band" x={LEFT + (hoverYear - years[0]) * CELL_W} y={0}
        width={CELL_W} height={YEAR_ROW + CELL_H} />
      <rect class="band" x={LEFT} y={hoverMonth === 0 ? YEAR_ROW : (hoverMonth - 1) * CELL_H}
        width={years.length * CELL_W} height={CELL_H} />
    {/if}
  </svg>
  {#if tip}
    <div class="tip" style="left: {tip.x + 12}px; top: {tip.y - 30}px">{tip.text}</div>
  {/if}
</div>
{:else}
  <p>Chargement…</p>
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
  svg {
    display: block;
    width: 100%;
    height: auto;
    font-size: 4px;
    fill: #555;
    -webkit-user-select: none;
    user-select: none;
  }
  rect {
    cursor: pointer;
  }
  rect.band {
    fill: #000;
    fill-opacity: 0.08;
    pointer-events: none;
  }
  text.hover {
    font-weight: bold;
    fill: #000;
  }
  rect:hover {
    stroke: #000;
    stroke-width: 0.8;
  }
  rect.frame {
    fill: none;
    stroke: #000;
    stroke-width: 0.8;
    pointer-events: none;
  }
</style>