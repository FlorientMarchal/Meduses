// Algorithm to create trajectories from Directed Acyclic Graph (DAG) nodes

// import all geometry functions from geometryUtils.js

import {
  getChildrenById,
  getParentsById,
} from './utils/graphUtils.js';

import { workerPool } from './poolInstance.js'; // We'll make this in the next step

async function createPoints(
  currentNode, key, widthFactor
) {
  // Split the 360° loop into chunks equal to pool size
  const poolSize = workerPool.workers.length;
  const chunkSize = Math.ceil(360 / poolSize);

  // Les nœuds ont déjà été envoyés aux workers (voir createControlPoints) : on ne passe que l'identifiant du nœud
  let results = await workerPool.runTask({
        key, currentNodeId: currentNode.id, widthFactor,
        poolSize,
        chunkSize
      });
  return results;
  }

let datasetCounter = 0;


function createTrajectories(nodes, points){
  // Count number of nan points in points array
  let trajectories = [];
  let nodesArray = Object.values(nodes);
  // Index des points par (parent, enfant, arrivée, ancre/contrôle) : évite un parcours complet de `points` pour chaque
  // arête (coût quadratique). On garde le premier point rencontré, comme `Array.find`.
  const index = new Map();
  for (const p of points) {
    const key = `${p.parentId}|${p.childId}|${p.arrival ? 1 : 0}|${p.defaultPoint === undefined ? 'a' : 'c'}`;
    if (!index.has(key)) index.set(key, p);
  }
  const lookup = (parentId, childId, arrival, control) =>
    index.get(`${parentId}|${childId}|${arrival ? 1 : 0}|${control ? 'c' : 'a'}`);
  nodesArray.forEach(node => {
    node.children = node.children || {};
    // For each child, create trajectory
    Object.keys(node.children).forEach(childId => {
      // Find departureAnchorPoint, departureControlPoint, arrivalAnchorPoint, arrivalControlPoint in points array
      let departureAnchorPoint = lookup(node.id, childId, false, false);
      let departureControlPoint = lookup(node.id, childId, false, true);
      let arrivalAnchorPoint = lookup(node.id, childId, true, false);
      let arrivalControlPoint = lookup(node.id, childId, true, true);

      let trajectory = {
        points: [
          departureAnchorPoint,
          departureControlPoint,
          arrivalControlPoint,
          arrivalAnchorPoint
        ],
        weight: node.children[childId],
        time: node.time
      };
      // check if node has category
      if(node.category){
        trajectory.category = node.category;
      }
      trajectories.push(trajectory);
    });
  });
 return trajectories;  
}

async function createControlPoints(nodes, widthFactor){
  // create a copy of nodes as Array
  let radiusFactor = 0.2;
  let nodesArray = Object.values(nodes);
  nodesArray.forEach(node => {
      node.weight = node.weight * widthFactor;
      // reduce weight in children too
      for(let childId in node.children){
        node.children[childId] = node.children[childId] * widthFactor;
      }
      for(let parentId in node.parents){
        node.parents[parentId] = node.parents[parentId] * widthFactor;
      }
    });

  // Les nœuds (poids déjà mis à l'échelle) sont envoyés une fois à chaque worker
  const key = ++datasetCounter;
  workerPool.broadcast({ type: 'init', key, nodes });
  try {
    // Un message par bloc de nœuds contigus (au lieu d'un par nœud) : des dizaines de milliers de petits messages
    // coûtaient plus cher que le calcul lui-même. Les résultats sont recollés dans l'ordre des nœuds.
    const poolSize = workerPool.workers.length;
    const chunk = Math.max(1, Math.ceil(nodesArray.length / (poolSize * 2)));
    const jobs = [];
    for (let i = 0; i < nodesArray.length; i += chunk) {
      jobs.push(workerPool.runTask({
        key,
        currentNodeIds: nodesArray.slice(i, i + chunk).map(n => n.id),
        widthFactor,
      }));
    }
    let results = await Promise.all(jobs);
  return results.flat();
  } finally {
    workerPool.broadcast({ type: 'release', key });
  }
}

export async function computeFlowMap(nodes, widthFactor=1){
  let trajectories;
  await createControlPoints(nodes, widthFactor).then(results => {
    trajectories = createTrajectories(nodes, results.flat());
  });
  return trajectories;
  } 



// Move each control point along its anchor -> default position vector.
// paramDistance = 0 puts it on the anchor point, 1 halfway to its default position.
// Mutates and returns flowData.
export function adjustControlPointDistance(flowData, paramDistance){
  flowData.forEach(trajectory => {
    let points = trajectory.points;
    let departureAnchorPoint = points[0].point;
    let departureControlPoint = points[1];
    let arrivalControlPoint = points[2];
    let arrivalAnchorPoint = points[3].point;

    // Calculate vector from departureAnchor to departureControl, and from arrivalAnchor to arrivalControl
    let vectorDeparture = [departureControlPoint.defaultPoint[0] - departureAnchorPoint[0], departureControlPoint.defaultPoint[1] - departureAnchorPoint[1]];
    let vectorArrival = [arrivalControlPoint.defaultPoint[0] - arrivalAnchorPoint[0], arrivalControlPoint.defaultPoint[1] - arrivalAnchorPoint[1]];
    departureControlPoint.point = [departureAnchorPoint[0] + vectorDeparture[0] * paramDistance /2, departureAnchorPoint[1] + vectorDeparture[1] * paramDistance/2];
    arrivalControlPoint.point = [arrivalAnchorPoint[0] + vectorArrival[0] * paramDistance /2, arrivalAnchorPoint[1] + vectorArrival[1] * paramDistance /2];
  });
  return flowData;
}
