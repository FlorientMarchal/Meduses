<script>
  let dialog

  function open() {
    dialog.showModal()
  }

  // Clic sur le fond (hors de la fenêtre) : fermer
  function backdropClick(e) {
    if (e.target === dialog) dialog.close()
  }
</script>

<button class="about-btn" type="button" onclick={open} title="About this site and how to use it">About</button>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
<dialog bind:this={dialog} onclick={backdropClick} aria-labelledby="about-title">
  <div class="box">
    <button class="close" type="button" onclick={() => dialog.close()} aria-label="Close">×</button>

    <h2 id="about-title">Jellyfish Dynamics</h2>
    <p class="lead">
      Explore jellyfish observations in the Mediterranean and the <strong>flowmaps</strong> showing where a jellyfish
      observed at a given point may come from, based on simulated trajectories.
    </p>

    <h3>How to use it</h3>
    <ul>
      <li><strong>Filters</strong>: choose a species and a period. Click a month or a year in the heatmap at the bottom.</li>
      <li><strong>Select</strong>: show one flowmap (click a ringed station), all the flowmaps of a period, or a lasso
        selection, with analyses such as arrival density and crossings.</li>
      <li><strong>Neighbors</strong>: start from a flowmap and chain its nearest neighbors, with an adjustable radius and
        date window.</li>
      <li><strong>Compare</strong>: put two views side by side, as a slider or as an overlay.</li>
      <li><strong>Export</strong>: save the map as PNG or SVG, legend included. Saved selections stay in your browser.</li>
    </ul>

    <h3>Data</h3>
    <p>
      Observations come from ? database. Flowmaps are computed in your browser from precomputed
      graphs (100 simulated trajectories per observation, up to 90 days), so the first display of a large selection can
      take a little while.
    </p>

    <h3>Credits</h3>
    <p>Project by LIRMM and MARBEC.</p>
  </div>
</dialog>

<style>
  .about-btn {
    font: inherit;
    font-size: 0.85rem;
    padding: 0.25rem 0.8rem;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: var(--card);
    color: var(--text);
    cursor: pointer;
  }
  .about-btn:hover { background: var(--hover); }
  .about-btn:focus-visible, .close:focus-visible { outline: 2px solid var(--flow-accent); outline-offset: 2px; }

  dialog {
    padding: 0;
    border: 1px solid var(--border);
    border-radius: 10px;
    background: var(--panel);
    color: var(--text);
    width: min(560px, calc(100vw - 2rem));
    max-height: calc(100dvh - 2rem);
    overflow: auto;
  }
  dialog::backdrop { background: rgba(0, 0, 0, 0.45); }
  .box { padding: 1.2rem 1.5rem 1.4rem; position: relative; line-height: 1.45; font-size: 0.92rem; }
  h2 { margin: 0 2rem 0.4rem 0; }
  h3 { margin: 1.1rem 0 0.3rem; font-size: 0.95rem; color: var(--flow-accent); }
  :global(:root[data-theme="dark"]) h3 { color: var(--text); }
  .lead { margin: 0; color: var(--muted); }
  ul { margin: 0; padding-left: 1.2rem; }
  li { margin-bottom: 0.3rem; }
  p { margin: 0; }
  .close {
    position: absolute;
    top: 0.6rem;
    right: 0.8rem;
    font-size: 1.6rem;
    line-height: 1;
    background: none;
    border: none;
    color: var(--muted);
    cursor: pointer;
  }
  .close:hover { color: var(--text); }
</style>
