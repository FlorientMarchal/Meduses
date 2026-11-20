// workerPool.js
export class WorkerPool {
  constructor(scriptURL, size = 8) {
    size = 12
  // constructor(scriptURL, size = navigator.hardwareConcurrency) {
    this.workers = [];
    this.queue = [];
    this.idleWorkers = [];

    for (let i = 0; i < size; i++) {
      const worker = new Worker(new URL(scriptURL, import.meta.url), { type: 'module' });
      worker.onmessage = (e) => {
        const { resolve } = worker.currentTask;
        worker.currentTask = null;
        this.idleWorkers.push(worker);
        resolve(e.data);
        this._processQueue();
      };
      this.idleWorkers.push(worker);
      this.workers.push(worker);
    }
  }

  // Envoie un message à tous les workers (sans réponse attendue) ; chaque worker le traite dans l'ordre de ses messages
  broadcast(data) {
    this.workers.forEach((w) => w.postMessage(data));
  }

  runTask(data) {
    return new Promise((resolve) => {
      const task = { data, resolve };
      this.queue.push(task);
      this._processQueue();
    });
  }

  _processQueue() {
    if (this.queue.length === 0 || this.idleWorkers.length === 0) return;

    const worker = this.idleWorkers.pop();
    const task = this.queue.shift();

    worker.currentTask = task;
    worker.postMessage(task.data);
  }

  terminate() {
    this.workers.forEach((w) => w.terminate());
    this.workers = [];
    this.idleWorkers = [];
    this.queue = [];
  }
}
