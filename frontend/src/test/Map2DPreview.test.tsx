import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { Map2DPreview } from "../components/Map2DPreview";
import type { UnifiedGeographicDataset } from "../types/api";

vi.mock("leaflet", () => {
  const mockLayer = {
    addTo: vi.fn().mockReturnThis(),
    clearLayers: vi.fn(),
    bindPopup: vi.fn(),
  };
  return {
    default: {
      map: vi.fn(() => ({ remove: vi.fn(), fitBounds: vi.fn() })),
      tileLayer: vi.fn(() => mockLayer),
      layerGroup: vi.fn(() => mockLayer),
      latLngBounds: vi.fn(() => ({})),
      rectangle: vi.fn(() => mockLayer),
      geoJSON: vi.fn(() => mockLayer),
    },
  };
});

const EMPTY_DATASET = {
  aoi_bbox: [72.83, 18.93, 72.84, 18.94],
  original_crs: "EPSG:4326",
  normalized_crs: "EPSG:32643",
  buildings: { type: "FeatureCollection", features: [] },
  roads: { type: "FeatureCollection", features: [] },
  open_spaces: { type: "FeatureCollection", features: [] },
  validation_stats: {
    raw_elements: 0,
    buildings_count: 0,
    buildings_with_known_heights: 0,
    buildings_with_estimated_heights: 0,
    buildings_missing_heights: 0,
    roads_count: 0,
    pedestrian_paths_count: 0,
    total_road_length_m: 0,
    water_count: 0,
    parks_count: 0,
    pois_count: 0,
    trees_count: 0,
    geometries_repaired: 0,
    geometries_dropped: 0,
  },
} as unknown as UnifiedGeographicDataset;

describe("Map2DPreview", () => {
  it("renders legend items when dataset is provided", () => {
    render(<Map2DPreview bbox={[72.83, 18.93, 72.84, 18.94]} dataset={EMPTY_DATASET} />);
    expect(screen.getByText(/Verified Height Building/i)).toBeInTheDocument();
    expect(screen.getByText(/Estimated Height \/ Pedestrian/i)).toBeInTheDocument();
  });
});
