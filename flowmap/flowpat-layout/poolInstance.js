import { WorkerPool } from './workerPool.js';

// One pool for the whole app, sized to the machine (leaves one core for the page)
export const workerPool = new WorkerPool('./worker.js', Math.max(2, Math.min(12, (globalThis.navigator?.hardwareConcurrency || 4) - 1)));
