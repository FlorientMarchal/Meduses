const MAX_STEPS = 30

export function createHistory() {
  return { undoSteps: [], redoSteps: [] }
}

export function rememberStep(history, snapshot) {
  const lastStep = history.undoSteps[history.undoSteps.length - 1]
  let isSameAsLast = false
  if (lastStep !== undefined) {
    isSameAsLast = JSON.stringify(lastStep) === JSON.stringify(snapshot)
  }

  if (!isSameAsLast) {
    history.undoSteps.push(snapshot)
    if (history.undoSteps.length > MAX_STEPS) {
      history.undoSteps.shift()
    }
    history.redoSteps = []
  }
}

function isSameSnapshot(first, second) {
  return JSON.stringify(first) === JSON.stringify(second)
}

export function goBack(history, currentSnapshot) {
  let previousSnapshot = null
  while (history.undoSteps.length > 0 && previousSnapshot === null) {
    const candidate = history.undoSteps.pop()
    if (!isSameSnapshot(candidate, currentSnapshot)) {
      previousSnapshot = candidate
    }
  }
  if (previousSnapshot !== null) {
    history.redoSteps.push(currentSnapshot)
  }
  return previousSnapshot
}

export function goForward(history, currentSnapshot) {
  let nextSnapshot = null
  while (history.redoSteps.length > 0 && nextSnapshot === null) {
    const candidate = history.redoSteps.pop()
    if (!isSameSnapshot(candidate, currentSnapshot)) {
      nextSnapshot = candidate
    }
  }
  if (nextSnapshot !== null) {
    history.undoSteps.push(currentSnapshot)
  }
  return nextSnapshot
}

export function forgetSteps(history) {
  history.undoSteps = []
  history.redoSteps = []
}
