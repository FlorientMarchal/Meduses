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

  let { showHex = false, showTips = false, colorBy = null, colorValues = [], selectionLabels = [], ranges = '', bounds = $bindable(null) } = $props()

  let svgEl = $state()
  let canvasEl = $state()

  let tip = $state(null)
  let quadtree = null
  let hovered = null
  let detailCache = new Map()

  function findNearestPoint(mx, my) {
    const [x, y] = transform.invert([mx, my])
    const found = quadtree.find(x, y, 6 / transform.k)
    return found ? found.d : null
  }

  function onMouseMove(event) {
    if (!showTips || quadtree === null) return
    const [mx, my] = d3.pointer(event, svgEl)
    const d = findNearestPoint(mx, my)

    if (d === null) {
      hovered = null
      tip = null
      return
    }

    if (d !== hovered) {
      hovered = d
      loadStationDetail(d)
    }
    const detail = detailCache.get(`${d.id}|${ranges}`)
    tip = { x: mx * scale + offX, y: my * scale + offY, count: d.count, name: detail ? detail.station_id : '', lines: detail ? detail.lines : [] }
  }

  async function loadStationDetail(d) {
    const key = `${d.id}|${ranges}`
    if (detailCache.has(key)) return
    const response = await fetch(`${API}/station/${d.id}?ranges=${ranges}`)
    const detail = await response.json()
    const counts = colorBy === 'month' ? detail.by_month : detail.by_year
    detail.lines = Object.entries(counts).map(([k, n]) => `${colorBy === 'month' ? MONTHS[k - 1] : k} : ${n}`)
    detailCache.set(key, detail)
    if (hovered === d && tip) tip = { ...tip, name: detail.station_id, lines: detail.lines }
  }

  const MONTHS = ['Jan', 'Fév', 'Mar', 'Avr', 'Mai', 'Juin',
    'Juil', 'Août', 'Sep', 'Oct', 'Nov', 'Déc']

  const MAX_DISTINCT = 10
  const PALETTE = d3.schemeTableau10

  let distinct = $derived(colorValues.length <= MAX_DISTINCT)

  function valueName(v) {
    return colorBy === 'month' ? MONTHS[v - 1] : v
  }

  function selectionColor(i) {
    return PALETTE[i % PALETTE.length]
  }

  function valueColor(v) {
    const position = colorValues.indexOf(v)
    if (distinct) return PALETTE[position]
    return d3.interpolateTurbo(0.1 + 0.8 * position / (colorValues.length - 1))
  }

  let width = 0
  let height = 0
  let projection
  let path
  let hexLayer
  let ctx
  let ratio = 1
  let drawn = []
  let transform = d3.zoomIdentity
  let zoomK = 1

  let svg
  let landPath
  let bordersPath
  let zoom

  let scale = 1
  let offX = 0
  let offY = 0

  function resize() {
    const rect = svgEl.getBoundingClientRect()
    if (rect.width === 0 || rect.height === 0) return
    scale = Math.min(rect.width / width, rect.height / height)
    offX = (rect.width - width * scale) / 2
    offY = (rect.height - height * scale) / 2
    canvasEl.width = rect.width * ratio
    canvasEl.height = rect.height * ratio
    drawPoints()
  }

  onMount(() => {
    const rect = svgEl.getBoundingClientRect()
    width = rect.width
    height = rect.height
    ratio = window.devicePixelRatio || 1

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

    ctx = canvasEl.getContext('2d')

    zoom = d3.zoom()
      .scaleExtent([1, 256])
      .translateExtent([[0, 0], [width, height]])
      .on('zoom', event => {
        zoomGroup.attr('transform', event.transform)
        transform = event.transform
        zoomK = event.transform.k
        drawPoints()
      })
      .on('end', () => {
        loadPoints()
        loadHexagons()
      })

    svg.call(zoom)
    svg.on('mousemove.tip', onMouseMove)
    svg.on('mouseleave.tip', () => { hovered = null; tip = null })

    resize()
    const observer = new ResizeObserver(resize)
    observer.observe(svgEl)
    return () => observer.disconnect()
  })

  function getResolution() {
    return Math.min(9, 2 + Math.floor(Math.log2(zoomK)))
  }

  function getPointRadius() {
    return Math.min(RADIUS_MAX, RADIUS * Math.pow(zoomK, 0.4)) / scale
  }

  let drawing = false

  function drawPoints() {
    if (drawing) return
    drawing = true
    requestAnimationFrame(() => {
      drawing = false
      ctx.setTransform(1, 0, 0, 1, 0, 0)
      ctx.clearRect(0, 0, canvasEl.width, canvasEl.height)
      ctx.setTransform(ratio * scale, 0, 0, ratio * scale, ratio * offX, ratio * offY)
      ctx.lineWidth = STROKE / scale
      ctx.strokeStyle = 'rgba(40, 40, 40, 0.45)'

      const r = getPointRadius()
      for (const p of drawn) {
        const sx = transform.x + p.x * transform.k
        const sy = transform.y + p.y * transform.k
        if (sx < -r || sx > width + r || sy < -r || sy > height + r) continue
        ctx.fillStyle = p.color
        ctx.beginPath()
        ctx.arc(sx, sy, r, 0, 2 * Math.PI)
        ctx.fill()
        ctx.stroke()
      }
    })
  }

  let pointsRequest = 0
  let hexRequest = 0

  async function loadPoints() {
    pointsRequest++
    const myRequest = pointsRequest

    const topLeft = projection.invert(transform.invert([0, 0]))
    const bottomRight = projection.invert(transform.invert([width, height]))

    bounds = { lat_max: topLeft[1], lon_min: topLeft[0], lat_min: bottomRight[1], lon_max: bottomRight[0] }

    const url = `${API}/stations?ranges=${ranges}&res=${getResolution()}`
      + `&lat_max=${topLeft[1]}&lon_min=${topLeft[0]}`
      + `&lat_min=${bottomRight[1]}&lon_max=${bottomRight[0]}`

    const response = await fetch(url)
    const points = await response.json()
    if (myRequest !== pointsRequest) return

    const countColor = d3.scaleSequentialSqrt(d3.interpolateYlOrRd)
      .domain([0, d3.max(points, d => d.count)])
    function pointColor(d) {
      if (colorBy === 'year') return valueColor(d.year)
      if (colorBy === 'month') return valueColor(d.month)
      if (colorBy === 'selection') return selectionColor(d.sel)
      return countColor(d.count)
    }

    points.sort((a, b) => a.count - b.count)
    drawn = points.map(d => {
      const [x, y] = projection([d.lon, d.lat])
      return { x, y, color: pointColor(d), d }
    })
    quadtree = d3.quadtree().x(p => p.x).y(p => p.y).addAll(drawn)
    detailCache = new Map()
    hovered = null
    tip = null
    drawPoints()
  }

  async function loadHexagons() {
    hexRequest++
    const myRequest = hexRequest

    if (!showHex) {
      hexLayer.selectAll('path').remove()
      return
    }

    const url = `${API}/hexagons/${getResolution()}?ranges=${ranges}`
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
    if (hexLayer) {
      untrack(() => {
        loadPoints()
        loadHexagons()
      })
    }
  })
</script>

<div class="map-wrapper">
  <svg bind:this={svgEl}></svg>
  <canvas bind:this={canvasEl}></canvas>
  {#if tip}
    <div class="tip" style="left: {tip.x + 12}px; top: {tip.y + 12}px">
      <strong>{tip.count} observation{tip.count > 1 ? 's' : ''}</strong>
      {#if tip.name}<div class="name">{tip.name}</div>{/if}
      {#each tip.lines as line}
        <div>{line}</div>
      {/each}
    </div>
  {/if}
  {#if colorBy !== null}
    <div class="legend">
      {#if colorBy === 'selection'}
        {#each selectionLabels as text, i}
          <span class="swatch"><i style="background: {selectionColor(i)}"></i>{text}</span>
        {/each}
      {:else if distinct}
        {#each colorValues as v}
          <span class="swatch"><i style="background: {valueColor(v)}"></i>{valueName(v)}</span>
        {/each}
      {:else}
        <span>{valueName(colorValues[0])}</span>
        <div class="bar"></div>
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
    background: linear-gradient(to right, #4145ab, #4675ed, #39a2fc, #1bcfd4, #24eca6, #61fc6c, #a4fc3b, #d1e834, #f3c63a, #fe9b2d, #f36315, #d93806);
  }
  svg,
  canvas {
    position: absolute;
    width: 100%;
    height: 100%;
  }
  canvas {
    pointer-events: none;
  }
</style>