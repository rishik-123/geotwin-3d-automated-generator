/**
 * Indexes buildings, roads, paths, parks, and water features into local 3D coordinates for search, selection, and routing.
 */
import type {
  GenerationManifest,
  ReconstructionQualityReport,
  UnifiedGeographicDataset,
} from "../types/api";
import {
  localXZToLonLat,
  lonLatToLocalXZ,
  pointInRing2D,
  pointToSegmentDistSq2D,
} from "./geoCoords";

export type IndexedLayer =
  | "building"
  | "road"
  | "path"
  | "park"
  | "water"
  | "poi"
  | "reconstructed";

export interface IndexedFeature {
  id: string;
  name: string;
  category: string;
  layer: IndexedLayer;
  centerXZ: [number, number];
  heightM: number | null;
  levels: number | null;
  heightSource: string | null;
  lonLat: [number, number] | null;
  polygonRingsXZ?: [number, number][][];
  bboxXZ?: [number, number, number, number];
  lineCoordsXZ?: [number, number][];
  sourceDataset: string;
  properties: Record<string, unknown>;
}

function ringCentroid(ring: [number, number][]): [number, number] {
  if (ring.length === 0) return [0, 0];
  let sx = 0;
  let sz = 0;
  for (const [x, z] of ring) {
    sx += x;
    sz += z;
  }
  return [sx / ring.length, sz / ring.length];
}

function ringBBox(ring: [number, number][]): [number, number, number, number] {
  let minX = Infinity;
  let minZ = Infinity;
  let maxX = -Infinity;
  let maxZ = -Infinity;
  for (const [x, z] of ring) {
    if (x < minX) minX = x;
    if (z < minZ) minZ = z;
    if (x > maxX) maxX = x;
    if (z > maxZ) maxZ = z;
  }
  return [minX, minZ, maxX, maxZ];
}

function convertRing(ring: number[][], manifest: GenerationManifest): [number, number][] {
  const out: [number, number][] = [];
  for (const pt of ring) {
    if (pt.length < 2) continue;
    const xz = lonLatToLocalXZ(pt[0], pt[1], manifest);
    if (xz) out.push(xz);
  }
  return out;
}

export function buildFeatureIndex(
  dataset?: UnifiedGeographicDataset | null,
  manifest?: GenerationManifest | null,
  reconReport?: ReconstructionQualityReport | null
): IndexedFeature[] {
  const features: IndexedFeature[] = [];

  if (dataset && manifest) {
    const pushPoly = (
      feat: Record<string, unknown>,
      layer: IndexedLayer,
      defaultCat: string,
      idx: number
    ) => {
      const props = (feat.properties as Record<string, unknown>) || {};
      const geom = feat.geometry as { type?: string; coordinates?: unknown } | undefined;
      if (!geom?.coordinates) return;

      const rawRings: number[][][] =
        geom.type === "Polygon"
          ? [((geom.coordinates as number[][][])[0] ?? [])]
          : geom.type === "MultiPolygon"
          ? [(((geom.coordinates as number[][][][])[0] ?? [])[0] ?? [])]
          : [];
      if (rawRings.length === 0 || rawRings[0].length < 3) return;

      const ringXZ = convertRing(rawRings[0], manifest);
      if (ringXZ.length < 3) return;
      const center = ringCentroid(ringXZ);
      const lonLat = localXZToLonLat(center[0], center[1], manifest);
      const osmId = String(props.osm_id || props.id || `${layer}_${idx}`);
      const name = String(props.name || "").trim() || `${defaultCat} (${osmId})`;
      const prov = props.provenance as { source_provider?: string } | undefined;

      features.push({
        id: osmId,
        name,
        category: String(props.category || props.amenity || defaultCat),
        layer,
        centerXZ: center,
        heightM: typeof props.height_m === "number" ? props.height_m : null,
        levels: typeof props.levels === "number" ? props.levels : null,
        heightSource: typeof props.height_source === "string" ? props.height_source : null,
        lonLat,
        polygonRingsXZ: [ringXZ],
        bboxXZ: ringBBox(ringXZ),
        sourceDataset: prov?.source_provider || "osm_overpass",
        properties: props,
      });
    };

    const bList = (dataset.buildings?.features || []) as Record<string, unknown>[];
    bList.forEach((f, i) => pushPoly(f, "building", "Building", i));

    const rList = (dataset.roads?.features || []) as Record<string, unknown>[];
    rList.forEach((feat, i) => {
      const props = (feat.properties as Record<string, unknown>) || {};
      const geom = feat.geometry as { type?: string; coordinates?: unknown } | undefined;
      if (!geom?.coordinates) return;
      const rawLine =
        geom.type === "LineString"
          ? (geom.coordinates as number[][])
          : geom.type === "MultiLineString"
          ? ((geom.coordinates as number[][][])[0] ?? [])
          : [];
      const lineXZ = convertRing(rawLine, manifest);
      if (lineXZ.length < 2) return;
      const mid = lineXZ[Math.floor(lineXZ.length / 2)];
      const lonLat = localXZToLonLat(mid[0], mid[1], manifest);
      const isPath = Boolean(props.is_pedestrian);
      const osmId = String(props.osm_id || props.id || `road_${i}`);
      const hw = String(props.highway || props.category || (isPath ? "footway" : "road"));
      const name = String(props.name || "").trim() || `${hw} (${osmId})`;
      features.push({
        id: osmId,
        name,
        category: hw,
        layer: isPath ? "path" : "road",
        centerXZ: mid,
        heightM: null,
        levels: null,
        heightSource: null,
        lonLat,
        lineCoordsXZ: lineXZ,
        sourceDataset: "osm_overpass",
        properties: props,
      });
    });

    const oList = (dataset.open_spaces?.features || []) as Record<string, unknown>[];
    oList.forEach((f, i) => {
      const props = (f.properties as Record<string, unknown>) || {};
      const fl = String(props.feature_layer || "");
      if (fl === "water") pushPoly(f, "water", "Water", i);
      else if (fl === "park") pushPoly(f, "park", "Park", i);
    });

    const pList = (dataset.pois?.features || []) as Record<string, unknown>[];
    pList.forEach((feat, i) => {
      const props = (feat.properties as Record<string, unknown>) || {};
      if (props.feature_layer !== "poi") return;
      const geom = feat.geometry as { type?: string; coordinates?: number[] } | undefined;
      if (geom?.type !== "Point" || !geom.coordinates || geom.coordinates.length < 2) return;
      const xz = lonLatToLocalXZ(geom.coordinates[0], geom.coordinates[1], manifest);
      if (!xz) return;
      const osmId = String(props.osm_id || `poi_${i}`);
      features.push({
        id: osmId,
        name: String(props.name || `POI (${osmId})`),
        category: String(props.category || "poi"),
        layer: "poi",
        centerXZ: xz,
        heightM: null,
        levels: null,
        heightSource: null,
        lonLat: [geom.coordinates[0], geom.coordinates[1]],
        sourceDataset: "osm_overpass",
        properties: props,
      });
    });
  } else if (reconReport) {
    features.push({
      id: "reconstructed_surface",
      name: reconReport.input_files.join(", ") || "Reconstructed 3D Surface",
      category: `${reconReport.mode} (${reconReport.surface_method})`,
      layer: "reconstructed",
      centerXZ: [0, 0],
      heightM: null,
      levels: null,
      heightSource: null,
      lonLat: null,
      sourceDataset: reconReport.mode === "lidar" ? "LiDAR / Point Cloud" : "COLMAP Photogrammetry",
      properties: {
        imported_point_count: reconReport.imported_point_count,
        reconstructed_vertex_count: reconReport.reconstructed_vertex_count,
        reconstructed_face_count: reconReport.reconstructed_face_count,
        crs: reconReport.crs || "Unreferenced",
        alignment_status: reconReport.alignment_status,
      },
    });
  }

  return features;
}

export function findFeatureAtPoint(
  index: IndexedFeature[],
  x: number,
  z: number
): IndexedFeature | null {
  // 1. Exact building polygon hit
  for (const f of index) {
    if (f.layer !== "building" || !f.polygonRingsXZ || !f.bboxXZ) continue;
    const [minX, minZ, maxX, maxZ] = f.bboxXZ;
    if (x < minX - 1 || x > maxX + 1 || z < minZ - 1 || z > maxZ + 1) continue;
    if (pointInRing2D(x, z, f.polygonRingsXZ[0])) {
      return f;
    }
  }
  // 2. Park / water polygon hit
  for (const f of index) {
    if ((f.layer !== "park" && f.layer !== "water") || !f.polygonRingsXZ || !f.bboxXZ) continue;
    const [minX, minZ, maxX, maxZ] = f.bboxXZ;
    if (x < minX || x > maxX || z < minZ || z > maxZ) continue;
    if (pointInRing2D(x, z, f.polygonRingsXZ[0])) {
      return f;
    }
  }
  // 3. Nearest road/path within 6m
  let bestRoad: IndexedFeature | null = null;
  let bestDistSq = 36.0;
  for (const f of index) {
    if ((f.layer !== "road" && f.layer !== "path") || !f.lineCoordsXZ) continue;
    for (let i = 0; i < f.lineCoordsXZ.length - 1; i++) {
      const [ax, az] = f.lineCoordsXZ[i];
      const [bx, bz] = f.lineCoordsXZ[i + 1];
      const dSq = pointToSegmentDistSq2D(x, z, ax, az, bx, bz);
      if (dSq < bestDistSq) {
        bestDistSq = dSq;
        bestRoad = f;
      }
    }
  }
  if (bestRoad) return bestRoad;

  // 4. Fallback to reconstructed mesh entry if present
  return index.find((f) => f.layer === "reconstructed") ?? null;
}

export function searchFeatures(index: IndexedFeature[], query: string, limit = 20): IndexedFeature[] {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  const scored: { feat: IndexedFeature; score: number }[] = [];
  for (const f of index) {
    const nameL = f.name.toLowerCase();
    const idL = f.id.toLowerCase();
    const catL = f.category.toLowerCase();
    const layerL = f.layer.toLowerCase();
    if (nameL === q) scored.push({ feat: f, score: 100 });
    else if (nameL.startsWith(q)) scored.push({ feat: f, score: 80 });
    else if (nameL.includes(q)) scored.push({ feat: f, score: 60 });
    else if (idL.includes(q) || catL.includes(q) || layerL.includes(q)) {
      scored.push({ feat: f, score: 40 });
    }
  }
  scored.sort((a, b) => b.score - a.score);
  return scored.slice(0, limit).map((s) => s.feat);
}
