import { describe, it, expect } from "vitest";
import { buildRoadGraph, findShortestRoute } from "../utils/roadGraph";
import type { GenerationManifest, UnifiedGeographicDataset } from "../types/api";

const SAMPLE_MANIFEST = {
  coordinate_reference_system: "EPSG:32643",
  local_origin: {
    easting_m: 271800,
    northing_m: 2094500,
    elevation_m: 0,
  },
} as unknown as GenerationManifest;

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
} as unknown as UnifiedGeographicDataset;

describe("roadGraph A* pathfinding", () => {
  it("builds a connected road graph from dataset features", () => {
    const graph = buildRoadGraph(MOCK_DATASET, SAMPLE_MANIFEST);
    expect(graph.nodes.size).toBeGreaterThanOrEqual(2);
    expect(graph.edgeCount).toBeGreaterThan(0);
  });

  it("finds a shortest route between two nearby points", () => {
    const graph = buildRoadGraph(MOCK_DATASET, SAMPLE_MANIFEST);
    const allNodes = Array.from(graph.nodes.values());
    const start = allNodes[0];
    const end = allNodes[allNodes.length - 1];
    const route = findShortestRoute(graph, start.xz, end.xz);
    expect(route.found).toBe(true);
    expect(route.pathXZ.length).toBeGreaterThanOrEqual(2);
    expect(route.distanceMeters).toBeGreaterThan(0);
  });
});
