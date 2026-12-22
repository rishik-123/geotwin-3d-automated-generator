/**
 * Unit tests for Phase 6 coordinate transforms, feature indexing, A* road routing, and Viewer3DShell controls.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

vi.mock("@react-three/fiber", () => ({
  Canvas: ({ children }: { children: React.ReactNode }) => <div data-testid="r3f-canvas">{children}</div>,
  useFrame: () => {},
  useThree: () => ({ camera: { position: { set: () => {} }, quaternion: { setFromEuler: () => {} } }, gl: { domElement: document.createElement("div") } }),
}));
vi.mock("@react-three/drei", () => ({
  GizmoHelper: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  GizmoViewport: () => null,
  Html: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  OrbitControls: () => null,
  PointerLockControls: () => null,
  Sky: () => null,
  Line: () => null,
}));
import type { GenerationManifest, UnifiedGeographicDataset } from "../types/api";
import {
  hasGeographicReference,
  localXZToLonLat,
  lonLatToLocalXZ,
  lonLatToUtm,
  parseUtmEpsg,
} from "../utils/geoCoords";
import { buildRoadGraph, findShortestRoute } from "../utils/roadGraph";
import { buildFeatureIndex, findFeatureAtPoint, searchFeatures } from "../utils/sceneIndex";
import { Viewer3DShell } from "../components/Viewer3DShell";

const originLon = 72.8332;
const originLat = 18.9318;
const originUtm = lonLatToUtm(originLon, originLat, 43, true);

const SAMPLE_MANIFEST: GenerationManifest = {
  project_id: "proj-1",
  dataset_job_id: "ds-1",
  generation_job_id: "gen-1",
  coordinate_reference_system: "EPSG:32643",
  local_origin: {
    origin_lon: originLon,
    origin_lat: originLat,
    origin_easting_m: originUtm.easting,
    origin_northing_m: originUtm.northing,
  },
  building_count: 1,
  road_count: 1,
  path_count: 1,
  water_count: 0,
  park_count: 0,
  tree_count: 0,
  terrain_info: {
    terrain_derived: false,
    source_name: "Flat-Ground Fallback",
    crs: "EPSG:32643",
    datum_offset_m: 0,
    grid_resolution: 16,
    vertex_count: 256,
    face_count: 450,
  },
  generated_mesh_count: 3,
  total_vertices: 300,
  total_faces: 500,
  export_file_size_bytes: 12000,
  generation_duration_seconds: 1.2,
  storage_backend: "rustfs",
  model_url: "/api/v1/jobs/gen-1/model",
  labels: [],
  warnings: [],
  skipped_features: 0,
  provenance_summary: {},
};

const SAMPLE_DATASET: UnifiedGeographicDataset = {
  aoi_bbox: [72.83, 18.93, 72.836, 18.934],
  original_crs: "EPSG:4326",
  normalized_crs: "EPSG:32643",
  buildings: {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        geometry: {
          type: "Polygon",
          coordinates: [
            [
              [72.8330, 18.9316],
              [72.8334, 18.9316],
              [72.8334, 18.9320],
              [72.8330, 18.9320],
              [72.8330, 18.9316],
            ],
          ],
        },
        properties: {
          osm_id: "way/1001",
          name: "Horniman Heritage Hall",
          category: "commercial",
          height_m: 18,
          levels: 5,
          height_source: "estimated",
        },
      },
    ],
  },
  roads: {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        geometry: {
          type: "LineString",
          coordinates: [
            [72.8325, 18.9315],
            [72.8332, 18.9315],
          ],
        },
        properties: { osm_id: "way/2001", name: "Circle Road", highway: "secondary", is_pedestrian: false },
      },
      {
        type: "Feature",
        geometry: {
          type: "LineString",
          coordinates: [
            [72.8332, 18.9315],
            [72.8338, 18.9322],
          ],
        },
        properties: { osm_id: "way/2002", name: "Garden Walkway", highway: "footway", is_pedestrian: true },
      },
    ],
  },
  open_spaces: { type: "FeatureCollection", features: [] },
  pois: { type: "FeatureCollection", features: [] },
  terrain: {
    status: "unavailable",
    source_name: "Flat-Ground Fallback",
    licence: "N/A",
    crs: "EPSG:32643",
    acquisition_date: "2026-12-22",
    coverage_bbox: [72.83, 18.93, 72.836, 18.934],
    sample_count: 0,
    detail: "No DEM",
  },
  validation_stats: {
    raw_elements: 3,
    buildings_count: 1,
    buildings_with_known_heights: 0,
    buildings_with_estimated_heights: 1,
    buildings_missing_heights: 0,
    roads_count: 1,
    pedestrian_paths_count: 1,
    total_road_length_m: 120,
    water_count: 0,
    parks_count: 0,
    pois_count: 0,
    trees_count: 0,
    geometries_repaired: 0,
    geometries_dropped: 0,
  },
};

describe("Phase 6 Viewer Coordinate, Search, and Routing", () => {
  it("transforms WGS84 lon/lat to local XZ and back accurately", () => {
    expect(parseUtmEpsg("EPSG:32643")).toEqual({ zone: 43, northern: true });
    expect(hasGeographicReference(SAMPLE_MANIFEST)).toBe(true);
    expect(hasGeographicReference(null)).toBe(false);

    const xz = lonLatToLocalXZ(72.8342, 18.9328, SAMPLE_MANIFEST);
    expect(xz).not.toBeNull();
    const back = localXZToLonLat(xz![0], xz![1], SAMPLE_MANIFEST);
    expect(back).not.toBeNull();
    expect(back![0]).toBeCloseTo(72.8342, 5);
    expect(back![1]).toBeCloseTo(18.9328, 5);
  });

  it("indexes features, finds clicked building, and searches metadata", () => {
    const idx = buildFeatureIndex(SAMPLE_DATASET, SAMPLE_MANIFEST);
    expect(idx.length).toBe(3);

    const bHit = findFeatureAtPoint(idx, 0, 0);
    expect(bHit?.name).toBe("Horniman Heritage Hall");
    expect(bHit?.heightM).toBe(18);

    expect(searchFeatures(idx, "Horniman").length).toBe(1);
    expect(searchFeatures(idx, "way/2002").length).toBe(1);
    expect(searchFeatures(idx, "footway").length).toBe(1);
  });

  it("calculates shortest route on connected network and fails gracefully on disconnected/empty network", () => {
    const graph = buildRoadGraph(SAMPLE_DATASET, SAMPLE_MANIFEST);
    const startXZ = lonLatToLocalXZ(72.8325, 18.9315, SAMPLE_MANIFEST)!;
    const endXZ = lonLatToLocalXZ(72.8338, 18.9322, SAMPLE_MANIFEST)!;

    const okRoute = findShortestRoute(graph, startXZ, endXZ);
    expect(okRoute.found).toBe(true);
    expect(okRoute.distanceMeters).toBeGreaterThan(100);
    expect(okRoute.pathXZ.length).toBeGreaterThanOrEqual(2);

    const emptyGraph = buildRoadGraph(null, SAMPLE_MANIFEST);
    const noRoute = findShortestRoute(emptyGraph, startXZ, endXZ);
    expect(noRoute.found).toBe(false);
    expect(noRoute.reason).toContain("No road");
  });

  it("renders Phase 6 Viewer3DShell controls and toggles", () => {
    render(<Viewer3DShell dataset={SAMPLE_DATASET} manifest={SAMPLE_MANIFEST} projectName="Test Twin" />);
    expect(screen.getByText(/Orbit/)).toBeInTheDocument();
    expect(screen.getByText(/First-Person/)).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/Search 3 indexed features/)).toBeInTheDocument();

    fireEvent.click(screen.getByText(/Layers & Settings/));
    expect(screen.getByText(/Wireframe Buildings/)).toBeInTheDocument();
    expect(screen.getByText(/Reset Layers/)).toBeInTheDocument();
  });
});
