import { describe, it, expect } from "vitest";
import { hasGeographicReference, localXZToLonLat, lonLatToLocalXZ } from "../utils/geoCoords";
import type { GenerationManifest } from "../types/api";

const SAMPLE_MANIFEST = {
  coordinate_reference_system: "EPSG:32643",
  local_origin: {
    easting_m: 271800,
    northing_m: 2094500,
    elevation_m: 10,
  },
} as unknown as GenerationManifest;

describe("geoCoords utilities", () => {
  it("detects geographic reference availability", () => {
    expect(hasGeographicReference(null)).toBe(false);
    expect(hasGeographicReference(SAMPLE_MANIFEST)).toBe(true);
  });

  it("converts lon/lat to local XZ and back accurately", () => {
    const xz = lonLatToLocalXZ(72.834, 18.9325, SAMPLE_MANIFEST);
    expect(xz).not.toBeNull();
    const roundTrip = localXZToLonLat(xz![0], xz![1], SAMPLE_MANIFEST);
    expect(roundTrip).not.toBeNull();
    expect(roundTrip![0]).toBeCloseTo(72.834, 4);
    expect(roundTrip![1]).toBeCloseTo(18.9325, 4);
  });
});
