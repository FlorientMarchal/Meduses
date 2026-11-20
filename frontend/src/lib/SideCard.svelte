<script>
  // Fiche de réglages d'un côté de la comparaison (flottante, dans la carte).
  // `draft` est modifié librement ; rien ne change à l'écran tant qu'on n'a pas cliqué sur « Show ».
  let {
    side, where, color, advanced = false, versions = ['v3'], draft = $bindable(), choices = [], speciesList = [], periodLabel = '',
    active = false, onactivate, onuse, notice = '', dirty = false, busy = false, onshow,
  } = $props()

  let open = $state(true)
  // Un clic sur une fiche qui n'est pas active l'active (la heatmap règle alors son côté) et la déplie ; il ne la replie pas.
  // Seul un clic sur l'en-tête d'une fiche déjà active bascule ouvert / fermé.
  let justActivated = false
  function toggle() {
    if (justActivated) { open = true; return }
    open = !open
  }
</script>

<!-- Les clics et la molette sur la fiche ne doivent pas déplacer / zoomer la carte qui est derrière -->
<!-- Toucher une fiche en fait le côté que la heatmap règle (la fiche active est entourée de sa couleur) -->
<div class="card" class:right={side === 'B'} class:active style="--side: {color}" role="group" aria-label="Settings of the {where} side"
  onpointerdown={e => { e.stopPropagation(); justActivated = !active; onactivate() }} onclick={() => { justActivated = false }} onwheel={e => e.stopPropagation()}>
  <button type="button" class="head" onclick={toggle} aria-expanded={open}>
    <b>{side}</b> <span class="where">{where}</span>
    {#if active}<span class="heat" title="The heatmap sets the period of this side">heatmap</span>{/if}
    {#if busy}<span class="busy"><i class="spin"></i>loading…</span>{:else if dirty}<span class="dirty">not applied</span>{/if}
    <span class="chev">{open ? '▾' : '▸'}</span>
  </button>

  {#if open}
    {#if advanced}
    <label class="row">Show
      <select bind:value={draft.mode}>
        <option value="flows">Flowmaps</option>
        <option value="points">Stations only (neutral)</option>
      </select>
    </label>

    {/if}
    {#if versions.length > 1 && draft.mode === 'flows'}
      <label class="row" title="The graphs of the flowmaps exist in several versions: compare them side by side">Graph version
        <select bind:value={draft.version}>
          {#each versions as v}<option value={v}>{v}</option>{/each}
        </select>
      </label>
    {/if}

    <label class="row">{draft.mode === 'flows' ? 'Flowmaps of' : 'Stations of'}
      <select bind:value={draft.source} disabled={draft.mode === 'points'}>
        <option value="period">a period and a species</option>
        {#each choices as c, i}<option value={`c${i}`}>{c.name} · {c.period} · {c.count}</option>{/each}
      </select>
    </label>

    {#if draft.source === 'period' || draft.mode === 'points'}
      <div class="pick">{active ? 'The heatmap sets this period.' : 'Click this card, then pick its period in the heatmap.'}</div>
      <div class="period"><span class="dot"></span>{periodLabel}</div>
      <label class="row">Species
        <select bind:value={draft.species}>
          <option value="">All species</option>
          {#each speciesList as s}<option value={s.id}>{s.name}</option>{/each}
        </select>
      </label>
      <button type="button" class="use" onclick={onuse} title="Copy this period and species to the other side">
        {side === 'A' ? 'Use for B →' : '← Use for A'}
      </button>
    {/if}

    {#if draft.mode === 'flows'}
    <label class="check"><input type="checkbox" bind:checked={draft.neighbors} /> Nearest neighbors</label>
    {#if draft.neighbors}
      <label class="range">Radius: {draft.radius} km
        <input type="range" min="5" max="100" step="5" bind:value={draft.radius} />
      </label>
      <label class="range">Window: ± {draft.window} days
        <input type="range" min="1" max="5" bind:value={draft.window} />
      </label>
    {/if}

    <label class="check"><input type="checkbox" bind:checked={draft.arrivals} /> Arrival density</label>
    <label class="check"><input type="checkbox" bind:checked={draft.crossings} /> Flowmap crossings</label>
    {#if draft.crossings}
      <label class="range">Min. {draft.crossMin} flowmaps
        <input type="range" min="2" max="10" bind:value={draft.crossMin} />
      </label>
    {/if}
    <label class="check"><input type="checkbox" bind:checked={draft.heat} /> Crossings heatmap</label>
    <label class="check"><input type="checkbox" bind:checked={draft.mono} /> Single color</label>
    {/if}

    {#if notice}<div class="notice">{notice}</div>{/if}
    <button type="button" class="show" class:dirty disabled={busy} onclick={() => { onshow(); open = false }}>
      {busy ? 'Loading…' : 'Show'}
    </button>
  {:else if notice}
    <div class="notice">{notice}</div>
  {/if}
</div>

<style>
  .card {
    position: absolute;
    top: 10px;
    left: 10px;
    z-index: 9;
    width: 210px;
    max-height: calc(100% - 20px);
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    padding: 0.45rem 0.55rem;
    border: 1px solid var(--border);
    border-top: 4px solid var(--side);
    border-radius: 8px;
    background: var(--overlay-strong);
    color: var(--text);
    font-size: 0.78rem;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25);
  }
  .card.active { box-shadow: 0 0 0 2px var(--side), 0 4px 14px rgba(0, 0, 0, 0.25); }
  .card.right {
    left: auto;
    right: 10px;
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
  .where { color: var(--faint); font-size: 0.7rem; }
  .heat { padding: 0 0.35rem; border-radius: 8px; background: var(--side); color: #fff; font-size: 0.62rem; }
  .dirty { margin-left: auto; color: #b45309; font-size: 0.68rem; }
  .busy { margin-left: auto; display: inline-flex; align-items: center; gap: 0.3rem; color: var(--muted); font-size: 0.68rem; }
  .spin { width: 9px; height: 9px; border: 2px solid var(--border); border-top-color: #ff7f66; border-radius: 50%; animation: spin 0.8s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .chev { color: var(--faint); }
  .head .dirty + .chev, .head .busy + .chev { margin-left: 0.3rem; }
  .head :global(b) { font-size: 0.9rem; color: var(--side); }
  .row, .range { display: block; }
  .row select { width: 100%; margin-top: 0.15rem; }
  .range input { width: 100%; display: block; }
  .check { display: flex; align-items: center; gap: 0.35rem; cursor: pointer; }
  .pick { color: var(--muted); font-size: 0.72rem; }
  .use { align-self: flex-start; padding: 0.15rem 0.5rem; border: 1px solid var(--border); border-radius: 4px; background: var(--card-2); color: var(--text); font-size: 0.72rem; cursor: pointer; }
  .period { display: flex; align-items: center; gap: 0.4rem; font-weight: bold; }
  .dot { width: 10px; height: 10px; border-radius: 2px; background: var(--side); flex: none; }
  .notice { color: #b45309; font-size: 0.72rem; }
  .show {
    width: 100%;
    margin-top: 0.2rem;
    padding: 0.35rem;
    border: 0;
    background: var(--button);
    color: #fff;
    font-weight: bold;
    cursor: pointer;
  }
  .show.dirty { background: var(--flow-accent); }
  .show:disabled { opacity: 0.5; cursor: default; }
</style>
