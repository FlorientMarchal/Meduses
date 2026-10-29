# FlowPat layout

The flow-map layout algorithm on its own: it takes a FlowPat graph (a DAG produced by the
pipeline) and computes, for every edge, the geometry of a flow that joins seamlessly with
the other flows at each node. It has no dependency on D3 or on any rendering code.

## Files

| File | Role |
|---|---|
| `index.js` | Public entry point |
| `graphFormat.js` | `toNodeDict`: pipeline JSON → node dictionary used by the layout |
| `layoutComputation.js` | `computeFlowMap`, `adjustControlPointDistance` |
| `worker.js` | Per-node anchor/control-point computation (runs in Web Workers) |
| `workerPool.js`, `poolInstance.js` | Pool of 3 module workers, created when the module is imported |
| `utils/` | Geometry and graph helpers |

## Requirements

- A browser with **module Web Workers** (`new Worker(url, { type: 'module' })`).
- The files must be **served over HTTP(S)**, keeping this folder structure: the worker is
  loaded from `./worker.js` relative to `workerPool.js`. Opening the page with `file://`
  will not work.

## Usage

```js
import { toNodeDict, computeFlowMap, adjustControlPointDistance } from './layout/index.js';

const graph = await (await fetch('sample/pelagia_Jellyfish_record_189245.json')).json();   // sample graph shipped with the archive
const nodes = toNodeDict(graph);

// 1. Project every node to screen coordinates BEFORE the layout:
//    `lon` becomes x and `lat` becomes y (pointing down), in pixels.
for (const node of Object.values(nodes)) {
  const [x, y] = project(node.lon, node.lat);   // your projection
  node.lon = x;
  node.lat = y;
}

// 2. Compute the flows. widthFactor = pixels per unit of weight
//    (weights are shares of all trajectories, so 50 => a node crossed by every trajectory is 50 px wide).
const flows = await computeFlowMap(nodes, 50);

// 3. Optional: pull control points towards their anchors to straighten flows.
//    0 = control point on the anchor, 1 = halfway to its default position (demo default).
adjustControlPointDistance(flows, 1);
```

`computeFlowMap` **mutates** `nodes` (weights are multiplied by `widthFactor`): call
`toNodeDict` again on the original JSON before recomputing with another width.

## Input

The graph JSON written by the pipeline:

```json
{
  "meta":  { "name": "pelagia_Jellyfish_record_189245",
             "group": { "observation_id": "Jellyfish_record_189245" }, "trajectories": 100, ... },
  "nodes": [ { "id": 0, "lat": 43.1, "lon": 5.2, "time": 0.0, "role": "start",
               "category": "all", "trajectories": 100, "weight": 1.0 } ],
  "edges": [ { "source": 0, "target": 1, "trajectories": 12, "weight": 0.12 } ],
  "paths": { "0": [0, 1, 7, 31], ... }
}
```

`role` is `start`, `intermediate` or `end`; `weight` is the share of all trajectories.
`paths` maps each trajectory id to the node ids it traverses, in order; the layout does
not use it.
`toNodeDict` turns it into `{ "<id>": { id, lat, lon, time, weight, category, role,
children: { "<id>": weight }, parents: { "<id>": weight } } }`.

## Output

`computeFlowMap` resolves to one flow per edge:

```js
{
  points: [departureAnchor, departureControl, arrivalControl, arrivalAnchor],
  weight,     // edge weight * widthFactor: the stroke width in pixels
  time,       // time of the source node
  category    // category of the source node
}
```

Each of the four points is an object whose `point` field holds `[x, y]` in the same
screen coordinates as the input (they also carry `parentId`, `childId` and `arrival`;
control points additionally keep their `defaultPoint` and `anchorPoint`).

The demo draws each flow as an SVG path through the four points with a uniform cubic
B-spline (`d3.line().curve(d3.curveBasis)`), `stroke-width = weight`, no fill, sorted by
increasing `time`. For identical results in another renderer, use the same curve: through
points P0..P3 it is the cubic Bézier segments that `d3.curveBasis` produces, starting at P0
and ending at P3.
