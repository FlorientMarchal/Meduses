<script>
  import { onMount } from 'svelte'
  import Carte from './lib/Carte.svelte'
  import Heatmap from './lib/Heatmap.svelte'
  import { schemeTableau10 } from 'd3'
  import lirmmLogo from './assets/lirmm-logo.jpg'
  import marbecLogo from './assets/marbec-logo.png'

  const API = 'http://127.0.0.1:8000/api'
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December']

  let showHex = $state(false)
  let colorPoints = $state(false)
  let multiple = $state(false)
  let showTips = $state(false)
  let voisins = $state(false)
  let radius = $state(50)
  let windowDays = $state(30)
  let focus = $state(null)
  let stationName = $state('')
  let stationDates = $state([])
  let refDate = $state(null)

  let speciesList = $state([])
  let speciesSearch = $state('')
  let species = $derived(speciesList.find(s => s.name === speciesSearch)?.id ?? '')
  let showSpeciesDropdown = $state(false)
  let filteredSpecies = $derived(
    speciesSearch === ''
      ? speciesList
      : speciesList.filter(s => s.name.toLowerCase().includes(speciesSearch.toLowerCase()))
  )

  function selectSpecies(s) {
    speciesSearch = s.name
    showSpeciesDropdown = false
  }

  function onSpeciesBlur() {
    setTimeout(() => { showSpeciesDropdown = false }, 150)
  }

  let yearFirst = $state(0)
  let yearLast = $state(0)
  let yearsLoaded = $state(false)

  let selections = $state([])
  let view = $state(null)

  onMount(async () => {
    const response = await fetch(`${API}/years`)
    const years = await response.json()
    yearFirst = years.min
    yearLast = years.max
    yearsLoaded = true

    const speciesResponse = await fetch(`${API}/species`)
    speciesList = await speciesResponse.json()
  })

  let yearMin = $derived(selections.length ? Math.min(...selections.map(r => r.y1)) : yearFirst)
  let yearMax = $derived(selections.length ? Math.max(...selections.map(r => r.y2)) : yearLast)
  let monthMin = $derived(selections.length ? Math.min(...selections.map(r => r.m1)) : 1)
  let monthMax = $derived(selections.length ? Math.max(...selections.map(r => r.m2)) : 12)

  let ranges = $derived(selections.map(r => `${r.y1}-${r.y2}:${r.m1}-${r.m2}`).join(','))

  let colorMode = $derived(
    yearMin !== yearMax ? 'year' : (monthMin !== monthMax ? 'month' : null)
  )
  let colorBy = $derived(
    multiple ? (selections.length > 0 ? 'selection' : null) : (colorPoints ? colorMode : null)
  )
  const selectionColor = i => schemeTableau10[i % schemeTableau10.length]

  let colorValues = $derived.by(() => {
    if (colorBy === null || colorBy === 'selection') return []
    const values = []
    const from = colorBy === 'year' ? yearMin : monthMin
    const to = colorBy === 'year' ? yearMax : monthMax
    for (let v = from; v <= to; v++) {
      const inside = selections.length === 0 || selections.some(r =>
        colorBy === 'year' ? (v >= r.y1 && v <= r.y2) : (v >= r.m1 && v <= r.m2))
      if (inside) values.push(v)
    }
    return values
  })

  function reset() {
    selections = []
  }

  function removeSelection(index) {
    selections = selections.filter((r, i) => i !== index)
  }

  function selectionLabel(r) {
    let years = `${r.y1} – ${r.y2}`
    if (r.y1 === r.y2) years = `${r.y1}`
    if (r.m1 === 1 && r.m2 === 12) return years
    if (r.m1 === r.m2) return `${MONTHS[r.m1 - 1]} ${years}`
    return `${MONTHS[r.m1 - 1]} – ${MONTHS[r.m2 - 1]} ${years}`
  }

  function periodLabel() {
    if (selections.length === 0) return `${yearFirst} – ${yearLast}`
    if (selections.length === 1) return selectionLabel(selections[0])
    return `${selections.length} selections`
  }

  $effect(() => {
    if (!voisins) focus = null
  })

  $effect(() => {
    species
    refDate = null
    stationDates = []
    if (focus !== null) loadDates(focus.id)
  })

  async function loadDates(id) {
    const response = await fetch(`${API}/station/${id}/dates?species=${species}`)
    const data = await response.json()
    if (focus === null || focus.id !== id) return
    stationName = data.station_id
    stationDates = data.dates
    refDate = data.dates.length > 0 ? data.dates[0].date : null
  }
</script>

<div class="page">
  <header>
    <h1>Jellyfish</h1>
    <div class="logos">
      <img src={lirmmLogo} alt="LIRMM" />
      <img src={marbecLogo} alt="MARBEC" class="marbec" />
    </div>
  </header>

  <aside class="left">
    <h2>Filters</h2>

    <label class="search">
      Taxonomy
      <div class="dropdown-wrap">
        <div class="combo" class:open={showSpeciesDropdown}>
          <input bind:value={speciesSearch} placeholder="All species"
            onfocus={() => showSpeciesDropdown = true} onblur={onSpeciesBlur} />
          <button type="button" class="chevron" tabindex="-1" aria-label="Open species list"
            onmousedown={(e) => e.preventDefault()}
            onclick={() => showSpeciesDropdown = !showSpeciesDropdown}>
            <svg width="12" height="8" viewBox="0 0 12 8"><path d="M1 1l5 5 5-5" stroke="currentColor" stroke-width="1.5" fill="none" stroke-linecap="round" stroke-linejoin="round" /></svg>
          </button>
        </div>
        {#if showSpeciesDropdown && filteredSpecies.length > 0}
          <ul class="dropdown">
            {#each filteredSpecies as s}
              <li>
                <button type="button" onmousedown={() => selectSpecies(s)}>
                  <span class="name">{s.name}{#if s.rank} <span class="rank">({s.rank})</span>{/if}</span>
                  <span class="count">{s.count} obs.</span>
                </button>
              </li>
            {/each}
          </ul>
        {/if}
      </div>
    </label>
    {#if speciesSearch !== ''}
      <button class="clear" onclick={() => speciesSearch = ''}>All species</button>
    {/if}

    <label class="check first">
      <input type="checkbox" bind:checked={showHex} />
      Show hexagons
    </label>
    <label class="check" class:disabled={colorMode === null || multiple}>
      <input type="checkbox" bind:checked={colorPoints} disabled={colorMode === null || multiple} />
      Color points by {colorMode === 'month' ? 'month' : 'year'}
    </label>
    <label class="check">
      <input type="checkbox" bind:checked={showTips} />
      Show map tooltips
    </label>
    <label class="check">
      <input type="checkbox" bind:checked={multiple} />
      Add multiple selections
    </label>
    <label class="check">
      <input type="checkbox" bind:checked={voisins} />
      Show neighbors
    </label>
    {#if voisins}
      <div class="neighbor">
        <label>Radius: {radius} km
          <input type="range" min="5" max="300" step="5" bind:value={radius} />
        </label>
        <label>Window: ± {windowDays} days
          <input type="range" min="1" max="90" bind:value={windowDays} />
        </label>
        {#if focus}
          <div>Station: {stationName}</div>
          {#if stationDates.length === 0}
            <div>No dates for this station</div>
          {:else}
            <select bind:value={refDate}>
              {#each stationDates as d}
                <option value={d.date}>{d.date} ({d.count} obs.)</option>
              {/each}
            </select>
          {/if}
          <button onclick={() => focus = null}>Exit neighbors</button>
        {:else}
          <div>Click a point on the map</div>
        {/if}
      </div>
    {/if}
    {#if selections.length > 1 || (multiple && selections.length > 0)}
      <ul class="chips">
        {#each selections as r, i}
          <li>
            {#if multiple}<i class="dot" style="background: {selectionColor(i)}"></i>{/if}
            <span class="text">{selectionLabel(r)}</span>
            <button class="x" onclick={() => removeSelection(i)} title="Remove">×</button>
          </li>
        {/each}
      </ul>
    {/if}
    <div class="period">Showing: {periodLabel()}</div>
    <button class="reset" disabled={selections.length === 0} onclick={reset}>
      Reset selection
    </button>
  </aside>

  <main class="map-area">
    <Carte bind:view bind:focus neighborMode={voisins} {radius} {windowDays} {refDate} {species}
      {showHex} {showTips} {colorBy} {colorValues} {ranges} selectionLabels={selections.map(selectionLabel)} />
  </main>

  <section class="heatmap-area">
    {#if yearsLoaded}
      <Heatmap {view} {species} {yearFirst} {yearLast} {selections} {multiple} onselect={list => selections = list} />
    {/if}
  </section>
</div>

<style>
  .page {
    display: grid;
    min-height: 100vh;
    gap: 1rem;
    padding: 0.5rem 1rem;
    box-sizing: border-box;
    grid-template-columns: 260px 2fr 1fr;
    grid-template-rows: auto auto auto;
    align-content: start;
    grid-template-areas:
      "header header  header"
      "left   map     map"
      "left   heatmap heatmap";
  }

  header { grid-area: header; display: flex; align-items: center; justify-content: space-between; margin: -0.4rem 0 -0.8rem; }
  header h1 { margin: 0; }
  .logos {
    display: flex;
    align-items: center;
    gap: 0.8rem;
  }
  .logos img {
    height: 56px;
    width: auto;
  }
  .logos img.marbec {
    height: 90px;
  }
  .left { grid-area: left; }
  .map-area {
    grid-area: map;
    min-width: 0;
    height: calc(100vh - 17.5vw - 60px);
    min-height: 300px;
  }
  .heatmap-area {
    grid-area: heatmap;
    min-width: 0;
  }
  .period {
    margin-top: 0.8rem;
    font-size: 0.85rem;
    font-weight: bold;
  }

  button {
    padding: 0.4rem 0.8rem;
    border: none;
    background: rgba(40, 40, 40, 0.85);
    color: #fff;
    cursor: pointer;
    width: 100%;
  }
  .search {
    display: block;
    font-size: 0.85rem;
    margin-bottom: 0.8rem;
  }
  .dropdown-wrap {
    position: relative;
    margin-top: 0.3rem;
  }
  .combo {
    display: flex;
    align-items: stretch;
    border: 1px solid #ccc;
    border-radius: 8px;
    background: var(--panel);
    overflow: hidden;
  }
  .combo.open {
    border-color: #6b8afd;
    box-shadow: 0 0 0 3px rgba(107, 138, 253, 0.25);
  }
  .combo input {
    flex: 1;
    min-width: 0;
    border: none;
    outline: none;
    padding: 0.5rem 0.6rem;
    font-size: 0.85rem;
    background: none;
  }
  .combo .chevron {
    flex: none;
    width: auto;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 0 0.7rem;
    border: none;
    border-left: 1px solid #ddd;
    background: #f1f3f6;
    color: #555;
  }
  .dropdown {
    position: absolute;
    top: calc(100% + 2px);
    left: 0;
    right: 0;
    z-index: 10;
    margin: 0;
    padding: 0;
    list-style: none;
    max-height: 220px;
    overflow-y: auto;
    background: var(--panel);
    border-radius: 8px;
    box-shadow: 0 8px 20px rgba(0, 0, 0, 0.18);
  }
  .dropdown li + li {
    border-top: 1px solid #eee;
  }
  .dropdown button {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 0.15rem;
    width: 100%;
    padding: 0.5rem 0.7rem;
    background: none;
    color: var(--text);
    text-align: left;
  }
  .dropdown button:hover {
    background: #e6ebf2;
  }
  .dropdown .name {
    font-size: 0.9rem;
  }
  .dropdown .name .rank {
    font-size: 0.8rem;
    color: #888;
  }
  .dropdown .count {
    font-size: 0.75rem;
    color: #888;
  }
  button.clear {
    margin-bottom: 0.8rem;
  }
  .check {
    display: block;
    margin-top: 0.8rem;
    cursor: pointer;
  }
  .check.first {
    margin-top: 0;
  }
  .check.disabled {
    opacity: 0.4;
    cursor: default;
  }
  .neighbor {
    margin-top: 0.6rem;
    font-size: 0.85rem;
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }
  .neighbor input,
  .neighbor select {
    width: 100%;
  }
  .chips {
    list-style: none;
    padding: 0;
    margin: 0.6rem 0 0;
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    font-size: 0.85rem;
  }
  .chips li {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0.2rem 0.2rem 0.2rem 0.5rem;
    background: #e6ebf2;
  }
  .dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    flex: none;
    margin-right: 0.4rem;
  }
  .chips .text {
    flex: 1;
  }
  button.x {
    width: auto;
    padding: 0 0.5rem;
    background: none;
    color: #333;
    font-size: 1rem;
  }
  button.reset {
    margin-top: 0.8rem;
  }
  button:disabled {
    opacity: 0.4;
    cursor: default;
  }

  @media (max-width: 1000px) {
    .page {
      grid-template-columns: 2fr 1fr;
      grid-template-areas:
        "header  header"
        "map     map"
        "heatmap heatmap"
        "left    left";
    }
    .map-area { height: 50vh; }
  }

  @media (max-width: 600px) {
    .page {
      grid-template-columns: 1fr;
      grid-template-areas:
        "header"
        "map"
        "heatmap"
        "left";
    }
    .map-area { height: 60vh; }
  }
</style>