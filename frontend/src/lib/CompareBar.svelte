<script>
  // Barre verticale de la comparaison « curseur » : on la glisse (souris ou doigt) ou on la déplace avec ← →.
  // `divider` est la position de la barre, de 0 (bord gauche) à 1 (bord droit) de la zone de carte.
  let { divider = $bindable(0.5) } = $props()

  let el = $state()
  let dragging = false

  function down(event) {
    dragging = true
    el.setPointerCapture(event.pointerId)
    event.preventDefault()
  }

  function move(event) {
    if (!dragging) return
    const rect = el.parentElement.getBoundingClientRect()
    divider = Math.min(0.97, Math.max(0.03, (event.clientX - rect.left) / rect.width))
  }

  function up() {
    dragging = false
  }

  function key(event) {
    if (event.key === 'ArrowLeft') divider = Math.max(0.03, divider - 0.02)
    else if (event.key === 'ArrowRight') divider = Math.min(0.97, divider + 0.02)
    else return
    event.preventDefault()
  }
</script>

<div bind:this={el} class="bar" style="left: {divider * 100}%" role="slider" aria-label="Comparison divider"
  aria-valuemin="0" aria-valuemax="100" aria-valuenow={Math.round(divider * 100)} tabindex="0"
  onkeydown={key} onpointerdown={down} onpointermove={move} onpointerup={up} onpointercancel={up}>
  <span class="handle">◂▸</span>
</div>

<style>
  .bar {
    position: absolute;
    top: 0;
    bottom: 0;
    width: 18px;
    margin-left: -9px;
    z-index: 6;
    cursor: ew-resize;
    touch-action: none;
  }
  .bar::before {
    content: '';
    position: absolute;
    top: 0;
    bottom: 0;
    left: 8px;
    width: 2px;
    background: #fff;
    box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.35);
  }
  .handle {
    position: absolute;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%);
    padding: 6px 4px;
    border-radius: 12px;
    background: #fff;
    color: #333;
    font-size: 11px;
    line-height: 1;
    box-shadow: 0 1px 6px rgba(0, 0, 0, 0.45);
    user-select: none;
  }
</style>
