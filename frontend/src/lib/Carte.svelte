<script module>
  const coastCache = new Map()
</script>

<script>
  import { onMount, untrack } from 'svelte'
  import { API_URL } from './config.js'
  import * as d3 from 'd3'
  import { feature, mesh } from 'topojson-client'
  import { SvgContext, buildParts } from './exportMap.js'
  import { loadChoices, saveChoices, loadChoicesSpecies, saveChoicesSpecies, choiceName, sortChoices } from './carte/choices.js'
  import { alignStart, scaleMerged } from './carte/flowAlign.js'
  import { findCrossingsAsync } from './carte/crossings.js'
  import { drawCrossHeat } from './carte/density.js'
  import { createHistory, rememberStep as rememberInHistory, goBack, goForward, forgetSteps } from './carte/history.js'
  import { currentSignal, abortAll } from './abort.js'
  import worldTopo from 'world-atlas/countries-10m.json'
  import coastUrl from '../assets/med-coast.json?url'
  import {
    MAP, setDark, FADED_POINT, POINT_STROKE, REF_STROKE, FLOWMAP_STROKE,
    crossingHeatGradient, flowTimeColor, flowGradient, candidateColor, candidateGradient, countGradient, countColorScale,
  } from './colors.js'

  const API = API_URL
  const enc = encodeURIComponent

  // Une coupure réseau passagère (« Load failed » sous Safari) ne doit pas faire échouer un calcul : on réessaie deux fois
  async function fetchRetry(url, options, tries = 3) {
    for (let attempt = 1; ; attempt++) {
      try {
        return await fetch(url, options)
      } catch (e) {
        if (e.name === 'AbortError' || attempt >= tries) {
          throw e
        }
        await new Promise(resolve => setTimeout(resolve, 700 * attempt))
      }
    }
  }
  async function getJson(url) {
    const response = await fetchRetry(url, { signal: currentSignal() })
    if (!response.ok) {
      throw new Error(`server error ${response.status}`)
    }
    return response.json()
  }
  const BOUNDS = { type: 'MultiPoint', coordinates: [[-10, 28], [41, 48.5]] }
  const RADIUS = 2.6
  const RADIUS_MAX = 9
  const STROKE = 0.5

  let {
    lassoMode = $bindable(false),
    source = null,
    legendSide = '',
    syncTransform = null,
    onzoomed = null,
    ongesture = null,
    zoneLabel = '',
    readonly = false,
    wheelNeedsCtrl = false,
    graphVersion = 'v5',
    mergeVersion = 'v5',
    title = '',
    showFlowNeighbors = false,
    dark = false,
    showCrossHeat = false,
    flowRadius = 20,
    flowWindow = 7,
    flowOpacity = 1,
    selectionLabels = [],
    ranges = '',
    view = $bindable(null),
    species = '',
    flowList = $bindable([]),
    candidateCount = $bindable(0),
    flowTotal = $bindable(0),
    flowAll = $bindable(false),
    flowBusy = $bindable(false),
    flowAllCount = $bindable(0),
    flowMonthMax = $bindable(0),
    splitMonths = false,
    flowMonthCount = $bindable(0),
    flowZone = $bindable(false),
    choiceList = $bindable([]),
    activeChoice = $bindable(-1),
    zoomed = $bindable(false),
    loading = $bindable(false),
    blocked = $bindable(false),
    editing = $bindable(false),
    choiceModified = $bindable(false),
    flowNotice = $bindable(''),
    canUndo = $bindable(false),
    canRedo = $bindable(false),
  } = $props()

  const stepHistory = createHistory()
  let restoringStep = false

  function takeSnapshot() {
    const shownEntries = flowChain.map(entry => ({
      record: entry.record, id: entry.id, date: entry.date, species: entry.species, anchor: entry.anchor, offset: entry.offset,
    }))
    return {
      choices: JSON.parse(JSON.stringify(choices)),
      activeChoice: activeChoice,
      entries: shownEntries,
      all: flowAll,
      kind: flowAllKind,
      modified: choiceModified,
    }
  }

  function updateUndoButtons() {
    canUndo = stepHistory.undoSteps.length > 0
    canRedo = stepHistory.redoSteps.length > 0
  }

  function rememberStep() {
    if (!restoringStep) {
      rememberInHistory(stepHistory, takeSnapshot())
      updateUndoButtons()
    }
  }

  function restoreSnapshot(snapshot, withSelection) {
    restoringStep = true
    choices = JSON.parse(JSON.stringify(snapshot.choices))
    syncChoices()
    saveChoices(choices)
    if (withSelection) {
      if (snapshot.entries.length === 0) {
        clearFlowmap()
      } else {
        showEntries(snapshot.entries, snapshot.all, snapshot.kind, snapshot.activeChoice, snapshot.modified)
      }
    } else {
      activeChoice = snapshot.activeChoice
    }
    restoringStep = false
  }

  export function undo(withSelection = true) {
    const previous = goBack(stepHistory, takeSnapshot())
    if (previous !== null) {
      restoreSnapshot(previous, withSelection)
    }
    updateUndoButtons()
  }

  export function redo(withSelection = true) {
    const next = goForward(stepHistory, takeSnapshot())
    if (next !== null) {
      restoreSnapshot(next, withSelection)
    }
    updateUndoButtons()
  }

  // Bouton « Stop » : annule les requêtes en cours, arrête les calculs du serveur et vide la sélection
  export function stopComputations() {
    const keys = mergeKeys()
    abortAll()
    stopServerMerges(keys)
    clearFlowmap()
    flowNotice = 'Computation stopped'
  }
  // Fusions que cette carte attend du serveur : « Stop » n'arrête que celles-là, jamais les calculs des autres visiteurs
  const pendingMerges = new Map()  // clé de la fusion -> nombre d'attentes en cours (deux affichages peuvent attendre la même)
  const startWaiting = key => pendingMerges.set(key, (pendingMerges.get(key) ?? 0) + 1)
  function stopWaiting(key) {
    const left = (pendingMerges.get(key) ?? 1) - 1
    if (left > 0) {
      pendingMerges.set(key, left)
    } else {
      pendingMerges.delete(key)
    }
  }
  export function mergeKeys() {
    return [...pendingMerges.keys()]
  }
  export function stopServerMerges(keys) {
    if (keys.length > 0) {
      fetch(`${API}/stop`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ keys }) }).catch(() => {})
    }
  }
  export function exitFlowmap() {
    if (flowChain.length > 0) {
      rememberStep()
    }
    lassoZone = null
    flowZone = false
    clearFlowmap()
  }
  export function useZone(box) {
    const [west, east, south, north] = box
    lassoZone = [[west, north], [east, north], [east, south], [west, south]]
    flowZone = true
    if (!readonly && !editing) {
      followZone(true)
    }
  }
  export function clearZone() {
    lassoZone = null
    flowZone = false
    flowNotice = ''
  }
  export function removeOne(record) {
    rememberStep()
    removeFlowmap(record)
  }
  export function saveChoice(overwrite = false) {
    if (flowChain.length > 0) {
      rememberStep()
    }
    storeChoice(overwrite)
  }
  export function toggleEdit() {
    if (flowChain.length === 0) {
      return
    }
    editing = !editing
    flowMenu = null
    drawPoints()
  }
  export function showChoice(i) {
    rememberStep()
    displayChoice(i)
  }
  export function removeChoice(i) {
    rememberStep()
    deleteChoice(i)
  }
  export function removeChoiceEntry(i, record) {
    const c = choices[i]
    if (!c) {
      return
    }
    rememberStep()
    c.entries = c.entries.filter(entry => entry.record !== record)
    if (c.entries.length === 0) { deleteChoice(i); return }
    const active = choices[activeChoice]
    sortChoices(choices)
    activeChoice = active ? choices.indexOf(active) : -1
    syncChoices()
    saveChoices(choices)
    if (activeChoice >= 0 && choices[activeChoice] === c) {
      displayChoice(activeChoice)
    }
  }
  export function clearChoices() {
    choices = []
    syncChoices()
    activeChoice = -1
    saveChoices(choices)
    forgetSteps(stepHistory)
    updateUndoButtons()
  }
  export function applySpecies(id) {
    lassoZone = null
    flowZone = false
    const before = loadChoicesSpecies()
    if (choices.length > 0 && before && before !== id) {
      clearChoices()
    }
    if (choices.length > 0) {
      saveChoicesSpecies(id)
    }
  }
  export function showAll() { showAllFlowmaps() }
  export function getChoiceEntries(i) { return choices[i] ? choices[i].entries.map(entry => ({ ...entry })) : null }
  export function exportMap(prefix = '') {
    const rect = svgEl.getBoundingClientRect()
    const sc = new SvgContext()
    paintPoints(sc, 1)
    const land = detailShown && coastDetail ? coastDetail : coastBase
    return {
      width: rect.width,
      height: rect.height,
      rect,
      ...buildParts({
        svgEl, analysisSvgEl, flowPaths: showCrossHeat ? '' : flowsToSvg(), wrapperEl: svgEl.parentElement, width: rect.width, height: rect.height, prefix,
        sea: getComputedStyle(svgEl.parentElement).backgroundColor,
        matrix: [scale * transform.k, offX + scale * transform.x, offY + scale * transform.y],
        land: path(land),
        borders: path(mesh(worldTopo, worldTopo.objects.countries, (a, b) => a !== b)),
        mapStyle: MAP,
        points: sc.out.join(''),
      }),
    }
  }
  export function resetView() { svg.transition().duration(400).call(zoom.transform, d3.zoomIdentity) }
  const MAX_ALL_FLOWMAPS = 300

  const FLOW_CLICK_RADIUS = 22
  const FLOW_NEAR_MISS_RADIUS = 40
  let flowByStation = new Map()
  let flowByStationAll = new Map()
  let allListSpecies = null
  let flowRecord = null
  let hoveredStation = null
  let flowMenu = $state(null)

  let flowChain = []
  let chainStations = new Set()
  let chainToken = 0

  let candidates = new Map()
  let candidateRequest = 0
  let candidateTimer

  const candidateCache = new Map()

  const candidateUrl = record => `${API}/flowmap/${record}/candidates?radius=${flowRadius}&window=${flowWindow}&species=${enc(species)}`

  // Les candidats de plusieurs flowmaps en une seule requête (au lieu d'une par flowmap) ; en cas d'échec, on retombe
  // sur les requêtes une par une
  async function prefetchCandidates(records) {
    const need = records.filter(record => !candidateCache.has(candidateUrl(record)))
    if (need.length < 8) {
      return
    }
    pending++
    try {
      for (let i = 0; i < need.length; i += 300) {
        const chunk = need.slice(i, i + 300)
        const response = await fetchRetry(`${API}/flowmap-candidates`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ records: chunk, radius: flowRadius, window: flowWindow, species }), signal: currentSignal()
        })
        if (!response.ok) {
          return
        }
        const all = await response.json()
        for (const record of chunk) {
          if (all[record]) {
            candidateCache.set(candidateUrl(record), Promise.resolve(all[record]))
          }
        }
      }
    } catch (e) {
      if (e.name === 'AbortError') {
        throw e
      }
    } finally {
      pending--
    }
  }

  function getCandidates(record) {
    const url = candidateUrl(record)
    let promise = candidateCache.get(url)
    if (!promise) {
      promise = getJson(url)
      promise.catch(() => candidateCache.delete(url))
      candidateCache.set(url, promise)
      if (candidateCache.size > 3000) {
        candidateCache.delete(candidateCache.keys().next().value)
      }
    }
    return promise
  }

  function loadCandidates() {
    return track(loadCandidatesNow)
  }

  async function loadCandidatesNow() {
    const myRequest = ++candidateRequest
    if (flowChain.length === 0 || !showFlowNeighbors) {
      candidates = new Map()
      candidateCount = 0
      drawPoints()
      return
    }
    const chain = [...flowChain]
    await prefetchCandidates(chain.map(entry => entry.record))
    const lists = await Promise.all(chain.map(entry => getCandidates(entry.record)))
    await ensureAllList()
    if (myRequest !== candidateRequest) {
      return
    }

    const merged = new Map()
    lists.forEach((list, i) => {
      for (const c of list) {
        if (chainStations.has(c.id)) {
          continue
        }
        if (!hasFlowmap(c)) {
          continue
        }
        const match = { ...c, parentOffset: chain[i].offset }
        if (!merged.has(c.id)) {
          merged.set(c.id, { weight: c.weight, lat: c.lat, lon: c.lon, matches: [] })
        }
        const found = merged.get(c.id)
        found.weight = Math.max(found.weight, c.weight)
        found.matches.push(match)
      }
    })
    candidates = merged
    candidateCount = merged.size
    drawPoints()
  }

  function scheduleCandidates() {
    clearTimeout(candidateTimer)
    candidateTimer = setTimeout(loadCandidates, 250)
  }
  let flowAllKind = 'month'
  let flowShown = $state(false)
  let hideObs = $derived(!readonly && !showFlowNeighbors)
  let flowMaxTime = $state(0)
  let maxCount = $state(0)

  function loadFlowList() {
    return track(loadFlowListNow)
  }

  async function ensureAllList() {
    const wanted = species
    if (allListSpecies === wanted) {
      return
    }
    const everything = await getJson(`${API}/flowmaps?ranges=&species=${enc(wanted)}`)
    flowByStationAll = new Map()
    for (const f of everything) {
      if (!flowByStationAll.has(f.id)) {
        flowByStationAll.set(f.id, [])
      }
      flowByStationAll.get(f.id).push(f)
    }
    allListSpecies = wanted
  }

  const hasFlowmap = candidate => (flowByStationAll.get(candidate.id) ?? []).some(flow => flow.date && (candidate.dates ?? []).includes(flow.date))

  async function loadFlowListNow() {
    await ensureAllList()
    const list = await getJson(`${API}/flowmaps?ranges=${enc(ranges)}&species=${enc(species)}`)
    flowByStation = new Map()
    flowTotal = list.length
    const monthGroups = groupByMonth(list)
    flowMonthMax = Math.max(0, ...monthGroups.map(group => group.length))
    flowMonthCount = monthGroups.length
    for (const f of list) {
      if (!flowByStation.has(f.id)) {
        flowByStation.set(f.id, [])
      }
      flowByStation.get(f.id).push(f)
    }
    const stillThere = [...flowByStation.values()].some(list => list.some(flow => flow.record === flowRecord))
    if (activeChoice < 0 && !readonly) {
      if (lassoZone) {
        followZone()
      } else if (flowAll && flowAllKind === 'month') {
        showAllFlowmaps(undefined, 'month', false)
      } else if (flowAll || !stillThere) {
        clearFlowmap()
      }
    }
    flowMenu = null
    drawPoints()
  }

  // Zone dessinée au lasso, gardée en longitude/latitude : quand la période change dans la heatmap,
  // les flowmaps de la zone sont recalculées automatiquement
  let lassoZone = null

  function itemsInZone() {
    const items = []
    for (const list of flowByStation.values()) {
      if (d3.polygonContains(lassoZone, [list[0].lon, list[0].lat])) {
        items.push(...list)
      }
    }
    return items
  }

  function followZone(fresh = false) {
    const items = itemsInZone()
    if (items.length === 0) {
      clearFlowmap()
      flowNotice = 'No flowmap in the zone for this period'
    } else {
      showAllFlowmaps(items, 'lasso', fresh, true)
    }
  }

  let lastSplit = splitMonths
  $effect(() => {
    const split = splitMonths
    untrack(() => {
      if (split !== lastSplit && lassoZone && !readonly && !editing) {
        followZone(false)
      }
      lastSplit = split
    })
  })

  // Option « Split by month » : une sélection qui couvre plusieurs mois est découpée en un choix par mois
  // au lieu d'une seule flowmap combinée
  function groupByMonth(items) {
    const groups = new Map()
    for (const item of items) {
      const month = typeof item.date === 'string' && /^\d{4}-\d{2}/.test(item.date) ? item.date.slice(0, 7) : 'none'
      if (!groups.has(month)) {
        groups.set(month, [])
      }
      groups.get(month).push(item)
    }
    return [...groups.entries()].sort((first, second) => first[0].localeCompare(second[0])).map(entry => entry[1])
  }

  const FULL_MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
  const entryOf = item => ({ record: item.record, id: item.id, date: item.date, species: item.species, anchor: { lat: item.lat, lon: item.lon }, offset: 0 })

  function splitByMonth(groups, kind) {
    const made = []
    for (const group of groups) {
      const month = group[0].date?.slice(0, 7)
      const period = month ? `${FULL_MONTHS[+month.slice(5, 7) - 1]} ${month.slice(0, 4)}` : 'No date'
      const records = group.map(item => item.record).sort().join(',')
      const existing = choices.find(choice => choice.all && choice.entries.map(entry => entry.record).sort().join(',') === records)
      if (existing) {
        existing.period = period
        made.push(existing)
        continue
      }
      const snapshot = { entries: group.map(entryOf), all: true, kind, period, zone: zoneLabel }
      choices.push(snapshot)
      made.push(snapshot)
    }
    sortChoices(choices)
    syncChoices()
    saveChoices(choices)
    saveChoicesSpecies(species)
    displayChoice(choices.indexOf(made[0]))
    flowNotice = `${groups.length} months: one flowmap per month, saved in Choices`
  }

  async function showAllFlowmaps(items = [...flowByStation.values()].flat(), kind = 'month', userAction = true, auto = false) {
    if (items.length === 0) {
      return
    }
    const groups = splitMonths ? groupByMonth(items) : [items]
    if (groups.some(group => group.length > MAX_ALL_FLOWMAPS)) {
      if (auto) {
        clearFlowmap()
        flowNotice = `Too many flowmaps in the zone for this period (max ${MAX_ALL_FLOWMAPS}${splitMonths ? ' per month' : ''}): choose a shorter period${splitMonths ? '' : ' or tick Split by month'}`
      }
      return
    }
    if ((userAction || auto) && groups.length > 1) {
      if (userAction) {
        rememberStep()
      }
      splitByMonth(groups, kind)
      return
    }
    if (items.length > MAX_ALL_FLOWMAPS) {
      if (auto) {
        clearFlowmap()
        flowNotice = `Too many flowmaps in the zone for this period (max ${MAX_ALL_FLOWMAPS}): choose a shorter period or tick Split by month`
      }
      return
    }
    if (userAction) {
      rememberStep()
    }
    flowMenu = null
    const hadDisplay = flowChain.length > 0
    resetChain()
    if (hadDisplay) {
      blankDisplay()
    }
    const token = chainToken
    flowAll = true
    flowAllCount = items.length
    flowAllKind = kind
    flowNotice = ''
    flowBusy = true
    let graphs
    try {
      await prefetchGraphs(items.map(item => item.record))
      graphs = await Promise.all(items.map(item => getGraph(item.record)))
    } catch {
      if (token === chainToken) {
        flowAll = false
        flowBusy = false
        switching = false
        flowNotice = 'Some flowmaps could not be loaded'
        drawPoints()
      }
      return
    }
    if (token !== chainToken) {
      return
    }
    switching = false
    flowChain = items.map((item, i) => ({ record: item.record, id: item.id, date: item.date, species: item.species,
      anchor: { lat: item.lat, lon: item.lon }, offset: 0, graph: graphs[i] }))
    chainStations = new Set(items.map(item => item.id))
    flowShown = true
    loadCandidates()
    drawFlowmap()
    drawPoints()
  }

  function flowmapsNear(mx, my, radius = FLOW_CLICK_RADIUS) {
    const maxDistance = radius / scale
    const items = []
    const clickable = new Map()
    if (flowChain.length === 0) {
      if (!hideObs) {
        for (const [id, list] of flowByStation) {
          clickable.set(id, list)
        }
      }
    } else {
      for (const id of chainStations) {
        const list = flowByStation.get(id) ?? flowByStationAll.get(id)
        if (list) {
          clickable.set(id, list)
        }
      }
      for (const id of candidates.keys()) {
        const list = flowByStationAll.get(id) ?? flowByStation.get(id)
        if (list) {
          clickable.set(id, list)
        }
      }
      if (editing) {
        for (const [id, list] of flowByStation) {
          if (!clickable.has(id)) {
            clickable.set(id, list)
          }
        }
      }
    }
    const drawnAt = new Map(drawn.map(drawnPoint => [drawnPoint.d.id, drawnPoint]))
    for (const [id, list] of clickable) {
      const [px, py] = projection([list[0].lon, list[0].lat])
      let distance = Math.hypot(transform.x + px * transform.k - mx, transform.y + py * transform.k - my)
      const shown = drawnAt.get(id)
      if (shown) {
        distance = Math.min(distance, Math.hypot(transform.x + shown.x * transform.k - mx, transform.y + shown.y * transform.k - my))
      }
      if (distance > maxDistance) {
        continue
      }
      for (const f of list) {
        items.push({ ...f, distance })
      }
    }
    const strength = item => matchFor(item)?.weight ?? -1
    items.sort((a, b) =>
      strength(b) - strength(a) ||
      a.distance - b.distance ||
      String(b.date).localeCompare(String(a.date)))
    return items
  }

  async function addFlowmaps(items) {
    const token = chainToken
    const have = new Set(flowChain.map(entry => entry.record))
    const fresh = items.filter(item => !have.has(item.record))
    if (fresh.length === 0) {
      return
    }
    if (flowChain.length + fresh.length > MAX_ALL_FLOWMAPS) {
      flowNotice = `Too many flowmaps (max ${MAX_ALL_FLOWMAPS})`
      return
    }
    rememberStep()
    let graphs
    try {
      await prefetchGraphs(fresh.map(item => item.record))
      graphs = await Promise.all(fresh.map(item => getGraph(item.record)))
    } catch {
      if (token === chainToken) {
        flowNotice = 'Some flowmaps could not be loaded'
      }
      return
    }
    if (token !== chainToken) {
      return
    }
    fresh.forEach((item, k) => flowChain.push({ record: item.record, id: item.id, date: item.date, species: item.species,
      anchor: { lat: item.lat, lon: item.lon }, offset: 0, graph: graphs[k] }))
    flowAllCount = flowChain.length
    flowNotice = ''
    chainChanged()
  }

  function removeFromSelection(records) {
    rememberStep()
    flowChain = flowChain.filter(entry => !records.includes(entry.record))
    if (flowChain.length === 0) {
      clearFlowmap()
      return
    }
    flowAllCount = flowChain.length
    flowMenu = null
    chainChanged()
  }

  function onFlowClick(mx, my) {
    const items = flowmapsNear(mx, my)
    if (items.length === 0 && flowmapsNear(mx, my, FLOW_NEAR_MISS_RADIUS).length > 0) {
      return
    }
    if (editing) {
      if (items.length === 0) {
        return
      }
      const inSelection = item => flowChain.some(entry => entry.record === item.record)
      if (items.every(inSelection)) {
        removeFromSelection(items.map(item => item.record))
      } else if (items.length === 1) {
        chooseFlowmap(items[0])
      } else {
        flowMenu = { ...menuPosition(mx * scale + offX, my * scale + offY, items.length), items }
        drawPoints()
      }
      return
    }
    if (flowAll && flowAllKind === 'lasso') {
      const selected = items.filter(item => flowChain.some(entry => entry.record === item.record))
      if (selected.length > 0) {
        removeFromSelection(selected.map(item => item.record))
        return
      }
      if (items.length === 0) {
        return
      }
    }
    if (items.length === 0) {
      exitFlowmap()
    } else if (items.length === 1) {
      chooseFlowmap(items[0])
    } else {
      flowMenu = { ...menuPosition(mx * scale + offX, my * scale + offY, items.length), items }
      drawPoints()
    }
  }

  const MENU_WIDTH = 240
  const MENU_MAX_HEIGHT = 260
  const MENU_MARGIN = 8

  function menuPosition(x, y, count) {
    const box = svgEl.getBoundingClientRect()
    const menuHeight = Math.min(MENU_MAX_HEIGHT, 36 + count * 58)
    return {
      x: Math.max(MENU_MARGIN, Math.min(x + 12, box.width - MENU_WIDTH - MENU_MARGIN)),
      y: Math.max(MENU_MARGIN, Math.min(y + 12, box.height - menuHeight - MENU_MARGIN))
    }
  }

  function chooseFlowmap(item) {
    rememberStep()
    flowMenu = null
    hoveredStation = null
    if (editing) {
      if (flowChain.some(entry => entry.record === item.record)) {
        removeFromSelection([item.record])
      } else {
        const match = showFlowNeighbors ? matchFor(item) : null
        if (match) {
          pushFlowmap(item, match.parentOffset + match.time, chainToken)
        } else {
          addFlowmaps([item])
        }
      }
      return
    }
    const match = flowChain.length > 0 ? matchFor(item) : null
    if (match) {
      if (flowChain.some(entry => entry.record === item.record)) {
        return
      }
      pushFlowmap(item, match.parentOffset + match.time, chainToken)
    } else {
      const hadDisplay = flowChain.length > 0
      resetChain()
      if (hadDisplay) {
        blankDisplay()
      }
      pushFlowmap(item, 0, chainToken)
    }
  }

  function chainChanged() {
    chainStations = new Set(flowChain.map(entry => entry.id))
    flowRecord = flowChain[flowChain.length - 1].record
    syncChainList()
    updateModified()
    loadCandidates()
    drawFlowmap()
    drawPoints()
  }

  function syncChainList() {
    flowList = flowChain.map(entry => ({ record: entry.record, date: entry.date, species: entry.species }))
  }

  let pending = $state(0)
  let lastZoomAt = -1e9
  let dataLoads = $state(0)

  async function track(task, blocking = true) {
    pending++
    if (blocking) {
      dataLoads++
    }
    try {
      return await task()
    } finally {
      pending--
      if (blocking) {
        dataLoads--
      }
    }
  }

  $effect(() => { loading = pending > 0 })
  // Déplacer ou zoomer pendant un calcul le relance et annule le précédent : la carte est figée tant qu'il dure
  const computing = () => flowBusy || pending > 0
  let busyNow = $derived(flowBusy || pending > 0)
  $effect(() => {
    if (dataLoads > 0 && !readonly) {
      let timer
      const arm = delay => { timer = setTimeout(() => { if (performance.now() - lastZoomAt > 500) {
        blocked = true;
      } else {
        arm(100)
      } }, delay) }
      arm(100)
      return () => clearTimeout(timer)
    }
    blocked = false
  })

  const MAX_GRAPHS = 600
  const graphCache = new Map()

  // Les graphes de plusieurs flowmaps en une seule requête (au lieu d'une par flowmap), placés dans le cache de getGraph ;
  // en cas d'échec, getGraph retombe sur les requêtes une par une
  async function prefetchGraphs(records) {
    const need = records.filter(record => !graphCache.has(`${graphVersion}:${record}`))
    if (need.length < 8) {
      return
    }
    pending++; dataLoads++
    try {
      for (let i = 0; i < need.length; i += 300) {
        const chunk = need.slice(i, i + 300)
        const response = await fetchRetry(`${API}/flowmap-graphs`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ records: chunk, version: graphVersion }), signal: currentSignal()
        })
        if (!response.ok) {
          return
        }
        const all = await response.json()
        for (const record of chunk) {
          if (all[record]) {
            graphCache.set(`${graphVersion}:${record}`, Promise.resolve(all[record]))
          }
        }
      }
    } catch (e) {
      if (e.name === 'AbortError') {
        throw e
      }
    } finally {
      pending--; dataLoads--
    }
  }

  function getGraph(record) {
    const cacheKey = `${graphVersion}:${record}`
    let promise = graphCache.get(cacheKey)
    if (promise) {
      graphCache.delete(cacheKey)
    } else {
      promise = fetch(`${API}/flowmap/${record}?version=${graphVersion}`, { signal: currentSignal() }).then(response => {
        if (!response.ok) {
          throw new Error(`flowmap ${record}: ${response.status}`)
        }
        return response.json()
      })
      promise.catch(() => graphCache.delete(cacheKey))
      pending++; dataLoads++
      promise.then(() => { pending--; dataLoads-- }, () => { pending--; dataLoads-- })
    }
    graphCache.set(cacheKey, promise)
    if (graphCache.size > MAX_GRAPHS) {
      graphCache.delete(graphCache.keys().next().value)
    }
    return promise
  }

  let choices = loadChoices()
  sortChoices(choices)

  function syncChoices() {
    choiceList = choices.map(choice => ({ name: choiceName(choice), count: choice.entries.length, kind: choice.all ? choice.kind : 'chain', period: choice.period, zone: choice.zone ?? '' }))
  }

  function storeChoice(overwrite) {
    if (flowChain.length === 0) {
      return
    }
    const period = selectionLabels.length > 0 ? selectionLabels.join(' + ') : 'All dates'
    const entries = flowChain.map(entry => ({ record: entry.record, id: entry.id, date: entry.date, species: entry.species, anchor: entry.anchor, offset: entry.offset }))
    const snapshot = { entries, all: flowAll, kind: flowAllKind, period, zone: zoneLabel }
    if (overwrite && activeChoice >= 0 && choices[activeChoice]) {
      choices[activeChoice] = snapshot
    } else {
      choices.push(snapshot)
    }
    sortChoices(choices)
    activeChoice = choices.indexOf(snapshot)
    syncChoices()
    saveChoices(choices)
    saveChoicesSpecies(species)
    choiceModified = false
  }

  let switching = false

  function blankDisplay() {
    switching = true
    flowRequest++
    flowChain = []
    chainStations = new Set()
    lastRenderSignature = ''
    heatKey = ''
    clearFlows()
    heatG.selectAll('*').remove()
    drawPoints()
  }

  async function showEntries(entries, all, kind, choice, modified = false) {
    chainToken++
    const token = chainToken
    flowMenu = null
    hoveredStation = null
    flowNotice = ''
    flowBusy = true
    blankDisplay()
    let graphs
    try {
      await prefetchGraphs(entries.map(entry => entry.record))
      graphs = await Promise.all(entries.map(entry => getGraph(entry.record)))
    } catch {
      if (token === chainToken) {
        flowBusy = false
        flowNotice = 'Some flowmaps could not be loaded'
        switching = false
        drawPoints()
      }
      return
    }
    if (token !== chainToken) {
      return
    }
    switching = false
    flowChain = entries.map((entry, position) => ({ ...entry, offset: entry.offset ?? 0, graph: graphs[position] }))
    flowAll = all
    flowAllKind = kind
    flowAllCount = flowChain.length
    if (all) {
      flowList = []
    } else {
      syncChainList()
    }
    chainStations = new Set(flowChain.map(e => e.id))
    flowRecord = flowChain[flowChain.length - 1].record
    flowShown = true
    activeChoice = choice
    editing = false
    choiceModified = modified
    loadCandidates()
    drawFlowmap()
    drawPoints()
  }

  function displayChoice(i) {
    const c = choices[i]
    if (c) {
      showEntries(c.entries, c.all, c.kind, i)
    }
  }

  function displaySource(source) {
    showEntries(source.entries, true, 'choice', -1)
  }

  function deleteChoice(i) {
    const wasActive = activeChoice === i
    choices.splice(i, 1)
    if (wasActive) {
      activeChoice = -1
    } else if (activeChoice > i) {
      activeChoice--
    }
    syncChoices()
    saveChoices(choices)
    if (!wasActive) {
      return
    }
    if (choices.length > 0) {
      displayChoice(Math.min(i, choices.length - 1))
    } else {
      clearFlowmap()
    }
  }

  const signature = list => list.map(entry => entry.record).sort().join(',')
  function updateModified() {
    const c = choices[activeChoice]
    choiceModified = !!c && signature(flowChain) !== signature(c.entries)
  }

  function resetChain() {
    chainToken++
    flowRequest++
    lastRenderSignature = ''
    switching = false
    activeChoice = -1
    editing = false
    choiceModified = false
    flowChain = []
    flowAll = false
    flowBusy = false
    flowNotice = ''
    syncChainList()
    chainStations = new Set()
    flowRecord = null
    flowShown = false
    flowMaxTime = 0
  }

  async function pushFlowmap(item, offset, token) {
    let graph
    try {
      graph = await getGraph(item.record)
    } catch {
      if (token === chainToken) {
        switching = false
        flowNotice = 'This flowmap could not be loaded'
        drawPoints()
      }
      return
    }
    if (token !== chainToken) {
      return
    }
    switching = false
    flowChain.push({ record: item.record, id: item.id, date: item.date, species: item.species, anchor: { lat: item.lat, lon: item.lon }, offset, graph })
    syncChainList()
    chainStations.add(item.id)
    if (flowAll) {
      flowAllCount = flowChain.length
    }
    flowRecord = item.record
    flowShown = true
    updateModified()
    loadCandidates()
    drawFlowmap()
    drawPoints()
  }

  function matchFor(item) {
    const found = candidates.get(item.id)
    if (!found || !item.date) {
      return null
    }
    const matches = found.matches.filter(candidateMatch => candidateMatch.dates.includes(item.date))
    if (matches.length === 0) {
      return null
    }
    return matches.reduce((best, m) => (m.weight > best.weight ? m : best))
  }

  function onEscape(e) {
    if (e.key !== 'Escape' || readonly) {
      return
    }
    if (e.target instanceof Element && e.target.closest('dialog, input:not([type=range]):not([type=checkbox]), textarea, select, [contenteditable]')) {
      return
    }
    if (lassoMode) { lassoMode = false; return }
    if (flowMenu) {
      closeFlowMenu()
    } else if (flowChain.length > 0) {
      exitFlowmap()
    }
  }

  function closeFlowMenu() {
    flowMenu = null
    hoveredStation = null
    drawPoints()
  }

  function hoverFlowItem(item) {
    hoveredStation = item === null ? null : item.id
    drawPoints()
  }

  function removeFlowmap(record) {
    const i = flowChain.findIndex(entry => entry.record === record)
    if (i < 0) {
      return
    }
    if (flowChain.length <= 1) {
      clearFlowmap()
      return
    }
    flowChain.splice(i, 1)
    const base = Math.min(...flowChain.map(entry => entry.offset))
    if (base > 0) {
      for (const e of flowChain) {
        e.offset -= base
      }
    }
    flowMenu = null
    chainChanged()
  }

  function clearFlowmap() {
    flowMenu = null
    hoveredStation = null
    resetChain()
    if (flowCtx) {
      drawFlowmap()
    }
    loadCandidates()
    if (ctx) {
      drawPoints()
    }
  }

  const FLOW_WIDTH = 12
  const FLOW_BATCH = 6
  const MAX_CACHED_FLOWMAPS = 1500
  const flowCache = new Map()
  let flowCacheView = ''
  let lastRenderSignature = ''
  function cachedFlows(key, current) {
    const hit = flowCache.get(key)
    if (!hit) {
      return null
    }
    flowCache.delete(key)
    const dx = current.x - hit.x
    const dy = current.y - hit.y
    if (dx === 0 && dy === 0) {
      return hit.flows
    }
    return hit.flows.map(flow => ({ ...flow, points: flow.points.map(p => ({ ...p, point: [p.point[0] + dx, p.point[1] + dy] })) }))
  }
  let flowTransform = d3.zoomIdentity
  let flowRequest = 0

  let heatKey = ''
  let heatTransform = d3.zoomIdentity
  let heatOrigin = { x0: 0, y0: 0 }

  let heatRequest = 0
  async function drawHeat() {
    if (!heatLayer) {
      return
    }
    const current = transform
    const chain = flowChain
    const key = showCrossHeat && chain.length
      ? `${chain.map(entry => entry.record).join(',')}|${current.k}|${current.x}|${current.y}`
      : ''
    if (key === heatKey) {
      return
    }
    heatKey = key
    const request = ++heatRequest
    if (key === '') {
      heatTransform = current
      heatG.selectAll('*').remove()
      return
    }
    pending++
    try {
      const crossings = await findCrossingsAsync(chain)
      // Une vue plus récente a été demandée entre-temps : on laisse celle-là se dessiner
      if (request !== heatRequest || !heatLayer) {
        return
      }
      heatTransform = current
      const vb = visibleBox()
      heatOrigin = { x0: vb.x0, y0: vb.y0 }
      heatLayer.attr('transform', `translate(${vb.x0}, ${vb.y0})`)
      heatG.selectAll('*').remove()
      drawCrossHeat(heatG, crossings.points, projection, current, vb)
    } catch (e) {
      console.error(e)
      if (request === heatRequest) {
        heatKey = ''
      }
    } finally {
      pending--
    }
  }

  const FLOW_OPACITY = 0.8
  const flowStroke = (f, maxTime) => flowTimeColor(f.t / maxTime)
  const flowEnd = (f, maxTime) => f.t2 === undefined ? null : flowTimeColor(f.t2 / maxTime)

  function resetFlowCacheIfViewChanged(viewKey) {
    if (viewKey !== flowCacheView) {
      flowCache.clear()
      flowCacheView = viewKey
    }
  }

  // Chargement du module de mise en page, réessayé en cas de coupure réseau passagère
  async function loadLayout() {
    for (let attempt = 0; ; attempt++) {
      try {
        return await import('../../../flowmap/flowpat-layout/index.js')
      } catch (e) {
        if (attempt >= 2) {
          throw e
        }
        await new Promise(resolve => setTimeout(resolve, 800 * (attempt + 1)))
      }
    }
  }

  async function computeEntryFlows(entry, current, viewKey) {
    const layout = await loadLayout()
    const cacheKey = entry.record

    let flows = cachedFlows(cacheKey, current)
    if (!flows) {
      const nodes = layout.toNodeDict(entry.graph)
      alignStart(nodes, entry.anchor)
      for (const node of Object.values(nodes)) {
        const [x, y] = current.apply(projection([node.lon, node.lat]))
        node.lon = x
        node.lat = y
      }
      flows = await layout.computeFlowMap(nodes, FLOW_WIDTH)
      layout.adjustControlPointDistance(flows, 1)
      if (flowCacheView !== viewKey) {
        return flows
      }
    }

    flowCache.set(cacheKey, { flows, x: current.x, y: current.y })
    if (flowCache.size > MAX_CACHED_FLOWMAPS) {
      flowCache.delete(flowCache.keys().next().value)
    }
    return flows
  }

  function withTimes(entry, flows, index) {
    return flows.map(flow => ({ ...flow, t: entry.offset + flow.time, t2: endTime(entry, flow), e: index }))
  }

  async function drawFlowmap(quiet = false) {
    try {
      await track(() => drawFlowmapNow(quiet), !quiet)
    } catch (e) {
      console.error(e)
      flowBusy = false
      flowNotice = 'The flowmaps could not be computed'
    }
  }

  async function drawFlowmapNow(quiet = false) {
    const myRequest = ++flowRequest
    drawHeat()
    const merged = !showCrossHeat && flowChain.length > 1
    const renderSignature = flowChain.length === 0 ? '' : `${transform.k}|${width}|${height}|${merged ? `M${flowRadius}/${flowWindow}` : ''}|${flowChain.map(entry => `${entry.record}:${entry.offset}`).join(',')}`
    if (renderSignature !== '' && renderSignature === lastRenderSignature && flowData.length > 0) {
      flowBusy = false
      return
    }
    lastRenderSignature = ''
    if (flowChain.length === 0) {
      clearFlows()
      return
    }
    const current = transform
    let chain = [...flowChain]
    let mergeFailed = false
    if (merged) {
      flowBusy = true
      flowNotice = 'Loading…'  // « Computing… » seulement si le serveur calcule vraiment (voir fetchMerged)
      if (!quiet) {
        await new Promise(resolve => setTimeout(resolve, MERGE_DELAY))
        if (myRequest !== flowRequest) {
          return
        }
      }
      try {
        const entry = await fetchMerged(chain, myRequest)
        if (!entry) {
          return
        }
        chain = [entry]
        flowNotice = ''
      } catch (e) {
        if (myRequest !== flowRequest) {
          return
        }
        mergeFailed = true
        flowNotice = `Merge failed: ${e.message}`
        flowBusy = false
      }
    }
    const maxTime = d3.max(chain, entry => entry.offset + (d3.max(entry.graph.nodes, n => n.time) || 0)) || 1
    flowMaxTime = Math.round(maxTime)
    if (showCrossHeat) {
      // La heatmap des croisements n'a pas besoin de la mise en page des flowmaps (calcul long, canvas caché)
      flowBusy = false
      if (flowAll) {
        flowAllCount = flowChain.length
      }
      clearFlows()
      return
    }
    const viewKey = `${current.k}|${width}|${height}`
    resetFlowCacheIfViewChanged(viewKey)
    flowBusy = chain.length > 10
    if (flowAll) {
      flowAllCount = flowChain.length
    }
    const all = []
    for (let i = 0; i < chain.length; i += FLOW_BATCH) {
      if (myRequest !== flowRequest) {
        return
      }
      const batch = chain.slice(i, i + FLOW_BATCH)
      const results = await Promise.all(batch.map(async (entry, k) => {
        const flows = await computeEntryFlows(entry, current, viewKey)
        return withTimes(entry, flows, i + k)
      }))
      all.push(...results.flat())
    }
    if (myRequest !== flowRequest) {
      return
    }
    flowBusy = false
    flowTransform = current
    const drawn = await renderFlows(all, maxTime)
    if (!drawn || myRequest !== flowRequest) {
      return
    }
    if (!mergeFailed) {
      lastRenderSignature = renderSignature
    }
  }

  let flowData = []
  let flowCanvasEl = $state()
  let flowCtx = null
  let flowPaintToken = 0
  let flowPaintedAt = d3.zoomIdentity
  const nextTurn = () => new Promise(resolve => setTimeout(resolve, 0))

  function setFlowTransform(context) {
    const zoomChange = transform.k / flowTransform.k
    const x = transform.x - flowTransform.x * zoomChange
    const y = transform.y - flowTransform.y * zoomChange
    context.setTransform(ratio * scale * zoomChange, 0, 0, ratio * scale * zoomChange, ratio * (offX + scale * x), ratio * (offY + scale * y))
  }

  function clearFlows() {
    flowData = []
    flowPaintToken++
    if (flowCtx && flowCanvasEl) {
      flowCtx.setTransform(1, 0, 0, 1, 0, 0)
      flowCtx.clearRect(0, 0, flowCanvasEl.width, flowCanvasEl.height)
    }
  }

  async function paintFlows(sliced = true) {
    if (!flowCanvasEl || !flowCtx) {
      return true
    }
    return track(() => paintFlowsNow(sliced), false)
  }

  async function paintFlowsNow(sliced) {
    const token = ++flowPaintToken
    flowPaintedAt = transform
    flowCanvasEl.style.transform = ''
    const context = flowCtx
    context.setTransform(1, 0, 0, 1, 0, 0)
    context.clearRect(0, 0, flowCanvasEl.width, flowCanvasEl.height)
    if (flowData.length === 0) {
      return true
    }
    setFlowTransform(context)
    const line = d3.line().curve(d3.curveBasis).context(context)
    let sliceStart = performance.now()
    for (const flow of flowData) {
      context.beginPath()
      line(flow.points.map(step => step.point))
      const endColor = flowEnd(flow, lastFlowMax)
      if (endColor) {
        const start = flow.points[0].point
        const end = flow.points[flow.points.length - 1].point
        const gradient = context.createLinearGradient(start[0], start[1], end[0], end[1])
        gradient.addColorStop(0, flowStroke(flow, lastFlowMax))
        gradient.addColorStop(1, endColor)
        context.strokeStyle = gradient
      } else {
        context.strokeStyle = flowStroke(flow, lastFlowMax)
      }
      context.lineWidth = flow.weight > 0 ? flow.weight : 1e-6
      context.globalAlpha = FLOW_OPACITY
      context.stroke()
      if (sliced && performance.now() - sliceStart > 12) {
        await nextTurn()
        if (token !== flowPaintToken) {
          return false
        }
        sliceStart = performance.now()
      }
    }
    context.globalAlpha = 1
    return token === flowPaintToken
  }

  function renderFlows(flows, maxTime) {
    lastFlowMax = maxTime
    flows.sort((a, b) => a.t - b.t)
    flowData = flows
    return paintFlows(true)
  }

  function flowsToSvg() {
    if (flowData.length === 0) {
      return ''
    }
    const line = d3.line().curve(d3.curveBasis)
    const zoomChange = transform.k / flowTransform.k
    const x = transform.x - flowTransform.x * zoomChange
    const y = transform.y - flowTransform.y * zoomChange
    const round = value => Math.round(value * 10) / 10
    const gradients = []
    const paths = flowData.map((flow, number) => {
      let stroke = flowStroke(flow, lastFlowMax)
      const endColor = flowEnd(flow, lastFlowMax)
      if (endColor) {
        const [x1, y1] = flow.points[0].point
        const [x2, y2] = flow.points[flow.points.length - 1].point
        gradients.push(`<linearGradient id="flow${number}" gradientUnits="userSpaceOnUse" x1="${round(x1)}" y1="${round(y1)}" x2="${round(x2)}" y2="${round(y2)}">`
          + `<stop offset="0" stop-color="${stroke}"/><stop offset="1" stop-color="${endColor}"/></linearGradient>`)
        stroke = `url(#flow${number})`
      }
      return `<path d="${line(flow.points.map(p => p.point))}" fill="none" stroke="${stroke}" stroke-width="${flow.weight}" stroke-opacity="${round(FLOW_OPACITY * flowOpacity * 100) / 100}"/>`
    })
    const defs = gradients.length > 0 ? `<defs>${gradients.join('')}</defs>` : ''
    return `<g transform="translate(${x}, ${y}) scale(${zoomChange})">${defs}${paths.join('')}</g>`
  }

  const endTime = (entry, f) => entry.times ? entry.offset + (entry.times.get(String(f.points[0].childId)) ?? f.time) : undefined
  const MERGE_DELAY = 400
  const mergedMemo = new Map()
  async function fetchMerged(chain, request) {
    const records = chain.map(entry => entry.record)
    const post = await fetchRetry(`${API}/flowmap-merge`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ records, radius: flowRadius, window: flowWindow, version: mergeVersion }),
      signal: currentSignal()
    })
    if (!post.ok) {
      throw new Error((await post.json().catch(() => ({}))).detail || `server error ${post.status}`)
    }
    const { key, status: postStatus } = await post.json()
    if (postStatus === 'running') {
      flowNotice = 'Computing the merged flowmap…'
    }
    startWaiting(key)
    try {
      return await waitMerged(key, chain, request)
    } finally {
      stopWaiting(key)
    }
  }

  async function waitMerged(key, chain, request) {
    let raw = mergedMemo.get(key)
    if (!raw) {
      for (;;) {
        const statusResponse = await fetchRetry(`${API}/flowmap-merge/${key}`, { signal: currentSignal() })
        if (!statusResponse.ok) {
          throw new Error(statusResponse.status === 404 ? 'the computation was lost (server restarted?), try again' : `server error ${statusResponse.status}`)
        }
        const status = await statusResponse.json()
        if (request !== flowRequest) {
          return null
        }
        if (status.status === 'done') {
          break
        }
        if (status.status === 'error') {
          throw new Error(status.message || 'computation failed')
        }
        if (status.status === 'stopped') {  // arrêtée (par « Stop » d'une autre fenêtre) : sans cela, on attendait indéfiniment
          throw new Error('the computation was stopped')
        }
        await new Promise(resolve => setTimeout(resolve, 1000))
      }
      raw = await getJson(`${API}/flowmap-merge/${key}/graph`)
      mergedMemo.set(key, raw)
      if (mergedMemo.size > 3) {
        mergedMemo.delete(mergedMemo.keys().next().value)
      }
    }
    return scaleMerged(raw, key, chain)
  }

  function moveFlowmap() {
    const k = transform.k / heatTransform.k
    const move = `translate(${transform.x - heatTransform.x * k}, ${transform.y - heatTransform.y * k}) scale(${k}) translate(${heatOrigin.x0}, ${heatOrigin.y0})`
    heatLayer.attr('transform', move)
  }

  let svgEl = $state()
  let analysisSvgEl = $state()
  let canvasEl = $state()
  let lassoLayer
  let lassoPoints = null
  let lassoJustDone = false

  function lassoStart(event) {
    if (!(event.shiftKey || lassoMode) || readonly || blocked || event.button !== 0) {
      return
    }
    event.stopImmediatePropagation()
    lassoPoints = [d3.pointer(event, svgEl)]
    flowMenu = null
    hoveredStation = null
    drawPoints()
    window.addEventListener('mousemove', lassoMove)
    window.addEventListener('mouseup', lassoEnd)
  }

  function lassoMove(event) {
    lassoPoints.push(d3.pointer(event, svgEl))
    lassoLayer.attr('d', 'M' + lassoPoints.map(p => p.join(',')).join('L') + 'Z')
  }

  function lassoEnd() {
    window.removeEventListener('mousemove', lassoMove)
    window.removeEventListener('mouseup', lassoEnd)
    const polygon = lassoPoints
    lassoPoints = null
    lassoLayer.attr('d', null)
    lassoJustDone = true
    setTimeout(() => { lassoJustDone = false })
    lassoMode = false
    if (polygon.length < 3) {
      return
    }
    const items = []
    for (const list of flowByStation.values()) {
      const [px, py] = projection([list[0].lon, list[0].lat])
      if (d3.polygonContains(polygon, [transform.x + px * transform.k, transform.y + py * transform.k])) {
        items.push(...list)
      }
    }
    if (editing) {
      const have = new Set(flowChain.map(entry => entry.record))
      const fresh = items.filter(item => !have.has(item.record))
      if (fresh.length === 0) {
        flowNotice = 'Nothing new inside the lasso'
      } else {
        addFlowmaps(fresh)
      }
    } else {
      lassoZone = polygon.map(([x, y]) => projection.invert([(x - transform.x) / transform.k, (y - transform.y) / transform.k]))
      flowZone = true
      followZone(true)
    }
  }

  const toScreen = p => {
    const [px, py] = projection([p.lon, p.lat])
    return [transform.x + px * transform.k, transform.y + py * transform.k]
  }

  function onClick(event) {
    if (lassoJustDone || readonly || blocked) {
      return
    }
    const [mx, my] = d3.pointer(event, svgEl)
    onFlowClick(mx, my)
  }

  let width = 0
  let height = 0
  let projection
  let path
  let heatG
  let heatLayer
  let lastFlowMax = 1
  let ctx
  let ratio = 1
  let drawn = []
  let transform = d3.zoomIdentity
  let zoomK = 1

  let svg
  let zoom

  let bgEl = $state()
  let bgCtx
  let landBase2D = null
  let landDetail2D = null
  let borders2D = null
  let bgDrawing = false

  let scale = 1
  let offX = 0
  let offY = 0

  function visibleBox() {
    if (!canvasEl) {
      return { x0: 0, y0: 0, x1: width, y1: height }
    }
    const x0 = -offX / scale
    const y0 = -offY / scale
    return { x0, y0, x1: x0 + canvasEl.width / ratio / scale, y1: y0 + canvasEl.height / ratio / scale }
  }

  function resize() {
    if (!svgEl || !canvasEl || !bgEl) {
      return
    }
    const rect = svgEl.getBoundingClientRect()
    if (rect.width === 0 || rect.height === 0) {
      return
    }
    scale = Math.min(rect.width / width, rect.height / height)
    offX = (rect.width - width * scale) / 2
    offY = (rect.height - height * scale) / 2
    ratio = window.devicePixelRatio || 1
    const w = Math.round(rect.width * ratio)
    const h = Math.round(rect.height * ratio)
    const flowsLost = !!flowCanvasEl && (flowCanvasEl.width !== w || flowCanvasEl.height !== h)
    for (const c of [flowCanvasEl, canvasEl, bgEl]) {
      if (c && (c.width !== w || c.height !== h)) { c.width = w; c.height = h }
    }
    drawBackground()
    drawPoints()
    if (flowsLost && flowData.length > 0) {
      paintFlows(true)
    }
  }

  let bgDrawnAt = d3.zoomIdentity
  let pointsDrawnAt = d3.zoomIdentity
  let settleTimer = 0

  function cssFrom(drawn) {
    const k = transform.k / drawn.k
    const x = transform.x - drawn.x * k
    const y = transform.y - drawn.y * k
    if (k === 1 && x === 0 && y === 0) {
      return ''
    }
    return `translate(${offX * (1 - k) + scale * x}px, ${offY * (1 - k) + scale * y}px) scale(${k})`
  }

  function shiftCanvases() {
    if (bgEl) {
      bgEl.style.transform = cssFrom(bgDrawnAt)
    }
    if (canvasEl) {
      canvasEl.style.transform = cssFrom(pointsDrawnAt)
    }
    if (flowCanvasEl) {
      flowCanvasEl.style.transform = cssFrom(flowPaintedAt)
    }
    if (!settleTimer) {
      settleTimer = setTimeout(settleCanvases, 100)
    }
  }

  function settleCanvases() {
    clearTimeout(settleTimer)
    settleTimer = 0
    drawBackground()
    drawPoints()
  }

  function settleAll() {
    settleCanvases()
    if (flowData.length > 0 && transform.k === flowTransform.k) {
      paintFlows(true)
    }
  }

  function drawBackground() {
    if (bgDrawing || !bgCtx) {
      return
    }
    bgDrawing = true
    requestAnimationFrame(() => {
      bgDrawing = false
      if (!bgEl || !bgCtx) {
        return
      }
      bgDrawnAt = transform
      bgEl.style.transform = ''
      const k = transform.k
      const unit = scale * k
      bgCtx.setTransform(1, 0, 0, 1, 0, 0)
      bgCtx.clearRect(0, 0, bgEl.width, bgEl.height)
      bgCtx.setTransform(ratio * unit, 0, 0, ratio * unit, ratio * (offX + scale * transform.x), ratio * (offY + scale * transform.y))

      const land = detailShown && landDetail2D ? landDetail2D : landBase2D
      bgCtx.fillStyle = MAP.land
      bgCtx.fill(land)
      bgCtx.lineWidth = 1 / unit
      bgCtx.strokeStyle = MAP.landStroke
      bgCtx.stroke(land)

      bgCtx.lineWidth = 0.5 / unit
      bgCtx.strokeStyle = MAP.border
      bgCtx.setLineDash([3 / unit, 2 / unit])
      bgCtx.stroke(borders2D)
      bgCtx.setLineDash([])
    })
  }

  const DETAIL_ZOOM = 6
  let coastBase = null
  let coastDetail = null
  let coastLoading = false
  let detailShown = false

  async function updateCoast() {
    const wantDetail = zoomK >= DETAIL_ZOOM
    if (wantDetail && coastDetail === null && !coastLoading) {
      coastLoading = true
      try {
        coastDetail = await getJson(coastUrl)
      } catch (e) {
        console.error(e)
        coastLoading = false
        return
      }
      return updateCoast()
    }
    if (wantDetail && coastDetail === null) {
      return
    }
    if (wantDetail === detailShown) {
      return
    }
    detailShown = wantDetail
    if (wantDetail && landDetail2D === null) {
      landDetail2D = new Path2D(path(coastDetail))
    }
    drawBackground()
  }

  function landShape() {
    const land = feature(worldTopo, worldTopo.objects.land).features[0].geometry
    const parts = land.coordinates.filter(rings =>
      d3.geoArea({ type: 'Polygon', coordinates: rings }) < 2 * Math.PI)
    return { type: 'MultiPolygon', coordinates: parts }
  }

  onMount(() => {
    syncChoices()
    const rect = svgEl.getBoundingClientRect()
    width = rect.width
    height = rect.height
    ratio = window.devicePixelRatio || 1

    projection = d3.geoMercator().fitExtent([[0, 0], [width, height]], BOUNDS)
    path = d3.geoPath(projection)

    svg = d3.select(svgEl).attr('viewBox', `0 0 ${width} ${height}`)

    const coastKey = `${width}x${height}`
    let coast = coastCache.get(coastKey)
    if (!coast) {
      const base = landShape()
      coast = {
        coastBase: base,
        landBase2D: new Path2D(path(base)),
        borders2D: new Path2D(path(mesh(worldTopo, worldTopo.objects.countries, (a, b) => a !== b))),
      }
      coastCache.set(coastKey, coast)
    }
    coastBase = coast.coastBase
    landBase2D = coast.landBase2D
    borders2D = coast.borders2D
    bgCtx = bgEl.getContext('2d')

    const analysisSvg = d3.select(analysisSvgEl).attr('viewBox', `0 0 ${width} ${height}`)
    heatLayer = analysisSvg.append('g').attr('pointer-events', 'none')
    heatG = heatLayer.append('g')

    lassoLayer = analysisSvg.append('path')
      .attr('fill', 'rgba(214, 39, 40, 0.08)')
      .attr('stroke', FLOWMAP_STROKE)
      .attr('stroke-dasharray', '5 4')
      .attr('pointer-events', 'none')

    ctx = canvasEl.getContext('2d')
    flowCtx = flowCanvasEl.getContext('2d')

    zoom = d3.zoom()
      .filter(event => !computing() && !(wheelNeedsCtrl && event.type === 'wheel' && !event.ctrlKey && !event.metaKey) && !((event.shiftKey || lassoMode) && event.type !== 'wheel') && (!event.ctrlKey || event.type === 'wheel') && !event.button)
      .scaleExtent([1, 256])
      .translateExtent([[0, 0], [width, height]])
      .on('zoom', event => {
        transform = event.transform
        zoomK = event.transform.k
        zoomed = transform.k !== 1 || transform.x !== 0 || transform.y !== 0
        lastZoomAt = performance.now()
        if (!applyingSync) {
          deferredSync = null
          onzoomed?.(sharedView())
        }
        moveFlowmap()
        shiftCanvases()
      })
      .on('start', () => {
        if (!applyingSync) {
          ongesture?.(true)
        }
      })
      .on('end', () => {
        if (!applyingSync) {
          ongesture?.(false)
        }
        lastZoomAt = performance.now()
        settleAll()
        clearTimeout(endTimer)
        if (applyingSync) {
          endTimer = setTimeout(afterMove, 200)
        } else {
          afterMove()
        }
      })

    svg.call(zoom)
    svg.on('mousedown.lasso', lassoStart, true)
    svg.on('click.map', onClick)

    resize()
    const observer = new ResizeObserver(resize)
    observer.observe(svgEl)

    let ratioQuery
    const watchRatio = () => {
      ratioQuery = window.matchMedia(`(resolution: ${window.devicePixelRatio}dppx)`)
      ratioQuery.addEventListener('change', onRatioChange, { once: true })
    }
    const onRatioChange = () => {
      resize()
      watchRatio()
    }
    watchRatio()

    if (source) {
      displaySource(source)
    }

    return () => {
      observer.disconnect()
      ratioQuery?.removeEventListener('change', onRatioChange)
    }
  })

  function getResolution() {
    return Math.min(9, 2 + Math.floor(Math.log2(zoomK)))
  }

  function getPointRadius() {
    return Math.min(RADIUS_MAX, RADIUS * Math.pow(zoomK, 0.4)) / scale
  }

  let drawing = false

  function drawPoints() {
    if (drawing) {
      return
    }
    drawing = true
    requestAnimationFrame(() => {
      drawing = false
      if (!canvasEl || !ctx) {
        return
      }
      pointsDrawnAt = transform
      canvasEl.style.transform = ''
      ctx.setTransform(1, 0, 0, 1, 0, 0)
      ctx.clearRect(0, 0, canvasEl.width, canvasEl.height)
      if (switching) {
        return
      }
      paintPoints(ctx, ratio)
    })
  }

  function paintPoints(ctx, ratio) {
    const box = visibleBox()
    const radius = getPointRadius()

    const stationsInMenu = new Set()
    if (flowMenu) {
      for (const item of flowMenu.items) {
        stationsInMenu.add(item.id)
      }
    }

    const isOnScreen = (x, y, margin) => {
      return x >= box.x0 - margin && x <= box.x1 + margin && y >= box.y0 - margin && y <= box.y1 + margin
    }
    const drawCircle = (x, y, circleRadius) => {
      ctx.beginPath()
      ctx.arc(x, y, circleRadius, 0, 2 * Math.PI)
    }
    const useNormalStroke = () => {
      ctx.lineWidth = STROKE / scale
      ctx.strokeStyle = POINT_STROKE
    }
    const mustBeShown = stationId => {
      return chainStations.has(stationId) || stationsInMenu.has(stationId) || (editing && flowByStation.has(stationId))
    }
    const drawStartPoint = (x, y) => {
      ctx.fillStyle = FADED_POINT
      useNormalStroke()
      drawCircle(x, y, radius)
      ctx.fill()
      ctx.stroke()
      ctx.lineWidth = 2 / scale
      ctx.strokeStyle = REF_STROKE
      drawCircle(x, y, radius * 1.8)
      ctx.stroke()
    }
    const drawNeighborPoint = (x, y, weight) => {
      ctx.fillStyle = candidateColor(weight)
      ctx.lineWidth = 1.5 / scale
      ctx.strokeStyle = '#222'
      drawCircle(x, y, radius * 1.3)
      ctx.fill()
      ctx.stroke()
    }

    ctx.setTransform(ratio * scale, 0, 0, ratio * scale, ratio * offX, ratio * offY)
    useNormalStroke()
    ctx.globalAlpha = 1

    for (const station of drawn) {
      const x = transform.x + station.x * transform.k
      const y = transform.y + station.y * transform.k
      const stationId = station.d.id

      let isDrawn = isOnScreen(x, y, radius)
      if (hideObs && !mustBeShown(stationId)) {
        isDrawn = false
      }
      if (flowChain.length > 0 && !candidates.has(stationId) && !mustBeShown(stationId)) {
        isDrawn = false
      }

      if (isDrawn) {
        ctx.fillStyle = station.color
        drawCircle(x, y, radius)
        ctx.fill()
        ctx.stroke()
      }
    }

    for (const station of drawn) {
      const stationId = station.d.id
      const x = transform.x + station.x * transform.k
      const y = transform.y + station.y * transform.k

      if ((chainStations.has(stationId) || stationId === hoveredStation) && isOnScreen(x, y, radius)) {
        ctx.lineWidth = 2 / scale
        drawCircle(x, y, radius * 1.8)
        if (stationId === hoveredStation) {
          ctx.strokeStyle = FLOWMAP_STROKE
        } else {
          ctx.strokeStyle = REF_STROKE
        }
        ctx.stroke()
      }
    }

    const stationsOnMap = new Set()
    for (const station of drawn) {
      stationsOnMap.add(station.d.id)
    }
    const startsAlreadyDrawn = new Set()
    for (const entry of flowChain) {
      if (!stationsOnMap.has(entry.id) && !startsAlreadyDrawn.has(entry.id)) {
        startsAlreadyDrawn.add(entry.id)
        const [x, y] = toScreen(entry.anchor)
        if (isOnScreen(x, y, radius)) {
          drawStartPoint(x, y)
        }
      }
    }
    useNormalStroke()

    for (const neighbor of candidates.values()) {
      if (neighbor.lat !== null && neighbor.lat !== undefined) {
        const [x, y] = toScreen(neighbor)
        if (isOnScreen(x, y, 2 * radius)) {
          drawNeighborPoint(x, y, neighbor.weight)
        }
      }
    }
    useNormalStroke()
  }

  let pointsRequest = 0

  async function loadPoints() {
    pointsRequest++
    const myRequest = pointsRequest

    const topLeft = projection.invert(transform.invert([0, 0]))
    const bottomRight = projection.invert(transform.invert([width, height]))
    if (![...topLeft, ...bottomRight].every(Number.isFinite)) {
      return
    }
    const newView = { lat_max: topLeft[1], lon_min: topLeft[0], lat_min: bottomRight[1], lon_max: bottomRight[0] }
    if (JSON.stringify(newView) !== JSON.stringify(view)) {
      view = newView
    }

    const vb = visibleBox()
    const mx = (vb.x1 - vb.x0) / 2
    const my = (vb.y1 - vb.y0) / 2
    const loadTopLeft = projection.invert(transform.invert([vb.x0 - mx, vb.y0 - my]))
    const loadBottomRight = projection.invert(transform.invert([vb.x1 + mx, vb.y1 + my]))
    if (![...loadTopLeft, ...loadBottomRight].every(Number.isFinite)) {
      return
    }
    const stationsUrl = `${API}/stations?ranges=${enc(ranges)}&species=${enc(species)}&res=${getResolution()}`
      + `&lat_max=${loadTopLeft[1]}&lon_min=${loadTopLeft[0]}`
      + `&lat_min=${loadBottomRight[1]}&lon_max=${loadBottomRight[0]}`

    let points
    try {
      points = await getJson(stationsUrl)
    } catch (e) {
      console.error(e)
      return
    }
    if (myRequest !== pointsRequest) {
      return
    }

    maxCount = d3.max(points, station => station.count) || 1
    const color = countColorScale(maxCount)
    points.sort((a, b) => a.count - b.count)
    drawn = points.map(d => {
      const [x, y] = projection([d.lon, d.lat])
      return { x, y, color: color(d.count), d }
    })
    drawPoints()
  }

  function deferHeavy(work) {
    pending++
    requestAnimationFrame(() => setTimeout(() => {
      try { work() } finally { pending-- }
    }, 0))
  }

  $effect(() => {
    showCrossHeat
    if (ctx) {
      untrack(() => deferHeavy(() => drawHeat()))
    }
  })

  let theme = $derived.by(() => { setDark(dark); return dark })

  $effect(() => {
    dark
    setDark(dark)
    if (!ctx) {
      return
    }
    untrack(() => {
      heatKey = ''
      drawBackground()
      paintFlows()
      drawHeat()
      loadPoints()
    })
  })

  let applyingSync = false
  let endTimer
  function afterMove() {
    updateCoast()
    if (flowChain.length > 0) {
      drawFlowmap(true)
    } else {
      drawHeat()
    }
    loadPoints()
  }
  // Vue partagée entre cartes de tailles différentes : centre géographique + échelle en pixels d'écran
  function sharedView() {
    const [cx, cy] = transform.invert([width / 2, height / 2])
    const [lon, lat] = projection.invert([cx, cy])
    return { lon, lat, zoom: transform.k * projection.scale() * scale }
  }

  // Vue partagée (comparaison) : une carte qui calcule n'est pas déplacée par les autres (cela annulerait son calcul) ;
  // la vue reçue est gardée et appliquée dès qu'elle a fini. Si on déplace soi-même la carte, on oublie la vue en attente.
  let deferredSync = null
  function applySync(t) {
    if (!t || !svg || !zoom || !projection) {
      return
    }
    const k = Math.min(256, Math.max(1, t.zoom / (projection.scale() * scale)))
    const [px, py] = projection([t.lon, t.lat])
    const x = width / 2 - k * px
    const y = height / 2 - k * py
    if (Math.abs(k - transform.k) < 1e-6 * k && Math.abs(x - transform.x) < 0.5 && Math.abs(y - transform.y) < 0.5) {
      return
    }
    applyingSync = true
    try { svg.call(zoom.transform, d3.zoomIdentity.translate(x, y).scale(k)) } finally { applyingSync = false }
  }
  $effect(() => {
    const t = syncTransform
    if (!t || !svg || !zoom || !projection) {
      return
    }
    untrack(() => {
      if (busyNow) {
        deferredSync = t
      } else {
        deferredSync = null
        applySync(t)
      }
    })
  })
  $effect(() => {
    if (busyNow) {
      return
    }
    untrack(() => {
      if (deferredSync) {
        const t = deferredSync
        deferredSync = null
        applySync(t)
      }
    })
  })

  $effect(() => {
    source
    if (ctx && source) {
      untrack(() => displaySource(source))
    } else if (ctx && legendSide) {
      untrack(() => clearFlowmap())
    }
  })

  $effect(() => {
    editing
    if (ctx) {
      untrack(() => drawPoints())
    }
  })

  $effect(() => {
    showCrossHeat
    if (!showCrossHeat) { flowRadius; flowWindow }
    if (!flowCtx || untrack(() => flowChain.length < 1)) {
      return
    }
    const t = setTimeout(() => untrack(() => drawFlowmap()), 600)
    return () => clearTimeout(t)
  })

  $effect(() => {
    flowRadius
    flowWindow
    species
    showFlowNeighbors
    if (ctx) {
      untrack(() => scheduleCandidates())
    }
  })

  $effect(() => {
    ranges
    species
    if (!ctx) {
      return
    }
    untrack(() => loadFlowList())
  })

  $effect(() => {
    ranges
    species
    if (heatLayer) {
      untrack(() => loadPoints())
    }
  })

  $effect(() => {
    species
    untrack(() => {
      forgetSteps(stepHistory)
      updateUndoButtons()
    })
  })
</script>

<svelte:window onkeydown={onEscape} />

<div class="map-wrapper" class:lasso={lassoMode && !readonly}>
  <canvas bind:this={bgEl}></canvas>
  <svg bind:this={svgEl} class:busy={busyNow}></svg>
  <canvas bind:this={flowCanvasEl} class="flow-canvas" style="opacity: {flowOpacity};{showCrossHeat ? ' visibility: hidden;' : ''}"></canvas>
  <svg bind:this={analysisSvgEl} class="analysis-svg"></svg>
  <canvas bind:this={canvasEl}></canvas>
  {#if flowMenu}
    <div class="flow-menu" style="left: {flowMenu.x}px; top: {flowMenu.y}px">
      <div class="flow-menu-title">
        {flowMenu.items.length} flowmaps nearby
        <button type="button" class="close" aria-label="Close" onclick={closeFlowMenu}>×</button>
      </div>
      <ul>
        {#each flowMenu.items as item}
          {@const match = matchFor(item)}
          <li>
            <button type="button" class:match onclick={() => chooseFlowmap(item)}
              onmouseenter={() => hoverFlowItem(item)} onmouseleave={() => hoverFlowItem(null)}
              style={match ? `border-left-color: ${candidateColor(match.weight)}` : ''}>
              <span class="date">{item.date ?? 'No date'}</span>
              <span class="species">{item.species}</span>
              <span class="station">{item.station}</span>
              {#if match}
                <span class="match-label">Neighbor of the displayed flowmap · click to add it</span>
              {/if}
            </button>
          </li>
        {/each}
      </ul>
    </div>
  {/if}
  {#if blocked}<div class="veil" role="status"><div class="veil-box">
      <span class="spinner big"></span>
      Loading…
      <button type="button" class="stop-btn" onclick={stopComputations}>Stop</button>
    </div></div>{/if}
  {#key theme}
  {#if readonly && (flowNotice || busyNow)}<div class="map-notice" class:failed={flowNotice.startsWith('Merge failed')} role="status">{flowNotice ? flowNotice.replace(/^Merge failed: /, '') : 'Loading…'}</div>{/if}
  <div class="legends" class:right={legendSide === 'right'} class:blocked>
    {#if title}
      <div class="legend">
        <span class="title">Choice</span>
        <span class="val">{title}</span>
      </div>
    {/if}
    {#if flowShown && !showCrossHeat}
      <div class="legend">
        <span class="title">Days since 1st observation</span>
        <span class="lo">0</span>
        <div class="bar" style="background: {flowGradient()}"></div>
        <span>{flowMaxTime}</span>
      </div>
    {/if}
    {#if showCrossHeat && flowShown}
      <div class="legend">
        <span class="title">Crossing density</span>
        <span class="lo">low</span>
        <div class="bar" style="background: {crossingHeatGradient()}"></div>
        <span>high</span>
      </div>
    {/if}
    {#if candidateCount > 0}
      <div class="legend">
        <span class="title">{candidateCount} possible matches</span>
        <span class="lo">weak</span>
        <div class="bar" style="background: {candidateGradient()}"></div>
        <span>strong</span>
      </div>
    {/if}
    {#if !flowShown}
      <div class="legend">
        <span class="title">Observations per station</span>
        <span class="lo">0</span>
        <div class="bar" style="background: {countGradient()}"></div>
        <span>{maxCount}</span>
      </div>
    {/if}
  </div>
  {/key}
</div>

<style>
  .map-wrapper {
    position: relative;
    width: 100%;
    height: 100%;
    min-height: 300px;
    background: var(--sea);
    overflow: hidden;
    contain: layout paint;
    user-select: none;
    -webkit-user-select: none;
    -webkit-touch-callout: none;
  }
  canvas,
  svg {
    -webkit-user-drag: none;
  }
  .flow-menu {
    position: absolute;
    z-index: 3;
    width: 240px;
    max-height: 260px;
    display: flex;
    flex-direction: column;
    background: var(--overlay-strong);
    box-shadow: 0 6px 18px rgba(0, 0, 0, 0.25);
    font-size: 12px;
  }
  .flow-menu-title {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 6px 8px;
    font-weight: bold;
    border-bottom: 1px solid var(--border);
  }
  .flow-menu .close {
    width: auto;
    padding: 0 4px;
    background: none;
    color: var(--text);
    font-size: 16px;
    border: none;
    cursor: pointer;
  }
  .flow-menu ul {
    list-style: none;
    margin: 0;
    padding: 0;
    overflow-y: auto;
  }
  .flow-menu li button {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    width: 100%;
    padding: 5px 8px;
    border: none;
    border-bottom: 1px solid var(--border-2);
    background: none;
    color: var(--text);
    text-align: left;
    cursor: pointer;
  }
  .flow-menu li button:hover {
    background: var(--hover);
  }
  .flow-menu li button.match {
    border-left: 4px solid;
    background: var(--match-bg);
  }
  .flow-menu .match-label {
    margin-top: 2px;
    color: var(--match-text);
    font-size: 11px;
    font-weight: bold;
  }
  .flow-menu .date {
    font-weight: bold;
  }
  .flow-menu .station {
    color: var(--faint);
    font-size: 11px;
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .veil {
    position: absolute;
    inset: 0;
    z-index: 3;
    background: rgba(128, 128, 128, 0.45);
    backdrop-filter: grayscale(1) blur(1px);
    cursor: progress;
    pointer-events: none;
    animation: veil-in 0.3s ease-out;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .map-notice { position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%); z-index: 4; max-width: min(80%, 34rem); box-sizing: border-box; padding: 0.7rem 1rem; border-radius: 10px; text-align: center; font-size: 0.9rem; line-height: 1.35; pointer-events: none; background: var(--overlay-strong, rgba(20, 28, 40, 0.85)); color: var(--text, #fff); border: 1px solid var(--border, rgba(255, 255, 255, 0.25)); }
  .map-notice.failed { border-color: #e5534b; }
  .legends.blocked { opacity: 0.4; filter: grayscale(1); transition: opacity 0.3s; }
  @keyframes veil-in { from { opacity: 0; } to { opacity: 1; } }
  .veil-box {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px 20px;
    border-radius: 12px;
    background: var(--overlay-strong);
    color: var(--text);
    font-size: 15px;
    font-weight: bold;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
  }
  .stop-btn { pointer-events: auto; cursor: pointer; font: inherit; padding: 4px 12px; border-radius: 8px; border: 1px solid currentColor; background: transparent; color: inherit; }
  .spinner.big { width: 22px; height: 22px; border-width: 3px; }
  .spinner {
    width: 12px;
    height: 12px;
    border: 2px solid var(--border);
    border-top-color: #31a5fa;
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin {
    to { transform: rotate(360deg); }
  }
  .legends {
    z-index: 8;
    position: absolute;
    left: 10px;
    bottom: 10px;
    display: grid;
    grid-template-columns: 150px auto 90px auto;
    align-items: center;
    column-gap: 6px;
    row-gap: 3px;
    max-width: 85%;
    padding: 4px 8px;
    background: var(--overlay);
    font-size: 11px;
  }
  .legend {
    display: contents;
  }
  .legend .title {
    color: var(--muted);
  }
  .legend .lo {
    text-align: right;
  }
  .legend > .val {
    grid-column: 2 / -1;
  }
  .map-wrapper.lasso :global(svg) { cursor: crosshair; }
  .legends.right { left: auto; right: 10px; }
  .legend .val {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    color: var(--text);
  }
  .bar {
    width: 90px;
    height: 8px;
  }
  svg,
  canvas {
    position: absolute;
    width: 100%;
    height: 100%;
  }
  canvas {
    pointer-events: none;
    transform-origin: 0 0;
    will-change: transform;
  }
  svg.busy { cursor: progress; }
  svg.analysis-svg {
    pointer-events: none;
  }
</style>
