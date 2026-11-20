<script>
  // Barre verticale de la comparaison « curseur » : on la glisse (souris ou doigt) ou on la déplace avec ← →.
  // `divider` est la position de la barre, de 0 (bord gauche) à 1 (bord droit) de la zone de carte.
  let { divider = $bindable(0.5) } = $props()

  let el = $state()
  let dragging = false

  // Le relâchement est écouté sur la fenêtre : certains navigateurs (Safari) peuvent perdre la capture du pointeur, et la barre
  // resterait alors collée à la souris avec le curseur « flèches »
  function down(event) {
    dragging = true
    try { el.setPointerCapture(event.pointerId) } catch { /* capture indisponible : les écouteurs de la fenêtre suffisent */ }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    window.addEventListener('pointercancel', up)
    window.addEventListener('blur', up)
    event.preventDefault()
  }

  function move(event) {
    if (!dragging) return
    const rect = el.parentElement.getBoundingClientRect()
    divider = Math.min(0.97, Math.max(0.03, (event.clientX - rect.left) / rect.width))
  }

  function up(event) {
    dragging = false
    if (event?.pointerId !== undefined) { try { el.releasePointerCapture(event.pointerId) } catch { /* déjà relâché */ } }
    window.removeEventListener('pointermove', move)
    window.removeEventListener('pointerup', up)
    window.removeEventListener('pointercancel', up)
    window.removeEventListener('blur', up)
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
  onkeydown={key} onpointerdown={down} onlostpointercapture={up}>
  <span class="handle" aria-hidden="true">
    <svg width="14" height="9" viewBox="0 0 14 9" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round">
      <path d="M4.2 1 L1 4.5 L4.2 8" /><path d="M9.8 1 L13 4.5 L9.8 8" />
    </svg>
  </span>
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
    display: flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 20px;
    border-radius: 10px;
    background: #fff;
    color: #555;
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.4);
    user-select: none;
  }
  .bar:hover .handle, .bar:focus-visible .handle { color: #111; }
  .handle svg { display: block; }
</style>
