// workerPool.js
export class WorkerPool {
  constructor(scriptURL, size) {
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
      // Une exception dans le worker : sans cela, la promesse de la tâche restait en attente pour toujours et le worker ne
      // revenait jamais dans la liste des disponibles (le calcul de mise en page se bloquait, puis tout le pool).
      worker.onerror = (e) => {
        e.preventDefault?.();
        const task = worker.currentTask;
        worker.currentTask = null;
        if (task) {
          // l'exception vient de cette tâche : le worker reste utilisable
          this.idleWorkers.push(worker);
          task.reject(e.error ?? new Error(e.message || 'layout worker failed'));
          this._processQueue();
        } else {
          // erreur hors tâche (script impossible à charger...) : on n'envoie plus rien à ce worker
          this.idleWorkers = this.idleWorkers.filter((w) => w !== worker);
        }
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
    return new Promise((resolve, reject) => {
      const task = { data, resolve, reject };
      this.queue.push(task);
      this._processQueue();
    });
  }

  _processQueue() {
    if (this.queue.length === 0 || this.idleWorkers.length === 0) {
      return;
    }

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
