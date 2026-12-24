import { describe, it, expect } from "vitest";
import { buildFeatureIndex, searchFeatures } from "../utils/sceneIndex";
import type { GenerationManifest, UnifiedGeographicDataset } from "../types/api";

const SAMPLE_MANIFEST = {
  coordinate_reference_system: "EPSG:32643",
  local_origin: {
    easting_m: 271800,
    northing_m: 2094500,
    elevation_m: 0,
  },
} as unknown as GenerationManifest;

const SAMPLE_DATASET = {
  buildings: {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        geometry: {
          type: "Polygon",
          coordinates: [
            [
              [72.833, 18.932],
              [72.8332, 18.932],
              [72.8332, 18.9322],
              [72.833, 18.9322],
              [72.833, 18.932],
            ],
          ],
        },
        properties: { name: "Horniman Circle Pavilion", category: "heritage", osm_id: "way/123" },
      },
    ],
  },
  roads: { type: "FeatureCollection", features: [] },
  open_spaces: { type: "FeatureCollection", features: [] },
} as unknown as UnifiedGeographicDataset;

describe("sceneIndex utilities", () => {
  it("indexes named building features and searches by substring", () => {
    const index = buildFeatureIndex(SAMPLE_DATASET, SAMPLE_MANIFEST, null);
    expect(index.length).toBeGreaterThanOrEqual(1);

    const matches = searchFeatures(index, "Horniman");
    expect(matches.some((m) => m.name.includes("Horniman"))).toBe(true);
  });
});
