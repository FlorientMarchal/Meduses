function getNodesByLayer(nodes, layer) {

  return Object.entries(nodes).filter(([key, node]) => node.layer === layer);
}

function getNodeById(nodesArray, id) { // Checked
  // filter array of objects (nodes) to find the one with the matching id
  let node = nodesArray.find(n => n.id === id || n.id === parseInt(id));
  if (!node) {
    return null;
  }
  return node; // Return the node object, not the key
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
  getChildrenById,
  getParentsById,   
  buildChildrenMap,
  getChildrenByIdMap
};