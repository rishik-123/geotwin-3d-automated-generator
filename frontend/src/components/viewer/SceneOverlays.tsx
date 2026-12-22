/**
 * 3D viewer overlays for selected building highlights, A* / GraphHopper navigation routes, and aligned GPS markers.
 */
import { useMemo } from "react";
import { Line } from "@react-three/drei";
import * as THREE from "three";
import type { IndexedFeature } from "../../utils/sceneIndex";
import type { RouteResult } from "../../utils/roadGraph";

interface Props {
  sceneObj: THREE.Group | null;
  selectedFeature: IndexedFeature | null;
  highlightEnabled: boolean;
  routeResult: RouteResult | null;
  routeBaseY: number;
  gpsXZ: [number, number] | null;
}

/** Sample ONLY pre-cached terrain* meshes so elevated/legacy road meshes never push the blue route into the sky. */
function sampleTerrainMeshesY(
  x: number,
  z: number,
  terrainMeshes: THREE.Object3D[],
  raycaster: THREE.Raycaster,
  fallbackY: number
): number {
  if (terrainMeshes.length === 0 || !Number.isFinite(x) || !Number.isFinite(z)) return fallbackY;
  raycaster.set(new THREE.Vector3(x, 2000, z), new THREE.Vector3(0, -1, 0));
  raycaster.far = 5000;
  const hits = raycaster.intersectObjects(terrainMeshes, false);
  raycaster.far = Infinity;
  return hits.length > 0 && Number.isFinite(hits[0].point.y) ? hits[0].point.y : fallbackY;
}

/**
 * Renders 3D visual overlays on top of the loaded digital twin:
 * 1. Selected building/feature highlight ring and beacon.
 * 2. Google Maps-style blue A* navigation path hugging the terrain surface (0.35m above ground).
 * 3. Georeferenced browser GPS marker (only when CRS + local origin are valid).
 */
export function SceneOverlays({
  sceneObj,
  selectedFeature,
  highlightEnabled,
  routeResult,
  routeBaseY,
  gpsXZ,
}: Props) {
  // Cache terrain meshes once per sceneObj instead of traversing per waypoint
  const terrainMeshes = useMemo(() => {
    const out: THREE.Object3D[] = [];
    if (!sceneObj) return out;
    sceneObj.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh && (obj.name || "").startsWith("terrain")) {
        out.push(obj);
      }
    });
    return out;
  }, [sceneObj]);

  const selectionRingPts = useMemo(() => {
    if (!selectedFeature || !highlightEnabled) return null;
    const rc = new THREE.Raycaster();
    const gY = sampleTerrainMeshesY(
      selectedFeature.centerXZ[0],
      selectedFeature.centerXZ[1],
      terrainMeshes,
      rc,
      routeBaseY
    );
    if (selectedFeature.polygonRingsXZ && selectedFeature.polygonRingsXZ[0]?.length >= 3) {
      const y = gY + (selectedFeature.heightM ?? 6) + 0.6;
      return selectedFeature.polygonRingsXZ[0]
        .filter(([x, z]) => Number.isFinite(x) && Number.isFinite(z))
        .map(([x, z]) => new THREE.Vector3(x, y, z));
    }
    if (selectedFeature.lineCoordsXZ && selectedFeature.lineCoordsXZ.length >= 2) {
      return selectedFeature.lineCoordsXZ
        .filter(([x, z]) => Number.isFinite(x) && Number.isFinite(z))
        .map(([x, z]) => new THREE.Vector3(x, gY + 0.6, z));
    }
    const [cx, cz] = selectedFeature.centerXZ;
    if (!Number.isFinite(cx) || !Number.isFinite(cz)) return null;
    const r = 6;
    const y = gY + 1.5;
    return [
      new THREE.Vector3(cx - r, y, cz - r),
      new THREE.Vector3(cx + r, y, cz - r),
      new THREE.Vector3(cx + r, y, cz + r),
      new THREE.Vector3(cx - r, y, cz + r),
      new THREE.Vector3(cx - r, y, cz - r),
    ];
  }, [selectedFeature, highlightEnabled, routeBaseY, terrainMeshes]);

  // Keep blue route strictly on terrain + 0.55m (straight polyline, no CatmullRom vertical overshoot)
  const routePts = useMemo(() => {
    if (!routeResult?.found || routeResult.pathXZ.length < 2) return null;
    const rc = new THREE.Raycaster();
    const pts = routeResult.pathXZ
      .filter(([x, z]) => Number.isFinite(x) && Number.isFinite(z))
      .map(([x, z]) => {
        const gy = sampleTerrainMeshesY(x, z, terrainMeshes, rc, routeBaseY);
        return new THREE.Vector3(x, gy + 0.55, z);
      });
    return pts.length >= 2 ? pts : null;
  }, [routeResult, routeBaseY, terrainMeshes]);

  // Build a real 3D TubeGeometry so the blue route is clearly visible in First-Person (never foreshortens to 0px)
  const routeTubeGeo = useMemo(() => {
    if (!routePts || routePts.length < 2) return null;
    const curve = new THREE.CurvePath<THREE.Vector3>();
    for (let i = 0; i < routePts.length - 1; i++) {
      if (routePts[i].distanceToSquared(routePts[i + 1]) > 1e-4) {
        curve.add(new THREE.LineCurve3(routePts[i], routePts[i + 1]));
      }
    }
    if (curve.curves.length === 0) return null;
    return new THREE.TubeGeometry(curve, Math.min(routePts.length * 2, 300), 0.75, 6, false);
  }, [routePts]);

  return (
    <group name="phase6_overlays">
      {/* Selected Feature Highlight */}
      {selectedFeature && highlightEnabled && selectionRingPts && (
        <>
          <Line points={selectionRingPts} color="#22d3ee" lineWidth={3.5} />
          <mesh
            position={[
              selectedFeature.centerXZ[0],
              routeBaseY + (selectedFeature.heightM ?? 8) + 3.5,
              selectedFeature.centerXZ[1],
            ]}
          >
            <octahedronGeometry args={[2.2, 0]} />
            <meshStandardMaterial color="#22d3ee" emissive="#0891b2" emissiveIntensity={0.8} />
          </mesh>
        </>
      )}

      {/* Ground-Hugging Google Maps-style 3D Blue A* Route */}
      {routePts && (
        <>
          {routeTubeGeo && (
            <mesh geometry={routeTubeGeo} renderOrder={5}>
              <meshStandardMaterial
                color="#2563eb"
                emissive="#1d4ed8"
                emissiveIntensity={0.75}
                roughness={0.3}
              />
            </mesh>
          )}
          {/* Bright sky-blue top highlight */}
          <Line
            points={routePts.map((p) => new THREE.Vector3(p.x, p.y + 0.45, p.z))}
            color="#60a5fa"
            lineWidth={4}
          />
          {/* Start pin (green) and Destination pin (red) */}
          <mesh position={[routePts[0].x, routePts[0].y + 2.0, routePts[0].z]}>
            <sphereGeometry args={[1.6, 16, 16]} />
            <meshStandardMaterial color="#22c55e" emissive="#15803d" emissiveIntensity={0.8} />
          </mesh>
          <mesh
            position={[
              routePts[routePts.length - 1].x,
              routePts[routePts.length - 1].y + 2.2,
              routePts[routePts.length - 1].z,
            ]}
          >
            <sphereGeometry args={[2.0, 16, 16]} />
            <meshStandardMaterial color="#ef4444" emissive="#b91c1c" emissiveIntensity={0.8} />
          </mesh>
        </>
      )}

      {/* Aligned GPS Current Location Marker */}
      {gpsXZ && (
        <group position={[gpsXZ[0], routeBaseY + 1.5, gpsXZ[1]]}>
          <mesh>
            <cylinderGeometry args={[1.4, 1.4, 6, 16]} />
            <meshStandardMaterial color="#38bdf8" emissive="#0284c7" emissiveIntensity={0.8} />
          </mesh>
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -1.0, 0]}>
            <ringGeometry args={[3.5, 5.0, 32]} />
            <meshBasicMaterial color="#38bdf8" side={THREE.DoubleSide} />
          </mesh>
        </group>
      )}
    </group>
  );
}
