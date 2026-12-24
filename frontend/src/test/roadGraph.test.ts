import { describe, it, expect } from "vitest";
import { buildRoadGraph, findShortestRoute } from "../utils/roadGraph";
import type { UnifiedGeographicDataset } from "../types/api";

const MOCK_DATASET = {
  roads: {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        geometry: {
          type: "LineString",
          coordinates: [
            [72.833, 18.932],
            [72.834, 18.932],
            [72.834, 18.933],
          ],
        },
        properties: { name: "Main St", highway: "primary" },
      },
    ],
  },
  local_origin: {
    utm_crs: "EPSG:32643",
    origin_lon: 72.833,
    origin_lat: 18.932,
  },
} as unknown as UnifiedGeographicDataset;

describe("roadGraph A* pathfinding", () => {
  it("builds a connected road graph from dataset features", () => {
    const graph = buildRoadGraph(MOCK_DATASET);
    expect(graph.nodes.length).toBeGreaterThanOrEqual(2);
  });

  it("finds a shortest route between two nearby points", () => {
    const graph = buildRoadGraph(MOCK_DATASET);
    const start = graph.nodes[0];
    const end = graph.nodes[graph.nodes.length - 1];
    const route = findShortestRoute(graph, [start.x, start.z], [end.x, end.z]);
    expect(route).not.toBeNull();
    expect(route!.points.length).toBeGreaterThanOrEqual(2);
    expect(route!.distanceMeters).toBeGreaterThan(0);
  });
});
