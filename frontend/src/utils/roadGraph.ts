import type { GenerationManifest, UnifiedGeographicDataset } from "../types/api";
import { lonLatToLocalXZ } from "./geoCoords";

export interface RoadGraphNode {
  id: string;
  xz: [number, number];
  neighbors: { to: string; weight: number }[];
}

export interface RoadGraph {
  nodes: Map<string, RoadGraphNode>;
  edgeCount: number;
}

export interface RouteResult {
  found: boolean;
  pathXZ: [number, number][];
  distanceMeters: number;
  nodeCount: number;
  reason?: string;
}

function quantizeKey(x: number, z: number, cellM = 1.5): string {
  const qx = Math.round(x / cellM);
  const qz = Math.round(z / cellM);
  return `${qx}_${qz}`;
}

export function buildRoadGraph(
  dataset?: UnifiedGeographicDataset | null,
  manifest?: GenerationManifest | null
): RoadGraph {
  const nodes = new Map<string, RoadGraphNode>();
  let edgeCount = 0;

  if (!dataset || !manifest) return { nodes, edgeCount };
  const roadFeatures = (dataset.roads?.features || []) as Record<string, unknown>[];

  const getOrCreateNode = (x: number, z: number): RoadGraphNode => {
    const key = quantizeKey(x, z);
    let node = nodes.get(key);
    if (!node) {
      node = { id: key, xz: [x, z], neighbors: [] };
      nodes.set(key, node);
    }
    return node;
  };

  const addLine = (coords: number[][]) => {
    const ptsXZ: [number, number][] = [];
    for (const c of coords) {
      if (c.length < 2) continue;
      const xz = lonLatToLocalXZ(c[0], c[1], manifest);
      if (xz) ptsXZ.push(xz);
    }
    for (let i = 0; i < ptsXZ.length - 1; i++) {
      const a = getOrCreateNode(ptsXZ[i][0], ptsXZ[i][1]);
      const b = getOrCreateNode(ptsXZ[i + 1][0], ptsXZ[i + 1][1]);
      if (a.id === b.id) continue;
      const dist = Math.hypot(b.xz[0] - a.xz[0], b.xz[1] - a.xz[1]);
      a.neighbors.push({ to: b.id, weight: dist });
      b.neighbors.push({ to: a.id, weight: dist });
      edgeCount += 1;
    }
  };

  for (const feat of roadFeatures) {
    const geom = feat.geometry as { type?: string; coordinates?: unknown } | undefined;
    if (!geom?.coordinates) continue;
    if (geom.type === "LineString") {
      addLine(geom.coordinates as number[][]);
    } else if (geom.type === "MultiLineString") {
      for (const line of geom.coordinates as number[][][]) {
        addLine(line);
      }
    }
  }

  return { nodes, edgeCount };
}

export function findNearestGraphNode(graph: RoadGraph, xz: [number, number]): RoadGraphNode | null {
  let best: RoadGraphNode | null = null;
  let bestDist = Infinity;
  for (const node of graph.nodes.values()) {
    const d = Math.hypot(node.xz[0] - xz[0], node.xz[1] - xz[1]);
    if (d < bestDist) {
      bestDist = d;
      best = node;
    }
  }
  return best;
}

/** Dijkstra shortest path on the local-metric road/path graph. */
export function findShortestRoute(
  graph: RoadGraph,
  startXZ: [number, number],
  endXZ: [number, number]
): RouteResult {
  if (graph.nodes.size === 0 || graph.edgeCount === 0) {
    return {
      found: false,
      pathXZ: [],
      distanceMeters: 0,
      nodeCount: 0,
      reason: "No road or pedestrian path network data is available in this dataset.",
    };
  }

  const startNode = findNearestGraphNode(graph, startXZ);
  const endNode = findNearestGraphNode(graph, endXZ);
  if (!startNode || !endNode) {
    return {
      found: false,
      pathXZ: [],
      distanceMeters: 0,
      nodeCount: 0,
      reason: "Could not snap start or destination to the road network.",
    };
  }

  const dist = new Map<string, number>();
  const prev = new Map<string, string>();
  const unvisited = new Set<string>(graph.nodes.keys());

  for (const id of unvisited) dist.set(id, Infinity);
  dist.set(startNode.id, 0);

  while (unvisited.size > 0) {
    let currId: string | null = null;
    let bestD = Infinity;
    for (const id of unvisited) {
      const d = dist.get(id) ?? Infinity;
      if (d < bestD) {
        bestD = d;
        currId = id;
      }
    }
    if (!currId || bestD === Infinity || currId === endNode.id) break;
    unvisited.delete(currId);

    const currNode = graph.nodes.get(currId);
    if (!currNode) continue;
    for (const edge of currNode.neighbors) {
      if (!unvisited.has(edge.to)) continue;
      const alt = bestD + edge.weight;
      if (alt < (dist.get(edge.to) ?? Infinity)) {
        dist.set(edge.to, alt);
        prev.set(edge.to, currId);
      }
    }
  }

  const totalDist = dist.get(endNode.id) ?? Infinity;
  if (!Number.isFinite(totalDist)) {
    return {
      found: false,
      pathXZ: [],
      distanceMeters: 0,
      nodeCount: 0,
      reason: "No connected road/path route exists between the selected start and destination.",
    };
  }

  const pathIds: string[] = [];
  let cur: string | undefined = endNode.id;
  while (cur) {
    pathIds.push(cur);
    if (cur === startNode.id) break;
    cur = prev.get(cur);
  }
  pathIds.reverse();
  const pathXZ = pathIds.map((id) => graph.nodes.get(id)!.xz);

  return {
    found: true,
    pathXZ,
    distanceMeters: Math.round(totalDist * 10) / 10,
    nodeCount: pathXZ.length,
  };
}
