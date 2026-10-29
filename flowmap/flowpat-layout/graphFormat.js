// Convert the pipeline JSON ({nodes, edges}) into the {id: node} dictionary
// with children/parents weight maps expected by the layout computation.
export function toNodeDict(graph) {
  const nodes = {};
  graph.nodes.forEach(n => {
    nodes[n.id] = {
      id: String(n.id),
      lat: n.lat,
      lon: n.lon,
      time: n.time,
      weight: n.weight,
      category: n.category,
      role: n.role,
      children: {},
      parents: {}
    };
  });
  graph.edges.forEach(e => {
    nodes[e.source].children[e.target] = e.weight;
    nodes[e.target].parents[e.source] = e.weight;
  });
  return nodes;
}
