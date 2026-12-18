<script>
  import * as d3 from 'd3'
  import { API_URL } from './config.js'
  import { currentSignal } from './abort.js'
  import { heatCountScale, heatCountGradient } from './colors.js'

  const API = API_URL
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
    'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

  const CELL_W = 12
  const LABEL_PX = 46

  let { selections, onselect, view = null, species = '', yearFirst, yearLast } = $props()

  let years = $derived(d3.range(yearFirst, yearLast + 1))
  let counts = $state({})
  let yearCounts = $state({})
  let loaded = $state(false)
  let tipWidth = $state(0)
  // L'infobulle passe à gauche du curseur quand elle dépasserait le bord droit
  function tipLeft(x) {
    const room = box ? box.width : Infinity
    return x + 12 + tipWidth > room ? Math.max(0, x - 12 - tipWidth) : x + 12
  }
  let hoverYear = $state(null)
  let hoverMonth = $state(null)

  let monthMax = $state(0)
  let yearMax = $state(0)
  let countMax = $derived(Math.max(monthMax, yearMax, 1))
  let countColor = $derived(heatCountScale(countMax))

  let request = 0

  async function load(currentView, speciesName) {
    request++
    const myRequest = request
    let url = `${API}/calendar?species=${encodeURIComponent(speciesName)}`
    if (currentView) {
      for (const [key, value] of Object.entries(currentView)) {
        url += `&${key}=${value}`
      }
    }
    let data
    try {
      const response = await fetch(url, { signal: currentSignal() })
      if (!response.ok) {
        throw new Error(`server error ${response.status}`)
      }
      data = await response.json()
    } catch (e) {
      console.error(e)
      return
    }
    if (myRequest !== request) {
      return
    }
    const monthCounts = {}
    const yearTotals = {}
    for (const row of data) {
      monthCounts[`${row.year}-${row.month}`] = row.count
      yearTotals[row.year] = (yearTotals[row.year] || 0) + row.count
    }

    monthMax = d3.max(data, row => row.count) || 1
    yearMax = d3.max(Object.values(yearTotals)) || 1

    counts = monthCounts
    yearCounts = yearTotals
    loaded = true
  }

  $effect(() => {
    load(view, species)
  })

  function cellColor(year, month) {
    const count = counts[`${year}-${month}`]
    return count ? countColor(count) : 'var(--nodata)'
  }

  function yearCellColor(year) {
    const count = yearCounts[year]
    return count ? countColor(count) : 'var(--nodata)'
  }

  let anchorYear = $state(null)
  let anchorMonth = $state(null)
  let dragRect = $state(null)

  function makeRectangle(year, month) {
    let m1 = 1
    let m2 = 12
    if (anchorMonth !== 0) {
      const end = month === 0 ? 12 : month
      m1 = Math.min(anchorMonth, end)
      m2 = Math.max(anchorMonth, end)
    }
    return {
      y1: Math.min(anchorYear, year), y2: Math.max(anchorYear, year),
      m1: m1, m2: m2
    }
  }

  function isSameRectangle(first, second) {
    return first.y1 === second.y1 && first.y2 === second.y2 && first.m1 === second.m1 && first.m2 === second.m2
  }

  let frames = $derived.by(() => {
    if (dragRect === null) {
      return selections
    }
    return [dragRect]
  })

  function isSelected(year, month) {
    return frames.some(frame => year >= frame.y1 && year <= frame.y2 && month >= frame.m1 && month <= frame.m2)
  }

  let svgEl = $state()

  const TEXT_PX = 16
  let unitPx = $state(3.5)
  let LEFT = $derived(LABEL_PX / unitPx)

  const MIN_ROW_PX = 14
  const BIG_ROW_PX = 20
  let rowPx = $derived.by(() => {
    const widthPx = unitPx * (years.length * CELL_W) + LABEL_PX
    const big = Math.min(1, Math.max(0, (widthPx - 1100) / 300))
    return MIN_ROW_PX + (BIG_ROW_PX - MIN_ROW_PX) * big
  })
  let cellH = $derived(Math.max(3, rowPx / unitPx))
  let monthsH = $derived(12 * cellH)
  let yearRow = $derived(monthsH + 3)

  let monthStep = $derived(Math.min(2, Math.max(1, Math.ceil(TEXT_PX * 1.2 / (cellH * unitPx)))))
  let yearStep = $derived(Math.max(1, Math.ceil(TEXT_PX * 3 / (CELL_W * unitPx))))
  let showYear = $derived.by(() => {
    const step = yearStep
    return year => (yearLast - year) % step === 0
  })

  $effect(() => {
    if (!svgEl) {
      return
    }
    const update = () => {
      const width = svgEl.getBoundingClientRect().width
      if (width > LABEL_PX) {
        unitPx = (width - LABEL_PX) / (years.length * CELL_W)
      }
    }
    update()
    const observer = new ResizeObserver(update)
    observer.observe(svgEl)
    return () => observer.disconnect()
  })
  let tip = $state(null)

  function getTipText(year, month) {
    if (month === 0) {
      return `${year} : ${yearCounts[year] || 0} observations`
    }
    return `${MONTHS[month - 1]} ${year} : ${counts[`${year}-${month}`] || 0} observations`
  }

  let box = null

  function measureBox() {
    box = svgEl.getBoundingClientRect()
  }

  function getCellAt(event, clamp) {
    if (box === null) {
      measureBox()
    }
    const viewBox = svgEl.viewBox.baseVal
    const position = {
      x: (event.clientX - box.left) * viewBox.width / box.width,
      y: (event.clientY - box.top) * viewBox.height / box.height
    }

    let yearIndex = Math.floor((position.x - LEFT) / CELL_W)
    if (clamp) {
      yearIndex = Math.min(years.length - 1, Math.max(0, yearIndex))
    }
    if (yearIndex < 0 || yearIndex >= years.length) {
      return null
    }

    let month = null
    if (position.y >= 0 && position.y < monthsH) {
      month = Math.floor(position.y / cellH) + 1
    } else if (position.y >= yearRow - 1.5 && position.y < yearRow + cellH) {
      month = 0
    } else if (clamp && position.y >= monthsH) {
      month = 0
    } else if (clamp) {
      month = 1
    }
    if (month === null) {
      return null
    }
    return { year: years[yearIndex], month: month }
  }

  function onMouseDown(event) {
    measureBox()
    const cell = getCellAt(event, false)
    if (cell === null) {
      return
    }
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
    if (anchorYear === null) {
      box = null
    }
    hoverYear = null
    hoverMonth = null
    tip = null
  }

  function onWindowMouseMove(event) {
    if (anchorYear === null) {
      return
    }
    if (svgEl.contains(event.target)) {
      return
    }
    const cell = getCellAt(event, true)
    if (cell) {
      moveDrag(cell.year, cell.month)
    }
  }

  function startDrag(year, month) {
    anchorYear = year
    anchorMonth = month
    dragRect = makeRectangle(year, month)
  }

  function moveDrag(year, month) {
    if (anchorYear !== null) {
      dragRect = makeRectangle(year, month)
    }
  }

  function endDrag() {
    if (anchorYear === null) {
      return
    }
    const rect = dragRect
    anchorYear = null
    anchorMonth = null
    dragRect = null

    const single = rect.y1 === rect.y2 && rect.m1 === rect.m2
    const already = selections.some(selection => isSameRectangle(selection, rect))

    if (already && single && selections.length === 1) {
      onselect([])
    } else {
      onselect([rect])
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
      {#each MONTHS as _, monthIndex}
        <rect
          x={LEFT + i * CELL_W}
          y={monthIndex * cellH}
          width={CELL_W - 0.5}
          height={cellH - 0.5}
          fill={cellColor(year, monthIndex + 1)}
          fill-opacity={frames.length === 0 || isSelected(year, monthIndex + 1) ? 1 : 0.25}
        />
      {/each}

      <rect
        x={LEFT + i * CELL_W}
        y={yearRow}
        width={CELL_W - 0.5}
        height={cellH - 0.5}
        fill={yearCellColor(year)}
        fill-opacity={frames.length === 0 || frames.some(frame => year >= frame.y1 && year <= frame.y2) ? 1 : 0.25}
      />

      {#if year === hoverYear || (showYear(year) && (hoverYear === null || Math.abs(year - hoverYear) >= yearStep))}
        <text x={LEFT + i * CELL_W + (CELL_W - 0.5) / 2} y={yearRow + cellH + 8} text-anchor="middle"
          class:hover={year === hoverYear}>{year}</text>
      {/if}
    {/each}

    {#each frames as r}
      <rect class="frame"
        x={LEFT + (r.y1 - years[0]) * CELL_W}
        y={(r.m1 - 1) * cellH}
        width={(r.y2 - r.y1 + 1) * CELL_W - 0.5}
        height={(r.m2 - r.m1 + 1) * cellH - 0.5} />
    {/each}

    {#if hoverYear !== null}
      <rect class="band" x={LEFT + (hoverYear - years[0]) * CELL_W} y={0}
        width={CELL_W} height={yearRow + cellH} />
      <rect class="band" x={LEFT} y={hoverMonth === 0 ? yearRow : (hoverMonth - 1) * cellH}
        width={years.length * CELL_W} height={cellH} />
    {/if}
  </svg>
  {#if tip}
    <div class="tip" bind:clientWidth={tipWidth} style="left: {tipLeft(tip.x)}px; top: {tip.y - 30}px">{tip.text}</div>
  {/if}
  <div class="legend">
    <span class="swatch"><i class="empty"></i>No data</span>
    <span>0</span>
    <div class="bar" style="background: {heatCountGradient()}"></div>
    <span>{countMax} obs.</span>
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
  svg rect:not(.band):not(.frame) { transition: fill-opacity 0.2s; }
  svg:hover rect:not(.band):not(.frame) { fill-opacity: 1; }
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
  rect.frame {
    fill: none;
    stroke: var(--text);
    stroke-width: 0.8;
    pointer-events: none;
  }
</style>
