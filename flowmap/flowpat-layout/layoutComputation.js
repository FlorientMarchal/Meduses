// Algorithm to create trajectories from Directed Acyclic Graph (DAG) nodes

// import all geometry functions from geometryUtils.js

import {
  getChildrenById,
  getParentsById,
} from './utils/graphUtils.js';

import { workerPool } from './poolInstance.js'; // We'll make this in the next step

async function createPoints(
  currentNode, nodes, widthFactor
) {
  // Split the 360° loop into chunks equal to pool size
  const poolSize = workerPool.workers.length;
  const chunkSize = Math.ceil(360 / poolSize);

  let results = await workerPool.runTask({
        currentNode, nodes, widthFactor,
        poolSize,
        chunkSize
      });
  return results;
  }


function createTrajectories(nodes, points){
  // Count number of nan points in points array
  let trajectories = [];
  let nodesArray = Object.values(nodes);
  nodesArray.forEach(node => {
    node.children = node.children || {};
    // For each child, create trajectory
    Object.keys(node.children).forEach(childId => {
      // Find departureAnchorPoint, departureControlPoint, arrivalAnchorPoint, arrivalControlPoint in points array
      let departureAnchorPoint = points.find(ap => ap.parentId == node.id && ap.childId == childId && ap.arrival == false && ap.defaultPoint === undefined);
      let departureControlPoint = points.find(cp => cp.parentId === node.id && cp.childId === childId && cp.arrival === false && cp.defaultPoint !== undefined);
      let arrivalAnchorPoint = points.find(ap => ap.parentId == node.id && ap.childId == childId && ap.arrival=== true && ap.defaultPoint === undefined);
      let arrivalControlPoint = points.find(cp => cp.parentId === node.id && cp.childId === childId && cp.arrival === true && cp.defaultPoint !== undefined);
  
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

  // Map nodesArray with async call to worker in "createPoints.js"
  let results = await Promise.all(nodesArray.map(node => {
    return createPoints(node, nodes, widthFactor);
  }));
  return results.flat();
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
