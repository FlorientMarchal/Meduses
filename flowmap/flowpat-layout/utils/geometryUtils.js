function getBarycenter(pointArray, weights=null) {
  if (!Array.isArray(pointArray) || pointArray.length === 0) {
    return null;
    throw new Error("Input must be a non-empty array of points.");
  }
  // compute mean coordinates of points in pointArray
  if (pointArray.length === 0) {

    // throw new Error("Input array must contain valid points.");
    return null;
  }
  // normalize weights so that they such that min weight = 1
  if (weights) {
    const minWeight = Math.min(...weights);
    weights = weights.map(w => minWeight / w);
  }

  let sumLon = 0;
  let sumLat = 0;
  for (let i = 0; i < pointArray.length; i++) {
    const point = pointArray[i];
    sumLon += point[0] * (weights ? weights[i]: 1);
    sumLat += point[1]  * (weights ? weights[i]: 1);
  }
  if (weights) {
    const totalWeight = weights.reduce((a, b) => a + b, 0);
    return [sumLon / (totalWeight), sumLat / (totalWeight)];
  }
  return [sumLon / pointArray.length, sumLat / pointArray.length];
}

  
function computeDispersion(points, barycenter){
  if (!Array.isArray(points) || points.length === 0 || !Array.isArray(barycenter) || barycenter.length !== 2) {
    throw new Error("Points must be a non-empty array and barycenter must be an array with two elements: [lon, lat].");
  }
  let totalDistance = 0;
  points.forEach(point => {
    if (!Array.isArray(point) || point.length !== 2) {
      throw new Error("Each point must be an array with two elements: [lon, lat].");
    }
    const distance = getAbsoluteDistanceBetweenTwoPoints(point, barycenter);
    totalDistance += distance;
  });
  return Math.min(1 / (totalDistance / points.length), 1);
}

function rotateVector(originVector, angleInDegrees) {
 // Rotate originVector by angleInDegrees
  if (!Array.isArray(originVector) || originVector.length !== 2) {
    throw new Error("Input vector must be an array with two elements: [lon, lat].");
  }
  const angleInRadians = angleInDegrees * (Math.PI / 180);
  const cosTheta = Math.cos(angleInRadians);
  const sinTheta = Math.sin(angleInRadians);
  const [x, y] = originVector;
  const rotatedX = x * cosTheta - y * sinTheta;
  const rotatedY = x * sinTheta + y * cosTheta;
  return [rotatedX, rotatedY];
}

function performHomothety(point, center, scale) {
  // Scale point from center by scale factor
  console.log("Performing homothety on point:", point, "with center:", center, "and scale:", scale);

  if (!Array.isArray(point) || point.length !== 2 || !Array.isArray(center) || center.length !== 2) {
    throw new Error("Both point and center must be arrays with two elements: [lon, lat].");
  }
  const dx = point[0] - center[0];
  const dy = point[1] - center[1];
  return [center[0] + dx * scale, center[1] + dy * scale];
}

function updatePoint(defaultPosition, anchor, factor) {
  // Move defaultPosition away from anchor by factor
  if (!Array.isArray(defaultPosition) || defaultPosition.length !== 2 || !Array.isArray(anchor) || anchor.length !== 2) {
    throw new Error("Both defaultPosition and anchor must be arrays with two elements: [lon, lat].");
  }
  const dx = defaultPosition[0] - anchor[0];
  const dy = defaultPosition[1] - anchor[1];
  return [defaultPosition[0] + dx * factor , defaultPosition[1] + dy * factor ];
}
  



function rotatePoint(point, originPoint, newOriginPoint, isClockwise = true) {
  if (!Array.isArray(point) || point.length !== 2 || !Array.isArray(originPoint) || originPoint.length !== 2 || !Array.isArray(newOriginPoint) || newOriginPoint.length !== 2) {
    throw new Error("All inputs must be arrays with two elements: [lon, lat].");
  }
  // compute euclidean distance from point to originPoint
  const dLon = point[0] - originPoint[0];
  const dLat = point[1] - originPoint[1];
  let previousPerpendicularVector = getVectorFromTwoPoints(originPoint, point);
  let newPerpendicularVector = getPerpendicularVector(previousPerpendicularVector);
  // place point at the end of newPerpendicularVector, starting from newOriginPoint 
  // with same length as previousPerpendicularVector
  if (isClockwise) {
    newPerpendicularVector = invertVector(newPerpendicularVector);
  }
  let newPoint = placePointOnVector(newOriginPoint, newPerpendicularVector, {dLon: dLon, dLat: dLat});
  
  return newPoint;
}



function polarSorting(points, vector, center){

  // main point is center
  // vector gives the direction of the 0 
  let angle = 0;
  let angleIncrement = 2 * Math.PI / points.length;
  let sortedPoints = [];
  // For each point, compute angle with vector
  points.forEach((point, index) => {
    let pp;
    if (point.lon !== undefined && point.lat !== undefined) {
      // pointVector = getVectorFromTwoPoints(center, [point.lon, point.lat]);
      pp = [point.lon, point.lat];
    } else {
      // pointVector = getVectorFromTwoPoints(center, point);
      pp = point;
    }
    // Check if center is point or node object, if so, use center.lon and center.lat instead of center[0] and center[1]
    if (center.lon !== undefined && center.lat !== undefined) {
      center = [center.lon, center.lat];
    }
    const pointAngle = getPolarAngle(pp, vector, center);
    
    sortedPoints.push({ point: point, angle: pointAngle });
  });
  // return an array of points sorted by  angle instead of Object
  // from smallest to largest angle
  sortedPoints.sort((a, b) => a.angle - b.angle);
  sortedPoints = sortedPoints.map(p => p.point);
  return sortedPoints;
}






function angleIsAcute(angleInDegrees) {
  return angleInDegrees <= 90;
}

function getAngleBetweenTwoVectors(vectorA, vectorB) {
  if (!Array.isArray(vectorA) || vectorA.length !== 2 || !Array.isArray(vectorB) || vectorB.length !== 2) {
    throw new Error("Both vectors must be arrays with two elements: [lon, lat].");
  }
  // normalize vectors
  vectorA = normalizeVector(vectorA);
  vectorB = normalizeVector(vectorB);
  const dotProduct = vectorA[0] * vectorB[0] + vectorA[1] * vectorB[1];
  const magnitudeA = Math.sqrt(vectorA[0] * vectorA[0] + vectorA[1] * vectorA[1]);
  const magnitudeB = Math.sqrt(vectorB[0] * vectorB[0] + vectorB[1] * vectorB[1]);
  if (magnitudeA === 0 || magnitudeB === 0) {
    throw new Error("One of the vectors has zero length.");
  }
  const cosTheta = dotProduct / (magnitudeA * magnitudeB);
  // return angle in degrees
  let angle = Math.acos(cosTheta);
  if (isNaN(angle)) {
    angle = 0;
  }
  angle = angle * (180 / Math.PI);
  return angle;
} 



function getClosestPointOnLine(linePointA, linePointB, point) {
  if (!Array.isArray(linePointA) || linePointA.length !== 2 ||
      !Array.isArray(linePointB) || linePointB.length !== 2 ||
      !Array.isArray(point) || point.length !== 2) {
    throw new Error("All inputs must be arrays with two elements: [lon, lat].");
  }
  let dx = linePointB[0] - linePointA[0];
  let dy = linePointB[1] - linePointA[1];
  if (dx === 0 && dy === 0) {
    throw new Error("Line points cannot be the same.");
  }
  let t = ((point[0] - linePointA[0]) * dx + (point[1] - linePointA[1]) * dy) / (dx * dx + dy * dy);
  let closestPoint = [linePointA[0] + t * dx, linePointA[1] + t * dy];
  return closestPoint;
}


function getAbsoluteDistanceBetweenTwoPoints(pointA, pointB) {
  if (!Array.isArray(pointA) || pointA.length !== 2 || !Array.isArray(pointB) || pointB.length !== 2) {
    throw new Error("Both points must be arrays with two elements: [lon, lat].");
  }
  const dLon = pointB[0] - pointA[0];
  const dLat = pointB[1] - pointA[1]; 
  // Return Euclidean distance
  return Math.sqrt(dLon * dLon + dLat * dLat);
}

function getVectorFromTwoPoints(pointA, pointB) {
  if (!Array.isArray(pointA) || pointA.length !== 2 || !Array.isArray(pointB) || pointB.length !== 2) {
    throw new Error("Both points must be arrays with two elements: [lon, lat].");
  }
  const vectorLon = pointB[0] - pointA[0];
  const vectorLat = pointB[1] - pointA[1];
  return [vectorLon, vectorLat];
}

function getPerpendicularVector(vector) {
  if (!Array.isArray(vector) || vector.length !== 2) {
    throw new Error("Input must be an array with two elements: [lon, lat].");
  }
  const [lon, lat] = vector;
  return [-lat, lon]; // Rotate 90 degrees counter-clockwise
}

function normalizeVector(vector) {
  if (!Array.isArray(vector) || vector.length !== 2) {
    throw new Error("Input must be an array with two elements: [lon, lat].");
  }
  const [lon, lat] = vector;
  const magnitude = Math.sqrt(lon * lon + lat * lat);
  if (magnitude === 0) {
    return [0, 0]; // Avoid division by zero
  }
  return [lon / magnitude, lat / magnitude];
}


function invertVector(vector) {
  if (!Array.isArray(vector) || vector.length !== 2) {
    throw new Error("Input must be an array with two elements: [lon, lat].");
  }
  return [-vector[0], -vector[1]];
}

function placeVectorOnPoint(vector, point) {
  // Get the new vector coordinates when placed on a point
  if (!Array.isArray(vector) || vector.length !== 2 || !Array.isArray(point) || point.length !== 2) {
    throw new Error("Both vector and point must be arrays with two elements: [lon, lat].");
  }
  // const normalizedVector = normalizeVector(vector);
  const [lon, lat] = point;
  return [lon + vector[0], lat + vector[1]];
}

function selectVectorByDirection(vector, startingPoint, targetPoint){
  if (!Array.isArray(vector) || vector.length !== 2 || !Array.isArray(startingPoint) || startingPoint.length !== 2 || !Array.isArray(targetPoint) || targetPoint.length !== 2) {
    throw new Error("Inputs must be arrays with two elements: [lon, lat].");
  }

  // find best fitting vector or inverted vector based on distance to targetPoint
  let vectors = [vector, invertVector(vector)];
  let projectedPoints=[ [
    startingPoint[0] + vectors[0][0], startingPoint[1] + vectors[0][1]
  ],
  [
    startingPoint[0] + vectors[1][0], startingPoint[1] + vectors[1][1]
  ]
  ];
  let distances = projectedPoints.map(p => getAbsoluteDistanceBetweenTwoPoints(p, targetPoint));
  return distances[0] <= distances[1] ? vectors[0] : vectors[1];

  // // Compute vector from startingPoint to targetPoint
  // const vectorToTarget = getVectorFromTwoPoints(startingPoint, targetPoint);

  // // Project vector from startingPoint
  // const projectedVector = [startingPoint[0] + vector[0], startingPoint[1] + vector[1]];
  // // Compute distance between projectedVector and targetPoint
  // const distance = getAbsoluteDistanceBetweenTwoPoints(projectedVector, targetPoint);
  // // const normalizedVector = normalizeVector(vector);
  // // compute dot product for both vector and inverted vector, return the one with the highest dot product
  // const dotProduct = vectorToTarget[0] * vector[0] + vectorToTarget[1] * vector[1];
  // return dotProduct >= 0 ? vector : invertVector(vector);
}


function placePointOnVector(originPoint, vector, distance) {
  if (!Array.isArray(originPoint) || originPoint.length !== 2 || !Array.isArray(vector) || vector.length !== 2) {
    throw new Error("Both origin point and vector must be arrays with two elements: [lon, lat].");
  }
  const normalizedVector = normalizeVector(vector);
  const [lon, lat] = originPoint;
  // Compute lon and lat shifts based on distance and normalized vector
  let dlon = 0;
  let dlat = 0;
  // Retrieve dlon and dlat so that the new point is at the correct distance
  dlon = normalizedVector[0] * distance;
  dlat = normalizedVector[1] * distance;
  return [lon + dlon, lat + dlat];
}

  function getPolarAngle(point, referenceVector, referencePoint) {
    if (!Array.isArray(point) || point.length !== 2) {
      throw new Error("Input must be an array with two elements: [lon, lat].");
    }
    if (referencePoint && (!Array.isArray(referencePoint) || referencePoint.length !== 2)) {
      throw new Error("Reference point must be an array with two elements: [lon, lat].");
    }
    if (referenceVector && (!Array.isArray(referenceVector) || referenceVector.length !== 2)) {
      throw new Error("Reference vector must be an array with two elements: [lon, lat].");
    }
    // Swap from cartesian coordinates to polar coordinates where referenceVector is the 0 angle
    let angle;
    if (referencePoint) {
      // Compute vector from referencePoint to point
      let pointVector = getVectorFromTwoPoints(referencePoint, point);
      angle = Math.atan2(pointVector[1], pointVector[0]);
    } else {
      angle = Math.atan2(point[1], point[0]);
    }
    if (referenceVector) {
      let referenceAngle = Math.atan2(referenceVector[1], referenceVector[0]);
      angle -= referenceAngle;
    }
    if (angle < 0) {
      angle += 2 * Math.PI;
    }
    // Convert angle to degrees
    angle = angle * (180 / Math.PI);
    return angle;
  }

function getVectorPointProjection(vector, point) {
  if (!Array.isArray(vector) || vector.length !== 2 || !Array.isArray(point) || point.length !== 2) {
    throw new Error("Both vector and point must be arrays with two elements: [lon, lat].");
  }
  let dx, dy;
  [dx, dy] = [vector[0][0]-vector[1][0], vector[0][1]-vector[1][1]];
  let det = dx * dx + dy * dy;
  if (det === 0) {
    throw new Error("Vector points cannot be the same.");
  }
  let a = (dx*(point[0]-vector[1][0]) + dy*(point[1]-vector[1][1])) / det;
  return [vector[1][0] + a * dx, vector[1][1] + a * dy];
}

function getIntersectionPoint(vector1, point1, vector2, point2) {
  if (!Array.isArray(vector1) || vector1.length !== 2 || !Array.isArray(point1) || point1.length !== 2 || !Array.isArray(vector2) || vector2.length !== 2 || !Array.isArray(point2) || point2.length !== 2) {
    throw new Error("Inputs must be arrays with two elements: [lon, lat].");
  }
  // Convert vector to line equations and find intersection
  let line1 = {
    a: vector1[1],
    b: -vector1[0],
    c: vector1[0] * point1[1] - vector1[1] * point1[0]
  };
  let line2 = {
    a: vector2[1],
    b: -vector2[0],
    c: vector2[0] * point2[1] - vector2[1] * point2[0]
  };
  let determinant = line1.a * line2.b - line2.a * line1.b
  if (determinant === 0) {
    throw new Error("Lines are parallel, no intersection point.");
  }
  let intersectionLon = (line1.b * line2.c - line2.b * line1.c) / determinant;
  let intersectionLat = (line2.a * line1.c - line1.a * line2.c) / determinant;

  return [intersectionLon, intersectionLat]
}

export {
  getBarycenter,
  getVectorFromTwoPoints,
  getPerpendicularVector,
  normalizeVector,
  placePointOnVector,
  getPolarAngle,
  invertVector,
  selectVectorByDirection,
  getIntersectionPoint,
  placeVectorOnPoint,
  getVectorPointProjection,
  getAbsoluteDistanceBetweenTwoPoints,
  getClosestPointOnLine,
  getAngleBetweenTwoVectors,
  angleIsAcute,
  rotateVector,
  rotatePoint,
  performHomothety,
  computeDispersion,
  polarSorting,
  updatePoint
};


