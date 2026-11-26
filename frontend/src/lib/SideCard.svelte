<script>
  let { side, centered = false, source = $bindable(), choices = [], notice = '', onshow } = $props()

  const where = $derived(side === 'A' ? 'left' : 'right')
</script>

<div class="card" class:right={side === 'B'} class:centered role="group" aria-label="Selection of the {where} map"
  onpointerdown={e => e.stopPropagation()} onwheel={e => e.stopPropagation()}>
  <label class="row">
    <select aria-label="Selection of the {where} map" disabled={choices.length === 0} bind:value={source} onchange={() => setTimeout(() => { if (source !== 'period') onshow() }, 0)}>
      <option value="period" disabled>Choose a selection…</option>
      {#each choices as c, i}<option value={`c${i}`}>{c.name} · {c.period} · {c.count}</option>{/each}
    </select>
  </label>
  {#if choices.length === 0}
    <div class="empty">Start by making selections in the Select tab, then save them with “Save as a choice”: they will appear here.</div>
  {/if}
  {#if notice}<div class="notice">{notice}</div>{/if}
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
  .row { display: block; }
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
  .empty { margin-top: 0.6rem; padding: 0.55rem 0.8rem; border-radius: 10px; background: var(--overlay-strong); color: var(--text); font-size: 0.85rem; line-height: 1.35; text-align: center; box-shadow: 0 2px 10px rgba(0, 0, 0, 0.12); }
  .notice { color: #b45309; font-size: 0.72rem; }
</style>
