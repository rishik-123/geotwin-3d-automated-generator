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

/** Sample ONLY terrain* meshes so elevated/legacy road meshes never push the blue route into the sky. */
function sampleTerrainOnlyY(
  x: number,
  z: number,
  sceneObj: THREE.Group | null,
  raycaster: THREE.Raycaster,
  fallbackY: number
): number {
  if (!sceneObj) return fallbackY;
  const terrainMeshes: THREE.Object3D[] = [];
  sceneObj.traverse((obj) => {
    if ((obj as THREE.Mesh).isMesh && (obj.name || "").startsWith("terrain")) {
      terrainMeshes.push(obj);
    }
  });
  if (terrainMeshes.length === 0) return fallbackY;
  raycaster.set(new THREE.Vector3(x, 2000, z), new THREE.Vector3(0, -1, 0));
  raycaster.far = 5000;
  const hits = raycaster.intersectObjects(terrainMeshes, false);
  raycaster.far = Infinity;
  return hits.length > 0 ? hits[0].point.y : fallbackY;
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
  const selectionRingPts = useMemo(() => {
    if (!selectedFeature || !highlightEnabled) return null;
    const rc = new THREE.Raycaster();
    const gY = sampleTerrainOnlyY(
      selectedFeature.centerXZ[0],
      selectedFeature.centerXZ[1],
      sceneObj,
      rc,
      routeBaseY
    );
    if (selectedFeature.polygonRingsXZ && selectedFeature.polygonRingsXZ[0]?.length >= 3) {
      const y = gY + (selectedFeature.heightM ?? 6) + 0.6;
      return selectedFeature.polygonRingsXZ[0].map(([x, z]) => new THREE.Vector3(x, y, z));
    }
    if (selectedFeature.lineCoordsXZ && selectedFeature.lineCoordsXZ.length >= 2) {
      return selectedFeature.lineCoordsXZ.map(([x, z]) => new THREE.Vector3(x, gY + 0.6, z));
    }
    const [cx, cz] = selectedFeature.centerXZ;
    const r = 6;
    const y = gY + 1.5;
    return [
      new THREE.Vector3(cx - r, y, cz - r),
      new THREE.Vector3(cx + r, y, cz - r),
      new THREE.Vector3(cx + r, y, cz + r),
      new THREE.Vector3(cx - r, y, cz + r),
      new THREE.Vector3(cx - r, y, cz - r),
    ];
  }, [selectedFeature, highlightEnabled, routeBaseY, sceneObj]);

  // Keep blue route strictly on terrain + 0.35m (straight polyline, no CatmullRom vertical overshoot)
  const routePts = useMemo(() => {
    if (!routeResult?.found || routeResult.pathXZ.length < 2) return null;
    const rc = new THREE.Raycaster();
    return routeResult.pathXZ.map(([x, z]) => {
      const gy = sampleTerrainOnlyY(x, z, sceneObj, rc, routeBaseY);
      return new THREE.Vector3(x, gy + 0.35, z);
    });
  }, [routeResult, routeBaseY, sceneObj]);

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

      {/* Ground-Hugging Google Maps-style Blue A* Route */}
      {routePts && (
        <>
          {/* Outer royal-blue line */}
          <Line points={routePts} color="#1d4ed8" lineWidth={8} />
          {/* Bright sky-blue inner core */}
          <Line
            points={routePts.map((p) => new THREE.Vector3(p.x, p.y + 0.08, p.z))}
            color="#60a5fa"
            lineWidth={3.5}
          />
          {/* Start pin (green) and Destination pin (red) */}
          <mesh position={[routePts[0].x, routePts[0].y + 1.8, routePts[0].z]}>
            <sphereGeometry args={[1.6, 16, 16]} />
            <meshStandardMaterial color="#22c55e" emissive="#15803d" emissiveIntensity={0.7} />
          </mesh>
          <mesh
            position={[
              routePts[routePts.length - 1].x,
              routePts[routePts.length - 1].y + 1.8,
              routePts[routePts.length - 1].z,
            ]}
          >
            <sphereGeometry args={[1.8, 16, 16]} />
            <meshStandardMaterial color="#ef4444" emissive="#b91c1c" emissiveIntensity={0.7} />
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
