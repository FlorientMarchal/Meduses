<script>
  let {
    side, where, color, centered = false, advanced = false, versions = ['v3'], draft = $bindable(), choices = [], speciesList = [], periodLabel = '',
    active = false, onactivate, onuse, notice = '', dirty = false, busy = false, onshow,
  } = $props()

  let open = $state(true)
  let justActivated = false
  function toggle() {
    if (justActivated) { open = true; return }
    open = !open
  }
</script>

<div class="card" class:right={side === 'B'} class:centered class:active style="--side: {color}" role="group" aria-label="Settings of the {where} side"
  onpointerdown={e => { e.stopPropagation(); justActivated = !active; onactivate() }} onclick={() => { justActivated = false }} onwheel={e => e.stopPropagation()}>

  {#if true}
    <label class="row">
      <select aria-label="Selection of the {where}" disabled={choices.length === 0} bind:value={draft.source} onchange={() => setTimeout(() => { if (draft.source !== 'period') onshow() }, 0)}>
        <option value="period" disabled>Choose a selection…</option>
        {#each choices as c, i}<option value={`c${i}`}>{c.name} · {c.period} · {c.count}</option>{/each}
      </select>
    </label>
    {#if choices.length === 0}
      <div class="empty">Start by making selections in the Select tab, then save them with “Save as Choice”: they will appear here.</div>
    {/if}

    {#if notice}<div class="notice">{notice}</div>{/if}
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
    width: min(340px, 80%);
    padding: 0;
    border: 0;
    background: none;
    color: var(--text);
    font-size: 0.95rem;
  }
  .card.centered { top: 50%; left: 25%; transform: translate(-50%, -50%); }
  .card.centered.right { left: 75%; right: auto; }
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
  .row select {
    width: 100%;
    margin: 0;
    padding: 0.6rem 2.2rem 0.6rem 1rem;
    font: inherit;
    font-size: 0.95rem;
    color: var(--text);
    background-color: var(--overlay-strong);
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='8' viewBox='0 0 12 8'%3E%3Cpath d='M1 1l5 5 5-5' stroke='%23ff7f66' stroke-width='2' fill='none' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E");
    background-repeat: no-repeat;
    background-position: right 0.9rem center;
    -webkit-appearance: none;
    appearance: none;
    border: 1px solid var(--border);
    border-radius: 999px;
    box-shadow: 0 2px 10px rgba(0, 0, 0, 0.12);
    cursor: pointer;
    text-overflow: ellipsis;
    transition: border-color 0.15s, box-shadow 0.15s;
  }
  .row select:hover, .row select:focus-visible {
    border-color: #ff7f66;
    box-shadow: 0 2px 12px rgba(255, 127, 102, 0.3);
    outline: none;
  }
  .range input { width: 100%; display: block; }
  .check { display: flex; align-items: center; gap: 0.35rem; cursor: pointer; }
  .empty { margin-top: 0.6rem; padding: 0.55rem 0.8rem; border-radius: 10px; background: var(--overlay-strong); color: var(--text); font-size: 0.85rem; line-height: 1.35; text-align: center; box-shadow: 0 2px 10px rgba(0, 0, 0, 0.12); }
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
