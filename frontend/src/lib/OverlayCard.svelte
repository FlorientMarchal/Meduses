<script>
  // Fiche unique de la superposition : la période et l'espèce de chaque côté, puis des réglages communs aux deux.
  // Rien ne change à l'écran tant qu'on n'a pas cliqué sur « Show ».
  let {
    advanced = false, versions = ['v3'], draftA = $bindable(), draftB = $bindable(), speciesList = [], periodA = '', periodB = '', colorA, colorB,
    editSide = 'A', onedit, onswap, dirty = false, busy = false, notices = ['', ''], onshow,
  } = $props()

  let open = $state(true)
</script>

<div class="card" role="group" aria-label="Overlay settings" onpointerdown={e => e.stopPropagation()} onwheel={e => e.stopPropagation()}>
  <button type="button" class="head" onclick={() => open = !open} aria-expanded={open}>
    <b>Overlay</b>
    {#if busy}<span class="busy"><i class="spin"></i>loading…</span>{:else if dirty}<span class="dirty">not applied</span>{/if}
    <span class="chev">{open ? '▾' : '▸'}</span>
  </button>

  {#if open}
    {#each [['A', draftA, periodA, colorA], ['B', draftB, periodB, colorB]] as [side, d, period, color], i}
      <div class="side" class:active={editSide === side} style="--side: {color}" role="button" tabindex="0"
        onclick={() => onedit(side)} onkeydown={e => { if (e.key === 'Enter') onedit(side) }}>
        <div class="line"><b>{side}</b><span class="dot"></span><span class="period">{period}</span>
          {#if editSide === side}<span class="heat">heatmap</span>{/if}</div>
        <select value={d.species} onchange={e => { if (i === 0) draftA.species = e.target.value; else draftB.species = e.target.value }} aria-label="Species of {side}">
          <option value="">All species</option>
          {#each speciesList as s}<option value={s.id}>{s.name}</option>{/each}
        </select>
        {#if versions.length > 1 && draftA.mode === 'flows'}
          <select value={d.version} onchange={e => { if (i === 0) draftA.version = e.target.value; else draftB.version = e.target.value }} aria-label="Graph version of {side}">
            {#each versions as v}<option value={v}>Graphs {v}</option>{/each}
          </select>
        {/if}
        {#if notices[i]}<div class="notice">{notices[i]}</div>{/if}
      </div>
    {/each}
    {#if advanced}
    <label class="row">Show
      <select bind:value={draftA.mode}>
        <option value="flows">Flowmaps</option>
        <option value="points">Stations</option>
      </select>
    </label>
    {/if}
    <div class="hint">Click A or B, then pick its period in the heatmap.</div>
    <button type="button" class="swap" onclick={onswap}>⇄ Swap A and B</button>

    {#if draftA.mode === 'flows'}
    <label class="check"><input type="checkbox" bind:checked={draftA.neighbors} /> Nearest neighbors</label>
    {#if draftA.neighbors}
      <label class="range">Radius: {draftA.radius} km
        <input type="range" min="5" max="100" step="5" bind:value={draftA.radius} />
      </label>
      <label class="range">Window: ± {draftA.window} days
        <input type="range" min="1" max="5" bind:value={draftA.window} />
      </label>
    {/if}
    <!-- en pause : densité des arrivées
    <label class="check"><input type="checkbox" bind:checked={draftA.arrivals} /> Arrival density</label>
    -->
    <label class="check"><input type="checkbox" bind:checked={draftA.heat} /> Crossings heatmap</label>
    {/if}

    <button type="button" class="show" class:dirty disabled={busy} onclick={() => { onshow(); open = false }}>
      {busy ? 'Loading…' : 'Show'}
    </button>
  {/if}
</div>

<style>
  .card {
    position: absolute;
    top: 10px;
    left: 10px;
    z-index: 9;
    width: 220px;
    max-height: calc(100% - 20px);
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    padding: 0.45rem 0.55rem;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--overlay-strong);
    color: var(--text);
    font-size: 0.78rem;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25);
  }
  .head {
    display: flex;
    align-items: baseline;
    gap: 0.4rem;
    width: 100%;
    padding: 0;
    border: 0;
    background: none;
    color: inherit;
    text-align: left;
    font-size: inherit;
    cursor: pointer;
  }
  .head :global(b) { font-size: 0.9rem; }
  .dirty { margin-left: auto; color: #b45309; font-size: 0.68rem; }
  .busy { margin-left: auto; display: inline-flex; align-items: center; gap: 0.3rem; color: var(--muted); font-size: 0.68rem; }
  .spin { width: 9px; height: 9px; border: 2px solid var(--border); border-top-color: #ff7f66; border-radius: 50%; animation: spin 0.8s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .chev { color: var(--faint); }
  .head .dirty + .chev, .head .busy + .chev { margin-left: 0.3rem; }
  .side {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    padding: 0.3rem 0.4rem;
    border: 1px solid var(--border);
    border-left: 4px solid var(--side);
    border-radius: 6px;
    cursor: pointer;
  }
  .side.active { box-shadow: 0 0 0 2px var(--side); }
  .line { display: flex; align-items: center; gap: 0.35rem; }
  .line b { color: var(--side); }
  .dot { width: 9px; height: 9px; border-radius: 2px; background: var(--side); flex: none; }
  .period { font-weight: bold; }
  .heat { margin-left: auto; padding: 0 0.35rem; border-radius: 8px; background: var(--side); color: #fff; font-size: 0.62rem; }
  .side select, .row select { width: 100%; }
  .row { display: block; }
  .hint { color: var(--muted); font-size: 0.72rem; }
  .notice { color: #b45309; font-size: 0.72rem; }
  .swap { padding: 0.2rem; border: 1px solid var(--border); border-radius: 4px; background: var(--card-2); color: var(--text); font-size: 0.72rem; cursor: pointer; }
  .range { display: block; }
  .range input { width: 100%; display: block; }
  .check { display: flex; align-items: center; gap: 0.35rem; cursor: pointer; }
  .show { width: 100%; margin-top: 0.2rem; padding: 0.35rem; border: 0; background: var(--button); color: #fff; font-weight: bold; cursor: pointer; }
  .show.dirty { background: var(--flow-accent); }
  .show:disabled { opacity: 0.5; cursor: default; }
</style>
