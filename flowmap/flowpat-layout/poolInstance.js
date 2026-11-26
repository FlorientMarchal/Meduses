import { WorkerPool } from './workerPool.js';

// One pool for the whole app
export const workerPool = new WorkerPool('./worker.js', 12);
