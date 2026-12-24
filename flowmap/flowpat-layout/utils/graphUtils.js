function getNodesByLayer(nodes, layer) {

  return Object.entries(nodes).filter(([key, node]) => node.layer === layer);
}

// Index des nœuds par identifiant, construit une fois par tableau : un `find` par recherche rendait la mise en page
// quadratique (17 s pour un graphe fusionné de 31 000 nœuds). Pour chaque identifiant on garde le premier nœud du
// tableau, comme `Array.find`, avec sa position pour départager deux candidats.
const nodeIndexes = new WeakMap();

function nodeIndex(nodesArray) {
  let cached = nodeIndexes.get(nodesArray);
  if (cached === undefined || cached.size !== nodesArray.length) {
    const byId = new Map();
    nodesArray.forEach((node, position) => {
      if (!byId.has(node.id)) {
        byId.set(node.id, { node, position });
      }
    });
    cached = { size: nodesArray.length, byId };
    nodeIndexes.set(nodesArray, cached);
  }
  return cached.byId;
}

// Premier nœud dont l'identifiant vaut exactement `id` (undefined s'il n'y en a pas), comme nodesArray.find(n => n.id === id)
function findNodeById(nodesArray, id) {
  return nodeIndex(nodesArray).get(id)?.node;
}

function getNodeById(nodesArray, id) { // Checked
  // premier nœud dont l'identifiant vaut `id` ou parseInt(id) : même résultat que
  // nodesArray.find(n => n.id === id || n.id === parseInt(id))
  const index = nodeIndex(nodesArray);
  const exact = index.get(id);
  const number = parseInt(id);
  const other = Number.isNaN(number) || number === id ? undefined : index.get(number);
  const hit = exact === undefined ? other : (other === undefined || exact.position <= other.position ? exact : other);
  if (hit === undefined) {
    return null;
  }
  return hit.node; // Return the node object, not the key
}
// This function returns the node object, not the key


function buildChildrenMap(nodes){
  // Create a map of node IDs to children node objects for quick lookup
  let nodeMap = {};
  nodes.forEach(node => {
    let childrenArray = [];
    for (let childId in node.children) {
      childId = parseInt(childId);
      let childNode = getNodeById(nodes, childId);
      if (childNode) {
        childrenArray.push(childNode);
      }
    }
    nodeMap[node.id] = childrenArray;
  });
  return nodeMap;
}

function getChildrenByIdMap(nodeMap, id) {
  return nodeMap[id] || [];
}



function getChildrenById(nodes, node) {

  let childrenIds = node.children || {};
  // Get all values of childrenIds in nodes
  let children = [];
  for(let key in childrenIds){
    // get node with id === key
    let child = getNodeById(nodes, key);
    children.push(child);
  }
  return children;
}

function getParentsById(nodes, node) {
  // nodes is a dictionary of nodes {id: node}
  // Simply return nodes whose id is in nodes[id]['parents']
  let parentIDs = Object.keys(node.parents || {});
  let parents = []
  for (let pid of parentIDs) {
    let pnode = getNodeById(nodes, pid);
    if (pnode) {
      parents.push(pnode);
    }
  }
  return parents;
}


export {
  getNodesByLayer,
  getNodeById,
  findNodeById,
  getChildrenById,
  getParentsById,   
  buildChildrenMap,
  getChildrenByIdMap
};