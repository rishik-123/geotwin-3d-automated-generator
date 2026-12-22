/**
 * Builds an undirected weighted road/path graph from UnifiedGeographicDataset and runs A* shortest-path routing.
 */
import type { GenerationManifest, UnifiedGeographicDataset } from "../types/api";
import { lonLatToLocalXZ } from "./geoCoords";

/** Represents a snapped intersection or densified node in the local-metric road/path graph. */
export interface RoadGraphNode {
  id: string;
  xz: [number, number];
  neighbors: { to: string; weight: number }[];
}

/** Undirected weighted graph built from OSM road and pedestrian path LineStrings. */
export interface RoadGraph {
  nodes: Map<string, RoadGraphNode>;
  edgeCount: number;
}

/** Output of the A* shortest-path search in local metric (X, Z) coordinates. */
export interface RouteResult {
  found: boolean;
  pathXZ: [number, number][];
  distanceMeters: number;
  nodeCount: number;
  algorithm: "A*";
  reason?: string;
}

/** Quantize (x, z) to a 2.5m grid cell so T-junctions and nearby endpoints snap together. */
function quantizeKey(x: number, z: number, cellM = 2.5): string {
  const qx = Math.round(x / cellM);
  const qz = Math.round(z / cellM);
  return `${qx}_${qz}`;
}

/**
 * Build a connected road and pedestrian-path graph from a UnifiedGeographicDataset.
 * Densifies segments every 3.5m so T-junctions and mid-block intersections connect cleanly
 * instead of forcing long detours around the neighborhood.
 */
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

  const addEdge = (a: RoadGraphNode, b: RoadGraphNode) => {
    if (a.id === b.id) return;
    if (a.neighbors.some((n) => n.to === b.id)) return;
    const dist = Math.hypot(b.xz[0] - a.xz[0], b.xz[1] - a.xz[1]);
    a.neighbors.push({ to: b.id, weight: dist });
    b.neighbors.push({ to: a.id, weight: dist });
    edgeCount += 1;
  };

  const addLine = (coords: number[][]) => {
    if (nodes.size >= 25000) return;
    const ptsXZ: [number, number][] = [];
    for (const c of coords) {
      if (c.length < 2) continue;
      const xz = lonLatToLocalXZ(c[0], c[1], manifest);
      if (xz && Number.isFinite(xz[0]) && Number.isFinite(xz[1])) {
        ptsXZ.push(xz);
      }
    }
    for (let i = 0; i < ptsXZ.length - 1; i++) {
      if (nodes.size >= 25000) break;
      const [x0, z0] = ptsXZ[i];
      const [x1, z1] = ptsXZ[i + 1];
      const segLen = Math.hypot(x1 - x0, z1 - z0);
      if (!Number.isFinite(segLen) || segLen > 10000) continue;
      const steps = Math.min(60, Math.max(1, Math.ceil(segLen / 5.0)));
      let prevNode = getOrCreateNode(x0, z0);
      for (let s = 1; s <= steps; s++) {
        const t = s / steps;
        const currNode = getOrCreateNode(x0 + (x1 - x0) * t, z0 + (z1 - z0) * t);
        addEdge(prevNode, currNode);
        prevNode = currNode;
      }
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

/** Find the closest road-network node to a given local (x, z) point. */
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

/** Euclidean straight-line heuristic h(n) used by A* (admissible in 2D metric space). */
function heuristicMeters(a: [number, number], b: [number, number]): number {
  return Math.hypot(b[0] - a[0], b[1] - a[1]);
}

/**
 * Compute shortest path between two local (x, z) coordinates using the A* (A-Star) algorithm.
 * Returns a Google Maps-ready polyline in local meters or an explicit disconnected/unavailable reason.
 */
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
      algorithm: "A*",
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
      algorithm: "A*",
      reason: "Could not snap start or destination to the road network.",
    };
  }

  // A* open set, g-score (actual cost from start), and f-score (g + Euclidean heuristic)
  // Binary min-heap for O((V + E) log V) A* without freezing on large Mode A graphs
  const heap: { id: string; f: number }[] = [
    { id: startNode.id, f: heuristicMeters(startNode.xz, endNode.xz) },
  ];
  const pushHeap = (item: { id: string; f: number }) => {
    heap.push(item);
    let idx = heap.length - 1;
    while (idx > 0) {
      const p = (idx - 1) >> 1;
      if (heap[p].f <= heap[idx].f) break;
      [heap[p], heap[idx]] = [heap[idx], heap[p]];
      idx = p;
    }
  };
  const popHeap = (): { id: string; f: number } | undefined => {
    if (heap.length === 0) return undefined;
    const top = heap[0];
    const last = heap.pop()!;
    if (heap.length > 0) {
      heap[0] = last;
      let idx = 0;
      const n = heap.length;
      while (true) {
        let smallest = idx;
        const l = 2 * idx + 1;
        const r = 2 * idx + 2;
        if (l < n && heap[l].f < heap[smallest].f) smallest = l;
        if (r < n && heap[r].f < heap[smallest].f) smallest = r;
        if (smallest === idx) break;
        [heap[idx], heap[smallest]] = [heap[smallest], heap[idx]];
        idx = smallest;
      }
    }
    return top;
  };

  const closedSet = new Set<string>();
  const cameFrom = new Map<string, string>();
  const gScore = new Map<string, number>([[startNode.id, 0]]);
  let expansions = 0;

  while (heap.length > 0 && expansions < 120000) {
    const top = popHeap();
    if (!top) break;
    const currId = top.id;
    if (closedSet.has(currId)) continue;
    expansions += 1;

    if (currId === endNode.id) {
      const pathIds: string[] = [];
      let cur: string | undefined = endNode.id;
      while (cur) {
        pathIds.push(cur);
        if (cur === startNode.id) break;
        cur = cameFrom.get(cur);
      }
      pathIds.reverse();
      let pathXZ = pathIds
        .map((id) => graph.nodes.get(id)?.xz)
        .filter((xz): xz is [number, number] => Boolean(xz && Number.isFinite(xz[0]) && Number.isFinite(xz[1])));
      if (pathXZ.length > 400) {
        const stride = Math.ceil(pathXZ.length / 400);
        pathXZ = pathXZ.filter((_, i) => i === 0 || i === pathXZ.length - 1 || i % stride === 0);
      }
      const totalDist = gScore.get(endNode.id) ?? 0;

      return {
        found: pathXZ.length >= 2,
        pathXZ,
        distanceMeters: Math.round(totalDist * 10) / 10,
        nodeCount: pathXZ.length,
        algorithm: "A*",
      };
    }

    closedSet.add(currId);

    const currNode = graph.nodes.get(currId);
    if (!currNode) continue;
    const currG = gScore.get(currId) ?? Infinity;

    for (const edge of currNode.neighbors) {
      if (closedSet.has(edge.to)) continue;
      const tentativeG = currG + edge.weight;
      if (tentativeG < (gScore.get(edge.to) ?? Infinity)) {
        const neighborNode = graph.nodes.get(edge.to);
        if (!neighborNode) continue;
        cameFrom.set(edge.to, currId);
        gScore.set(edge.to, tentativeG);
        pushHeap({ id: edge.to, f: tentativeG + heuristicMeters(neighborNode.xz, endNode.xz) });
      }
    }
  }

  return {
    found: false,
    pathXZ: [],
    distanceMeters: 0,
    nodeCount: 0,
    algorithm: "A*",
    reason: "No connected road/path route exists between the selected start and destination.",
  };
}
