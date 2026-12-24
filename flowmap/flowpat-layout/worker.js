// worker.js
import { 
  getBarycenter,
  getVectorFromTwoPoints,
  getPerpendicularVector,
  normalizeVector,
  placePointOnVector,
  invertVector,
  getAbsoluteDistanceBetweenTwoPoints,
  rotateVector,
  polarSorting,
 } from './utils/geometryUtils.js';

// import {
//   findBestOrientationOptim
// } from './flowOrientation.js';

import {
  getChildrenById,
  // getNodeById,
  findNodeById,
  getParentsById,
} from './utils/graphUtils.js';


const DISTANCE = 0.5;

function createAnchorPoint(parentId, childId, point, arrival=false) {
  if (!Array.isArray(point) || point.length !== 2) {
    throw new Error("Point must be an array with two elements: [lon, lat].");
  }
  // return a copy of each attribute to avoid mutation
  point = [...point];
  return {
    'parentId': parentId,
    'childId': childId,
    'point': point,
    'arrival': arrival
  }
}

function createControlPoint(parentId, childId, point, anchorPoint, distance, arrival = false) {
  if (!Array.isArray(point) || point.length !== 2) {
    throw new Error("Point must be an array with two elements: [lon, lat].");
  }
  point = [...point];
  return {
    'parentId': parentId,
    'childId': childId,
    'point': point,
    'anchorPoint': anchorPoint,
    'defaultPoint': point, // store default position for distance adjustments
    'arrival': arrival,
  };
}




function createParentControlPoints(node, nodes, parents, flow){
  let anchorPoints = [];
  let controlPoints = [];
  if(parents.length === 1){
    let parent = parents[0];
    let anchorPoint = createAnchorPoint(
      parent.id, node.id, [node.lon, node.lat], true
    );
    // Get closest parent point
    let parentsByDistance = parents.map(p => {
      return {
        parent: p,
        distance: getAbsoluteDistanceBetweenTwoPoints([p.lon, p.lat], [node.lon, node.lat])
      }
    }).sort((a,b) => a.distance - b.distance);
    let closestParent = parentsByDistance[0].parent;
    let closestParentDirection = getVectorFromTwoPoints([node.lon, node.lat], [closestParent.lon, closestParent.lat]);
    let angleWithFlow = Math.acos((flow[0]*closestParentDirection[0] + flow[1]*closestParentDirection[1]) / (Math.sqrt(flow[0]**2 + flow[1]**2) * Math.sqrt(closestParentDirection[0]**2 + closestParentDirection[1]**2)));
    // If angle is greater than 90 degrees, invert flow for control point calculation
    anchorPoints.push(anchorPoint);
    let cpDistance = getAbsoluteDistanceBetweenTwoPoints([parent.lon, parent.lat], [node.lon, node.lat])*DISTANCE;
    let controlPoint = createControlPoint(
      parent.id, node.id, placePointOnVector([node.lon, node.lat], invertVector(flow), cpDistance), anchorPoint, DISTANCE, true
    );
    controlPoints.push(controlPoint);
    return [anchorPoints, controlPoints];
  }
  // Create edge points 
  let normalFlow = getPerpendicularVector(flow);
  let [edgePoint1, edgePoint2] = [
    placePointOnVector([node.lon, node.lat], normalFlow, node.weight/2),
    placePointOnVector([node.lon, node.lat], invertVector(normalFlow), node.weight/2)
  ]
  let parentsBarycenter = getBarycenter(parents.map(p => [p.lon, p.lat]), parents.map(p => p.weight));
  // Sort edgePoints by polar angle with flow 
  let sortedEdgePoints = polarSorting([edgePoint1, edgePoint2], flow, [node.lon, node.lat]);
  // Sort Parents by polar angle with flow
  let sortedParents = polarSorting(parents, flow, [node.lon, node.lat]);
  let edgePoint = sortedEdgePoints[0];
  let normalVector = getVectorFromTwoPoints(edgePoint, sortedEdgePoints[1]);

  for(let i = 0; i < parents.length; i++){
    let parent = sortedParents[i];
    let shiftDistance = parent.children[node.id]/2;
    let anchorPoint = createAnchorPoint(
      parent.id, node.id, placePointOnVector(edgePoint, normalVector, shiftDistance), true
    );
    anchorPoints.push(anchorPoint);
    let cpDistance = getAbsoluteDistanceBetweenTwoPoints([parent.lon, parent.lat], [node.lon, node.lat])*DISTANCE;
    let controlPoint = createControlPoint(
      parent.id, node.id, placePointOnVector(anchorPoint.point, invertVector(flow), cpDistance), anchorPoint, DISTANCE, true
    );
    controlPoints.push(controlPoint);
    // Displace edge point for next parent
    edgePoint = placePointOnVector(edgePoint, normalVector, shiftDistance*2);
  }

    // Scale control point distance based on angle between flow and parent direction
  let maxAngle, minAngle;
  let invertedFlow = invertVector(flow);
  let angles = parents.map(c => { 
    let parentDirection = getVectorFromTwoPoints([node.lon, node.lat], [c.lon, c.lat]);
    let angle = Math.acos((invertedFlow[0]*parentDirection[0] + invertedFlow[1]*parentDirection[1]) / (Math.sqrt(invertedFlow[0]**2 + invertedFlow[1]**2) * Math.sqrt(parentDirection[0]**2 + parentDirection[1]**2)));
    return angle;
  });

  maxAngle = Math.max(...angles);
  minAngle = Math.min(...angles);
  let angleRange = maxAngle - minAngle || 1; // avoid division by zero
  controlPoints.forEach((cp, i) => {
    let distanceFactor = DISTANCE /2 * (1 + (maxAngle - angles[i]) / angleRange); // closer to flow direction => larger distance
    let parentId = cp.parentId;
    let parent = findNodeById(nodes, parentId);
    let cpDistance = getAbsoluteDistanceBetweenTwoPoints([cp.anchorPoint.point[0], cp.anchorPoint.point[1]], [parent.lon, parent.lat])*distanceFactor;
    cp.point = placePointOnVector(cp.anchorPoint.point, invertedFlow, cpDistance);
    cp.defaultPoint = placePointOnVector(cp.anchorPoint.point, invertedFlow, cpDistance);

    if (cpDistance < 0.5){
      cp.point = placePointOnVector(cp.anchorPoint.point, invertedFlow, cpDistance/2);
      cp.defaultPoint = placePointOnVector(cp.anchorPoint.point, invertedFlow, cpDistance/2);
    }
    cp.distanceFactor = distanceFactor;
    // Update control point (cp) position based on distanceFactor
    
    
  });

  return [anchorPoints, controlPoints];
}


function createChildControlPoints(node, nodes, children, flow){
  let anchorPoints = [];
  let controlPoints = [];
  if(children.length === 1){
    let child = children[0];
    let anchorPoint = createAnchorPoint(
      node.id, child.id, [node.lon, node.lat], false
    );
    anchorPoints.push(anchorPoint);
    let cpDistance = getAbsoluteDistanceBetweenTwoPoints([child.lon, child.lat], [node.lon, node.lat])*DISTANCE / 2;
    let controlPoint = createControlPoint(
      node.id, child.id, placePointOnVector([node.lon, node.lat], flow, cpDistance), anchorPoint, DISTANCE, false
    );
    controlPoints.push(controlPoint);
    return [anchorPoints, controlPoints];
  }
  // Create edge points 
  let normalFlow = getPerpendicularVector(flow);
  let [edgePoint1, edgePoint2] = [
    placePointOnVector([node.lon, node.lat], normalFlow, node.weight/2),
    placePointOnVector([node.lon, node.lat], invertVector(normalFlow), node.weight/2)
  ]
  let childrenBarycenter = getBarycenter(children.map(c => [c.lon, c.lat]), children.map(c => c.weight));
  // Sort edgePoints by polar angle with flow 
  let sortedEdgePoints = polarSorting([edgePoint1, edgePoint2], invertVector(flow), [node.lon, node.lat]);
  // Sort Children by polar angle with flow
  let sortedChildren = polarSorting(children, invertVector(flow), [node.lon, node.lat]);
  let edgePoint = sortedEdgePoints[0];
  let normalVector = getVectorFromTwoPoints(edgePoint, sortedEdgePoints[1]);
  let shiftDistance;
  for(let i = 0; i < children.length; i++){
    if(i>0){
      edgePoint = placePointOnVector(edgePoint, normalVector, shiftDistance);
    }
    let child = sortedChildren[i];
    shiftDistance = node.children[child.id]/2;
    let anchorPoint = createAnchorPoint(
      node.id, child.id, placePointOnVector(edgePoint, normalVector, shiftDistance), false
    );
    anchorPoints.push(anchorPoint);
    let cpDistance = getAbsoluteDistanceBetweenTwoPoints([child.lon, child.lat], [node.lon, node.lat])*DISTANCE;
    let controlPoint = createControlPoint(
      node.id, child.id, placePointOnVector(anchorPoint.point, flow, cpDistance), anchorPoint, DISTANCE/2, false
    );
    controlPoints.push(controlPoint);
    // Displace edge point for next child
    edgePoint = placePointOnVector(edgePoint, normalVector, shiftDistance);
  }


  // Scale control point distance based on angle between flow and child direction
  let maxAngle, minAngle;
  let angles = children.map(c => { 
    let childDirection = getVectorFromTwoPoints([node.lon, node.lat], [c.lon, c.lat]);
    let angle = Math.acos((flow[0]*childDirection[0] + flow[1]*childDirection[1]) / (Math.sqrt(flow[0]**2 + flow[1]**2) * Math.sqrt(childDirection[0]**2 + childDirection[1]**2)));
    return angle;
  });
  maxAngle = Math.max(...angles);
  minAngle = Math.min(...angles);
  let angleRange = maxAngle - minAngle || 1; // avoid division by zero
  controlPoints.forEach((cp, i) => {
    let distanceFactor = DISTANCE /2 * (1.5 + (maxAngle - angles[i]) / angleRange); // closer to flow direction => larger distance
    // Re-compute distance between node and child for control point placement
    let childId = cp.childId;
    let child = findNodeById(nodes, childId);
    let cpDistance = getAbsoluteDistanceBetweenTwoPoints(cp.anchorPoint.point, [child.lon, child.lat])*distanceFactor;
    cp.point = placePointOnVector(cp.anchorPoint.point, flow, cpDistance);
    cp.distanceFactor = distanceFactor;
  });
  return [anchorPoints, controlPoints];
}


// MAIN WORKER FUNCTION
// Les nœuds d'un flowmap sont envoyés UNE fois par worker (message 'init'), puis chaque tâche ne porte que l'identifiant
// du nœud à traiter : évite de recopier tout le dictionnaire pour chaque nœud.
const datasets = new Map();

self.onmessage = function (e) {
  if (e.data.type === 'init') {
    const arr = Array.isArray(e.data.nodes) ? e.data.nodes : Object.values(e.data.nodes);
    const byId = new Map(arr.map(n => [n.id, n]));
    datasets.set(e.data.key, { nodesArray: arr, byId });
    return;
  }
  if (e.data.type === 'release') {
    datasets.delete(e.data.key);
    return;
  }
  // Tâche groupée : une liste de nœuds d'un flowmap déjà reçu ; les résultats sont concaténés dans l'ordre des nœuds
  if (e.data.key !== undefined && e.data.currentNodeIds !== undefined) {
    const set = datasets.get(e.data.key);
    const out = [];
    for (const id of e.data.currentNodeIds) {
      const r = processNode(set.byId.get(id), set.nodesArray);
      for (let i = 0; i < r.length; i++) {
        out.push(r[i]);
      }
    }
    self.postMessage(out);
    return;
  }
  // Tâche isolée (ancien protocole)
  let { currentNode, nodes } = e.data;
  let nodesArray;
  if (e.data.key !== undefined) {
    const set = datasets.get(e.data.key);
    nodesArray = set.nodesArray;
    currentNode = set.byId.get(e.data.currentNodeId);
  } else {
    nodesArray = Array.isArray(nodes) ? nodes : Object.values(nodes);
  }
  self.postMessage(processNode(currentNode, nodesArray));
}

// Calcule les points de contrôle d'un nœud (renvoie le tableau de résultats)
function processNode(currentNode, nodesArray) {
  currentNode.children = currentNode.children || {};
  let results = [];

   
  // // Leaf node test
  let parentNodes = getParentsById(nodesArray, currentNode);
  let childrenNodes = getChildrenById(nodesArray, currentNode);
  childrenNodes = childrenNodes.filter(c => c !== null && c !== undefined);
  if((childrenNodes===undefined && parentNodes === undefined) || (childrenNodes.length === 0 && parentNodes.length === 0)){
    return results;
  }
  // LEAF
  if(childrenNodes.length === 0 && parentNodes.length > 0){
    let parentsBarycenter = getBarycenter(parentNodes.map(p => [p.lon, p.lat]), parentNodes.map(p => p.weight));
    let flow = getVectorFromTwoPoints(parentsBarycenter, [currentNode.lon, currentNode.lat]);
    results = createParentControlPoints(currentNode, nodesArray, parentNodes, flow);
    return results;
  }
  // ROOT
  if(parentNodes.length === 0 && childrenNodes.length > 0){
    childrenNodes = childrenNodes.filter(c => c !== null && c !== undefined);
    let childrenBarycenter = getBarycenter(childrenNodes.map(c => [c.lon, c.lat]), childrenNodes.map(c => c.weight));
    let flow = getVectorFromTwoPoints([currentNode.lon, currentNode.lat], childrenBarycenter);
    results = createChildControlPoints(currentNode, nodesArray, childrenNodes, flow);
    return results;
  }

  // let parentsBarycenter = getBarycenter(parentNodes.map(p => [p.lon, p.lat]), parentNodes.map(p => p.weight));
  // let childrenBarycenter = getBarycenter(childrenNodes.map(c => [c.lon, c.lat]), childrenNodes.map(c => c.weight));
  let parentsBarycenter = getBarycenter(parentNodes.map(p => [p.lon, p.lat]), parentNodes.map(p => getAbsoluteDistanceBetweenTwoPoints([p.lon, p.lat], [currentNode.lon, currentNode.lat])));
  let childrenBarycenter = getBarycenter(childrenNodes.map(c => [c.lon, c.lat]), childrenNodes.map(c => getAbsoluteDistanceBetweenTwoPoints([c.lon, c.lat], [currentNode.lon, currentNode.lat])));
  let cp1 = [(parentsBarycenter[0] +4*currentNode.lon - childrenBarycenter[0]) / 4,
     (parentsBarycenter[1] +4*currentNode.lat - childrenBarycenter[1]) / 4];
  let cp2 = [2*currentNode.lon - cp1[0], 2*currentNode.lat - cp1[1]];
    cp1 = [(2*cp1[0]-currentNode.lon)/3, (2*cp1[1]-currentNode.lat)/3];
    cp2 = [(2*cp2[0]-currentNode.lon)/3, (2*cp2[1]-currentNode.lat)/3];


  let flow = getVectorFromTwoPoints(cp1, cp2);
  // Normalize flow 
  flow = normalizeVector(flow);
  // TEST --- IGNORE ---
  // let flow = getVectorFromTwoPoints([currentNode.lon, currentNode.lat], childrenBarycenter); --- IGNORE ---
 
  // Regular node
  //  flow = findBestOrientationOptim(currentNode, getBarycenter(childrenNodes.map(c => [c.lon, c.lat]), childrenNodes.map(c => c.weight)), getBarycenter(parentNodes.map(p => [p.lon, p.lat]), parentNodes.map(p => p.weight)), DISTANCE, 'distance');
   // A CORRIGER
   let parentResults = createParentControlPoints(currentNode, nodesArray, parentNodes, flow);
  // A FAIRE
   let childResults = createChildControlPoints(currentNode, nodesArray, childrenNodes, flow);
   results = [
    ...parentResults,
    ...childResults
   ]
   return results;
}
