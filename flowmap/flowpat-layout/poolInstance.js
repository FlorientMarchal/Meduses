// poolInstance.js
import { WorkerPool } from './workerPool.js';

// Create one pool for your app — reuse it
export const workerPool = new WorkerPool('./worker.js', 12);