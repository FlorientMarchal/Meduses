<script>
  import { onMount, untrack } from 'svelte'
  import * as d3 from 'd3'
  import { feature, mesh } from 'topojson-client'
  import worldTopo from 'world-atlas/countries-50m.json'

  const API = 'http://127.0.0.1:8000/api'
  const BOUNDS = { type: 'MultiPoint', coordinates: [[-10, 28], [41, 48.5]] }
  const RADIUS = 2.6
  const RADIUS_MAX = 9
  const STROKE = 0.5

  let { showHex = false, showTips = false, colorBy = null, colorValues = [], selectionLabels = [], ranges = '',
      view = $bindable(null), species = '', neighborMode = false, radius = 50, windowDays = 30, refDate = null,
      focus = $bindable(null) } = $props()

  let wrapperEl = $state()
  let svgEl = $state()
  let tip = $state(null)
  let hovered = null
  let detailCache = new Map()

  // Clic sur un point : il devient le centre des voisins
  function onPointClick(event, p) {
    if (neighborMode) focus = p.d
  }

  function drawRadius(center) {
    if (center === null) {
      neighborLayer.attr('d', null)
      return
    }
    const circle = d3.geoCircle().center([center.lon, center.lat]).radius(radius / 111.2)
    neighborLayer.attr('d', path(circle()))
  }

  function onPointMove(event, p) {
    if (!showTips) return
    const d = p.d
    const [x, y] = d3.pointer(event, wrapperEl)
    if (d !== hovered) {
      hovered = d
      loadStationDetail(d)
    }
    const detail = detailCache.get(`${d.id}|${ranges}`)
    tip = { x, y, count: d.count, name: detail ? detail.station_id : '', lines: detail ? detail.lines : [] }
  }

  function onPointLeave() {
    hovered = null
    tip = null
  }

  async function loadStationDetail(d) {
    const key = `${d.id}|${ranges}`
    if (detailCache.has(key)) return
    const response = await fetch(`${API}/station/${d.id}?ranges=${ranges}&species=${species}`)
    const detail = await response.json()
    const counts = colorBy === 'month' ? detail.by_month : detail.by_year
    detail.lines = Object.entries(counts).map(([k, n]) => `${colorBy === 'month' ? MONTHS[k - 1] : k} : ${n}`)
    detailCache.set(key, detail)
    if (hovered === d && tip) tip = { ...tip, name: detail.station_id, lines: detail.lines }
  }

  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
    'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

  const PALETTE = d3.schemeTableau10

  function valueName(v) {
    return colorBy === 'month' ? MONTHS[v - 1] : v
  }

  function selectionColor(i) {
    return PALETTE[i % PALETTE.length]
  }

  function scaleInterpolator() {
    return colorBy === 'month' ? d3.interpolateBlues : d3.interpolateGreens
  }

  function valueColor(v) {
    const interpolate = scaleInterpolator()
    if (colorBy === 'month') return interpolate(0.15 + 0.8 * (v - 1) / 11)
    const span = colorValues.length - 1
    const position = span > 0 ? colorValues.indexOf(v) / span : 0
    return interpolate(0.15 + 0.8 * position)
  }

  function barGradient() {
    const interpolate = scaleInterpolator()
    const steps = 12
    const stops = Array.from({ length: steps }, (_, i) => interpolate(0.15 + 0.8 * i / (steps - 1)))
    return `linear-gradient(to right, ${stops.join(', ')})`
  }

  function gapColor(gap) {
    return d3.interpolateRdPu(1 - 0.7 * gap / windowDays)
  }

  function gapGradient() {
    const steps = 12
    const stops = Array.from({ length: steps }, (_, i) => gapColor(windowDays * i / (steps - 1)))
    return `linear-gradient(to right, ${stops.join(', ')})`
  }

  let width = 0
  let height = 0
  let projection
  let path
  let hexLayer
  let neighborLayer
  let pointLayer
  let zoomK = 1

  let svg
  let landPath
  let bordersPath
  let zoom

  onMount(() => {
    const rect = svgEl.getBoundingClientRect()
    width = rect.width
    height = rect.height

    projection = d3.geoMercator().fitExtent([[0, 0], [width, height]], BOUNDS)
    path = d3.geoPath(projection)

    svg = d3.select(svgEl).attr('viewBox', `0 0 ${width} ${height}`)
    const zoomGroup = svg.append('g')

    landPath = zoomGroup.append('path')
      .datum(feature(worldTopo, worldTopo.objects.land))
      .attr('d', path)
      .attr('fill', '#ebf1f5')
      .attr('stroke', '#a9a394')
      .attr('vector-effect', 'non-scaling-stroke')

    bordersPath = zoomGroup.append('path')
      .datum(mesh(worldTopo, worldTopo.objects.countries, (a, b) => a !== b))
      .attr('d', path)
      .attr('fill', 'none')
      .attr('stroke', '#c9c3b3')
      .attr('stroke-width', 0.5)
      .attr('stroke-dasharray', '3 2')
      .attr('vector-effect', 'non-scaling-stroke')

    hexLayer = zoomGroup.append('g')
      .attr('pointer-events', 'none')

    neighborLayer = zoomGroup.append('path')
      .attr('fill', 'rgba(0, 0, 0, 0.05)')
      .attr('stroke', '#333')
      .attr('stroke-dasharray', '4 3')
      .attr('vector-effect', 'non-scaling-stroke')
      .attr('pointer-events', 'none')

    pointLayer = zoomGroup.append('g')

    zoom = d3.zoom()
      .scaleExtent([1, 256])
      .translateExtent([[0, 0], [width, height]])
      .on('zoom', event => {
        zoomGroup.attr('transform', event.transform)
        zoomK = event.transform.k
        updatePointSize()
      })
      .on('end', () => {
        loadPoints()
        loadHexagons()
      })

    svg.call(zoom)
  })

  function getResolution() {
    return Math.min(9, 2 + Math.floor(Math.log2(zoomK)))
  }

  // Taille des points en pixels écran : on divise par le zoom car le groupe est agrandi
  function updatePointSize() {
    const size = Math.min(RADIUS_MAX, RADIUS * Math.pow(zoomK, 0.4))
    pointLayer.selectAll('circle')
      .attr('r', p => (p.isRef ? size * 1.5 : size) / zoomK)
  }

  let pointsRequest = 0
  let hexRequest = 0

  async function loadPoints() {
    pointsRequest++
    const myRequest = pointsRequest

    const transform = d3.zoomTransform(svgEl)
    const topLeft = projection.invert(transform.invert([0, 0]))
    const bottomRight = projection.invert(transform.invert([width, height]))

    const center = focus
    const active = neighborMode && center !== null

    let newView
    if (active) {
      newView = { center_lat: center.lat, center_lon: center.lon, radius }
    } else {
      newView = { lat_max: topLeft[1], lon_min: topLeft[0], lat_min: bottomRight[1], lon_max: bottomRight[0] }
    }
    if (JSON.stringify(newView) !== JSON.stringify(view)) view = newView

    if (active && refDate === null) return

    const stationsUrl = `${API}/stations?ranges=${ranges}&species=${species}&res=${getResolution()}`
      + `&lat_max=${topLeft[1]}&lon_min=${topLeft[0]}`
      + `&lat_min=${bottomRight[1]}&lon_max=${bottomRight[0]}`

    let points = []
    let neighbors = []
    if (active) {
      const neighborsUrl = `${API}/neighbors/${center.id}?ref=${refDate}&radius=${radius}&window=${windowDays}&species=${species}`
      const [r1, r2] = await Promise.all([fetch(stationsUrl), fetch(neighborsUrl)])
      points = await r1.json()
      neighbors = await r2.json()
    } else {
      const response = await fetch(stationsUrl)
      points = await response.json()
    }
    if (myRequest !== pointsRequest) return

    drawRadius(active ? center : null)

    const neighborIds = new Set(neighbors.map(d => d.id))
    const background = points.filter(d => !neighborIds.has(d.id))

    const countColor = d3.scaleSequentialSqrt(d3.interpolateYlOrRd)
      .domain([0, d3.max(points, d => d.count) || 1])

    function pointColor(d) {
      if (colorBy === 'year') return valueColor(d.year)
      if (colorBy === 'month') return valueColor(d.month)
      if (colorBy === 'selection') return selectionColor(d.sel)
      return countColor(d.count)
    }

    function makePoint(d, color, faded) {
      const [x, y] = projection([d.lon, d.lat])
      return { x, y, color, d, faded, isRef: active && d.id === center.id }
    }

    background.sort((a, b) => a.count - b.count)
    neighbors.sort((a, b) => b.gap - a.gap)

    const drawn = [
      ...background.map(d => makePoint(d, active ? '#888' : pointColor(d), active)),
      ...neighbors.map(d => makePoint(d, gapColor(d.gap), false))
    ]

    pointLayer.selectAll('circle')
      .data(drawn)
      .join('circle')
      .attr('cx', p => p.x)
      .attr('cy', p => p.y)
      .attr('fill', p => p.color)
      .attr('fill-opacity', p => p.faded ? 0.2 : 1)
      .attr('stroke', p => p.isRef ? '#000' : 'rgba(40, 40, 40, 0.45)')
      .attr('stroke-width', p => p.isRef ? 2 : STROKE)
      .attr('vector-effect', 'non-scaling-stroke')
      .on('mousemove', onPointMove)
      .on('mouseleave', onPointLeave)
      .on('click', onPointClick)

    updatePointSize()
    detailCache = new Map()
    hovered = null
    tip = null
  }

  async function loadHexagons() {
    hexRequest++
    const myRequest = hexRequest
    if (!showHex) {
      hexLayer.selectAll('path').remove()
      return
    }
    const url = `${API}/hexagons/${getResolution()}?ranges=${ranges}&species=${species}`
    const response = await fetch(url)
    const hexagons = await response.json()
    if (myRequest !== hexRequest) return
    const color = d3.scaleSequentialSqrt(d3.interpolateYlGn)
      .domain([0, d3.max(hexagons, d => d.count)])
    hexLayer.selectAll('path')
      .data(hexagons)
      .join('path')
      .attr('d', d => path({ type: 'Polygon', coordinates: [d.boundary] }))
      .attr('fill', d => color(d.count))
      .attr('fill-opacity', 0.6)
      .attr('stroke', '#ffffff')
      .attr('stroke-width', 0.5)
      .attr('vector-effect', 'non-scaling-stroke')
  }
  $effect(() => {
    showHex
    if (hexLayer) untrack(() => loadHexagons())
  })

  $effect(() => {
    if (!showTips) tip = null
  })
  $effect(() => {
    ranges
    colorBy
    species
    neighborMode
    focus
    refDate
    radius
    windowDays
    if (hexLayer) {
      untrack(() => {
        loadPoints()
        loadHexagons()
      })
    }
  })
</script>

<div class="map-wrapper" bind:this={wrapperEl}>
  <svg bind:this={svgEl}></svg>
  {#if tip}
    <div class="tip" style="left: {tip.x + 12}px; top: {tip.y + 12}px">
      <strong>{tip.count} observation{tip.count > 1 ? 's' : ''}</strong>
      {#if tip.name}<div class="name">{tip.name}</div>{/if}
      {#each tip.lines as line}
        <div>{line}</div>
      {/each}
    </div>
  {/if}
  {#if neighborMode && focus}
    <div class="legend">
      <span>0 d</span>
      <div class="bar" style="background: {gapGradient()}"></div>
      <span>± {windowDays} d</span>
    </div>
  {:else if colorBy !== null}
    <div class="legend">
      {#if colorBy === 'selection'}
        {#each selectionLabels as text, i}
          <span class="swatch"><i style="background: {selectionColor(i)}"></i>{text}</span>
        {/each}
      {:else}
        <span>{valueName(colorValues[0])}</span>
        <div class="bar" style="background: {barGradient()}"></div>
        <span>{valueName(colorValues[colorValues.length - 1])}</span>
      {/if}
    </div>
  {/if}
</div>

<style>
  .map-wrapper {
    position: relative;
    width: 100%;
    height: 100%;
    min-height: 300px;
    background: #cfe3f1;
    overflow: hidden;
    contain: layout paint;
  }
  .tip {
    position: absolute;
    pointer-events: none;
    padding: 4px 8px;
    background: rgba(30, 30, 30, 0.9);
    color: #fff;
    font-size: 12px;
    z-index: 2;
  }
  .tip .name {
    opacity: 0.7;
    font-size: 11px;
  }
  .legend {
    position: absolute;
    left: 10px;
    bottom: 10px;
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    max-width: 70%;
    gap: 4px 10px;
    padding: 4px 8px;
    background: rgba(255, 255, 255, 0.85);
    font-size: 12px;
  }
  .swatch {
    display: flex;
    align-items: center;
    gap: 3px;
  }
  .swatch i {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    border: 1px solid #333;
  }
  .bar {
    width: 140px;
    height: 10px;
  }
  svg {
    position: absolute;
    width: 100%;
    height: 100%;
  }
</style>