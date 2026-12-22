/**
 * Transverse Mercator (UTM) and local-metric 3D scene coordinate conversion utilities for the viewer.
 */
import type { GenerationManifest } from "../types/api";

const WGS84_A = 6378137.0;
const WGS84_F = 1 / 298.257223563;
const WGS84_E2 = 2 * WGS84_F - WGS84_F * WGS84_F;
const WGS84_EP2 = WGS84_E2 / (1 - WGS84_E2);
const UTM_K0 = 0.9996;

export interface UtmSpec {
  zone: number;
  northern: boolean;
}

export function parseUtmEpsg(crs?: string | null): UtmSpec | null {
  if (!crs) return null;
  const m = crs.trim().toUpperCase().match(/^EPSG:(326|327)(\d{2})$/);
  if (!m) return null;
  const zone = Number(m[2]);
  if (zone < 1 || zone > 60) return null;
  return { zone, northern: m[1] === "326" };
}

/** Standard WGS84 -> UTM Transverse Mercator conversion (matches pyproj EPSG:326xx/327xx). */
export function lonLatToUtm(
  lon: number,
  lat: number,
  zone: number,
  northern: boolean
): { easting: number; northing: number } {
  const latRad = (lat * Math.PI) / 180;
  const lonRad = (lon * Math.PI) / 180;
  const lon0 = (((zone - 1) * 6 - 180 + 3) * Math.PI) / 180;

  const sinLat = Math.sin(latRad);
  const cosLat = Math.cos(latRad);
  const tanLat = Math.tan(latRad);

  const N = WGS84_A / Math.sqrt(1 - WGS84_E2 * sinLat * sinLat);
  const T = tanLat * tanLat;
  const C = WGS84_EP2 * cosLat * cosLat;
  const A = cosLat * (lonRad - lon0);

  const e4 = WGS84_E2 * WGS84_E2;
  const e6 = e4 * WGS84_E2;
  const M =
    WGS84_A *
    ((1 - WGS84_E2 / 4 - (3 * e4) / 64 - (5 * e6) / 256) * latRad -
      ((3 * WGS84_E2) / 8 + (3 * e4) / 32 + (45 * e6) / 1024) * Math.sin(2 * latRad) +
      ((15 * e4) / 256 + (45 * e6) / 1024) * Math.sin(4 * latRad) -
      ((35 * e6) / 3072) * Math.sin(6 * latRad));

  const easting =
    500000.0 +
    UTM_K0 *
      N *
      (A +
        ((1 - T + C) * Math.pow(A, 3)) / 6 +
        ((5 - 18 * T + T * T + 72 * C - 58 * WGS84_EP2) * Math.pow(A, 5)) / 120);

  let northing =
    UTM_K0 *
    (M +
      N *
        tanLat *
        ((A * A) / 2 +
          ((5 - T + 9 * C + 4 * C * C) * Math.pow(A, 4)) / 24 +
          ((61 - 58 * T + T * T + 600 * C - 330 * WGS84_EP2) * Math.pow(A, 6)) / 720));

  if (!northern) northing += 10000000.0;
  return { easting, northing };
}

/** Inverse UTM -> WGS84 (lon, lat) conversion. */
export function utmToLonLat(
  easting: number,
  northing: number,
  zone: number,
  northern: boolean
): [number, number] {
  const x = easting - 500000.0;
  const y = northern ? northing : northing - 10000000.0;
  const e1 = (1 - Math.sqrt(1 - WGS84_E2)) / (1 + Math.sqrt(1 - WGS84_E2));
  const M = y / UTM_K0;
  const mu =
    M /
    (WGS84_A *
      (1 -
        WGS84_E2 / 4 -
        (3 * WGS84_E2 * WGS84_E2) / 64 -
        (5 * Math.pow(WGS84_E2, 3)) / 256));

  const phi1 =
    mu +
    ((3 * e1) / 2 - (27 * Math.pow(e1, 3)) / 32) * Math.sin(2 * mu) +
    ((21 * e1 * e1) / 16 - (55 * Math.pow(e1, 4)) / 32) * Math.sin(4 * mu) +
    ((151 * Math.pow(e1, 3)) / 96) * Math.sin(6 * mu);

  const sin1 = Math.sin(phi1);
  const cos1 = Math.cos(phi1);
  const tan1 = Math.tan(phi1);
  const N1 = WGS84_A / Math.sqrt(1 - WGS84_E2 * sin1 * sin1);
  const T1 = tan1 * tan1;
  const C1 = WGS84_EP2 * cos1 * cos1;
  const R1 = (WGS84_A * (1 - WGS84_E2)) / Math.pow(1 - WGS84_E2 * sin1 * sin1, 1.5);
  const D = x / (N1 * UTM_K0);

  const latRad =
    phi1 -
    ((N1 * tan1) / R1) *
      ((D * D) / 2 -
        ((5 + 3 * T1 + 10 * C1 - 4 * C1 * C1 - 9 * WGS84_EP2) * Math.pow(D, 4)) / 24 +
        ((61 + 90 * T1 + 298 * C1 + 45 * T1 * T1 - 252 * WGS84_EP2 - 3 * C1 * C1) *
          Math.pow(D, 6)) /
          720);

  const lon0 = (((zone - 1) * 6 - 180 + 3) * Math.PI) / 180;
  const lonRad =
    lon0 +
    (D -
      ((1 + 2 * T1 + C1) * Math.pow(D, 3)) / 6 +
      ((5 - 2 * C1 + 28 * T1 - 3 * C1 * C1 + 8 * WGS84_EP2 + 24 * T1 * T1) *
        Math.pow(D, 5)) /
        120) /
      cos1;

  return [(lonRad * 180) / Math.PI, (latRad * 180) / Math.PI];
}

function extractOriginEN(o?: Record<string, number> | null): [number, number] | null {
  if (!o) return null;
  const easting = typeof o.easting_m === "number" ? o.easting_m : o.origin_easting_m;
  const northing = typeof o.northing_m === "number" ? o.northing_m : o.origin_northing_m;
  if (typeof easting !== "number" || typeof northing !== "number") return null;
  return [easting, northing];
}

export function hasGeographicReference(manifest?: GenerationManifest | null): boolean {
  if (!manifest) return false;
  const utm = parseUtmEpsg(manifest.coordinate_reference_system);
  return utm !== null && extractOriginEN(manifest.local_origin) !== null;
}

/** Convert (lon, lat) in EPSG:4326 to Three.js local metric (x, z) matching CoordinateService. */
export function lonLatToLocalXZ(
  lon: number,
  lat: number,
  manifest: GenerationManifest
): [number, number] | null {
  const utm = parseUtmEpsg(manifest.coordinate_reference_system);
  const originEN = extractOriginEN(manifest.local_origin);
  if (!utm || !originEN) {
    return null;
  }
  const { easting, northing } = lonLatToUtm(lon, lat, utm.zone, utm.northern);
  return [easting - originEN[0], -(northing - originEN[1])];
}

/** Convert Three.js local metric (x, z) back to (lon, lat) in EPSG:4326. */
export function localXZToLonLat(
  x: number,
  z: number,
  manifest: GenerationManifest
): [number, number] | null {
  const utm = parseUtmEpsg(manifest.coordinate_reference_system);
  const originEN = extractOriginEN(manifest.local_origin);
  if (!utm || !originEN) {
    return null;
  }
  const easting = originEN[0] + x;
  const northing = originEN[1] - z;
  return utmToLonLat(easting, northing, utm.zone, utm.northern);
}

export function pointInRing2D(px: number, pz: number, ring: [number, number][]): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i][0];
    const zi = ring[i][1];
    const xj = ring[j][0];
    const zj = ring[j][1];
    const intersect = zi > pz !== zj > pz && px < ((xj - xi) * (pz - zi)) / (zj - zi + 1e-12) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

export function pointToSegmentDistSq2D(
  px: number,
  pz: number,
  ax: number,
  az: number,
  bx: number,
  bz: number
): number {
  const dx = bx - ax;
  const dz = bz - az;
  const lenSq = dx * dx + dz * dz;
  if (lenSq < 1e-9) return (px - ax) ** 2 + (pz - az) ** 2;
  const t = Math.max(0, Math.min(1, ((px - ax) * dx + (pz - az) * dz) / lenSq));
  const projX = ax + t * dx;
  const projZ = az + t * dz;
  return (px - projX) ** 2 + (pz - projZ) ** 2;
}
