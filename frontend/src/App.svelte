<script>
  import { onMount } from 'svelte'
  import Carte from './lib/Carte.svelte'
  import Heatmap from './lib/Heatmap.svelte'
  import { schemeTableau10 } from 'd3'

  const API = 'http://127.0.0.1:8000/api'
  const MONTHS = ['Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
    'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre']

  let showHex = $state(false)
  let colorPoints = $state(false)
  let multiple = $state(false)
  let showTips = $state(false)
  let voisins=$state(false)
  let radius = $state(50)
  let windowDays = $state(30)
  let focus = $state(null)        
  let stationName = $state('')
  let stationDates = $state([])
  let refDate = $state(null)     


  let yearFirst = $state(0)
  let yearLast = $state(0)
  let yearsLoaded = $state(false)

  let selections = $state([])
  let bounds = $state(null)

  onMount(async () => {
    const response = await fetch(`${API}/years`)
    const years = await response.json()
    yearFirst = years.min
    yearLast = years.max
    yearsLoaded = true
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
      const inside = selections.some(r =>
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
    return `${selections.length} sélections`
  }

  $effect(()=>{
    if (!voisins) focus = null
  })

  $effect(() => {
    refDate = null
    stationDates = []
    if (focus !== null) loadDates(focus.id)
  })

  async function loadDates(id){
    const response = await fetch(`${API}/station/${id}/dates`)
    const data = await response.json()
    if (focus === null || focus.id !== id)
      return
    stationName= data.station_id
    stationDates=data.dates
    refDate=data.dates.length>0 ? data.dates[0].date:null
  }
</script>

<div class="page">
  <header>
    <h1>Méduses</h1>
  </header>

  <aside class="left">
    <h2>Filtres</h2>
    <label class="check first">
      <input type="checkbox" bind:checked={showHex} />
      Afficher les hexagones
    </label>
    <label class="check" class:disabled={colorMode === null || multiple}>
      <input type="checkbox" bind:checked={colorPoints} disabled={colorMode === null || multiple} />
      Colorer les points par {colorMode === 'month' ? 'mois' : 'année'}
    </label>
    <label class="check">
      <input type="checkbox" bind:checked={showTips} />
      Afficher les infobulles de la carte
    </label>
    <label class="check">
      <input type="checkbox" bind:checked={multiple} />
      Ajouter plusieurs sélections
    </label>
    <label class="check">
      <input type="checkbox" bind:checked={voisins} />
      Affichage voisins
    </label>
    {#if voisins}
  <div class="neighbor">
    <label>Rayon : {radius} km
      <input type="range" min="5" max="300" step="5" bind:value={radius} />
    </label>
    <label>Fenêtre : ± {windowDays} jours
      <input type="range" min="1" max="90" bind:value={windowDays} />
    </label>
    {#if focus}
        <div>Station : {stationName}</div>
        {#if stationDates.length === 0}
          <div>Aucune date pour cette station</div>
        {:else}
          <select bind:value={refDate}>
            {#each stationDates as d}
              <option value={d.date}>{d.date} ({d.count} obs.)</option>
            {/each}
          </select>
        {/if}
        <button onclick={() => focus = null}>Quitter les voisins</button>
      {:else}
        <div>Clique sur un point de la carte</div>
      {/if}
    </div>
  {/if}
    {#if selections.length > 1 || (multiple && selections.length > 0)}
      <ul class="chips">
        {#each selections as r, i}
          <li>
            {#if multiple}<i class="dot" style="background: {selectionColor(i)}"></i>{/if}
            <span class="text">{selectionLabel(r)}</span>
            <button class="x" onclick={() => removeSelection(i)} title="Retirer">×</button>
          </li>
        {/each}
      </ul>
    {/if}
    <div class="period">Affichage : {periodLabel()}</div>
    <button class="reset" disabled={selections.length === 0} onclick={reset}>
      Réinitialiser la sélection
    </button>
  </aside>

  <main class="map-area">
<Carte bind:bounds bind:focus neighborMode={voisins} {radius} {windowDays} {refDate}
  {showHex} {showTips} {colorBy} {colorValues} {ranges} selectionLabels={selections.map(selectionLabel)} />
  </main>

  <section class="heatmap-area">
    {#if yearsLoaded}
      <Heatmap {bounds} {yearFirst} {yearLast} {selections} {multiple} onselect={list => selections = list}
        neighborCenter={voisins && focus ? focus : null} neighborRadius={radius} />
    {/if}
  </section>
</div>

<style>
  .page {
    display: grid;
    min-height: 100vh;
    gap: 1rem;
    padding: 1rem;
    box-sizing: border-box;
    grid-template-columns: 260px 2fr 1fr;
    grid-template-rows: auto auto auto;
    align-content: start;
    grid-template-areas:
      "header header  header"
      "left   map     map"
      "left   heatmap heatmap";
  }

  header { grid-area: header; }
  header h1 { margin: 0; }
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