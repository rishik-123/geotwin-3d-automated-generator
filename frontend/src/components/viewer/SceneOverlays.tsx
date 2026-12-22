import { useMemo } from "react";
import { Line } from "@react-three/drei";
import * as THREE from "three";
import type { IndexedFeature } from "../../utils/sceneIndex";
import type { RouteResult } from "../../utils/roadGraph";
import { sampleWalkableGroundY } from "./FirstPersonController";

interface Props {
  sceneObj: THREE.Group | null;
  selectedFeature: IndexedFeature | null;
  highlightEnabled: boolean;
  routeResult: RouteResult | null;
  routeBaseY: number;
  gpsXZ: [number, number] | null;
}

/**
 * Renders 3D visual overlays on top of the loaded digital twin:
 * 1. Selected building/feature highlight ring and beacon.
 * 2. Google Maps-style glowing blue navigation path draped directly on the terrain/road surface.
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
    const gY = sampleWalkableGroundY(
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
      return selectedFeature.lineCoordsXZ.map(([x, z]) => new THREE.Vector3(x, gY + 1.0, z));
    }
    const [cx, cz] = selectedFeature.centerXZ;
    const r = 6;
    const y = gY + 2;
    return [
      new THREE.Vector3(cx - r, y, cz - r),
      new THREE.Vector3(cx + r, y, cz - r),
      new THREE.Vector3(cx + r, y, cz + r),
      new THREE.Vector3(cx - r, y, cz + r),
      new THREE.Vector3(cx - r, y, cz - r),
    ];
  }, [selectedFeature, highlightEnabled, routeBaseY, sceneObj]);

  // Drape every waypoint onto the actual terrain/road surface so the blue line is NEVER buried under slopes
  const routeData = useMemo(() => {
    if (!routeResult?.found || routeResult.pathXZ.length < 2) return null;
    const rc = new THREE.Raycaster();
    const pts = routeResult.pathXZ.map(([x, z]) => {
      const gy = sampleWalkableGroundY(x, z, sceneObj, rc, routeBaseY);
      return new THREE.Vector3(x, gy + 0.9, z);
    });
    const curve = new THREE.CatmullRomCurve3(pts, false, "catmullrom", 0.05);
    const tubeGeo = new THREE.TubeGeometry(curve, Math.max(pts.length * 4, 24), 1.35, 8, false);
    return { pts, tubeGeo };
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

      {/* Google Maps-style Blue Navigation Route */}
      {routeData && (
        <>
          <mesh geometry={routeData.tubeGeo}>
            <meshStandardMaterial
              color="#1d4ed8"
              emissive="#2563eb"
              emissiveIntensity={0.75}
              roughness={0.25}
            />
          </mesh>
          <Line
            points={routeData.pts.map((p) => new THREE.Vector3(p.x, p.y + 0.8, p.z))}
            color="#60a5fa"
            lineWidth={5}
          />
          <mesh position={[routeData.pts[0].x, routeData.pts[0].y + 2.5, routeData.pts[0].z]}>
            <sphereGeometry args={[2.4, 16, 16]} />
            <meshStandardMaterial color="#22c55e" emissive="#15803d" emissiveIntensity={0.7} />
          </mesh>
          <mesh
            position={[
              routeData.pts[routeData.pts.length - 1].x,
              routeData.pts[routeData.pts.length - 1].y + 2.5,
              routeData.pts[routeData.pts.length - 1].z,
            ]}
          >
            <sphereGeometry args={[2.6, 16, 16]} />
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
