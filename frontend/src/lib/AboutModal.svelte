<script>
  let dialog

  function open() {
    dialog.showModal()
  }

  function backdropClick(e) {
    if (e.target === dialog) {
      dialog.close()
    }
  }
</script>

<button class="about-btn" type="button" onclick={open} title="About this site and how to use it">About</button>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
<dialog bind:this={dialog} onclick={backdropClick} aria-labelledby="about-title">
  <div class="box">
    <button class="close" type="button" onclick={() => dialog.close()} aria-label="Close">×</button>

    <h2 id="about-title">Jellyfish Dynamics</h2>
    <p class="lead">
      Explore jellyfish observations in the Mediterranean, and the flowmaps showing
      where an animal observed at a given point may come from, based on back-tracked drift trajectories.
    </p>

    <h3>How to use it</h3>
    <ul>
      <li>Start: choose a species, then a period in the heatmap at the bottom (click a month, or drag
        over several). The other controls unlock step by step.</li>
      <li>View: switch between the flowmaps and the heatmap of their crossings.
        Observations shows or hides the neighbor observations (in green). The search radius and the
        date window set what counts as a neighbor.</li>
      <li>Select: click a station on the map, use Show all for the whole period, or draw a
        lasso around several stations. Several observations are merged into a single flowmap. Add or
        remove observations from the selection at any time.</li>
      <li>Zones: pick a predefined zone (a coastal region or an island) or draw one with the lasso. The zone is kept:
        choose another period in the heatmap, for example a year, and its flowmaps are recomputed. The yearly merges
        of the predefined zones are already computed, so they appear quickly.</li>
      <li>Split by month: when a selection covers several months, tick this option to get one flowmap and one saved
        choice per month instead of a single huge merged flowmap. A merge too heavy for the server is refused with a
        message: pick a single month or a smaller zone.</li>
      <li>Saved choices: press Save as a choice to keep a selection. Choices are named after
        their month and year and sorted by date; open one to see its observations and remove any of them.
        They stay in your browser and are tied to the species.</li>
      <li>Undo: the arrows above the selection, or Ctrl + Z (redo with
        Ctrl + Shift + Z), step back through your choices and selections.</li>
      <li>Compare: a grid of maps, each showing a saved choice. Add rows and columns, or press One year per
        column to place your choices automatically (one month per row). All the maps zoom and move together.
        With more than two rows, the page scrolls: use Ctrl or Cmd + wheel to zoom. Each loaded map takes a
        lot of memory: above 24 maps the page asks for confirmation, and the maps that do not fit (36 at
        most) are greyed out instead of being loaded.</li>
      <li>Opacity: the slider under the date window makes the flowmaps more or less transparent.</li>
      <li>Export: save the map, or all the compared maps, as PNG or SVG with its legend and an
        optional title line.</li>
    </ul>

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
