import { useMemo } from "react";
import { Line } from "@react-three/drei";
import * as THREE from "three";
import type { IndexedFeature } from "../../utils/sceneIndex";
import type { RouteResult } from "../../utils/roadGraph";

interface Props {
  selectedFeature: IndexedFeature | null;
  highlightEnabled: boolean;
  routeResult: RouteResult | null;
  routeBaseY: number;
  gpsXZ: [number, number] | null;
}

/**
 * Renders 3D visual overlays on top of the loaded digital twin:
 * 1. Selected building/feature highlight ring and beacon.
 * 2. Google Maps-style glowing blue A* navigation path sitting on the road surface.
 * 3. Georeferenced browser GPS marker (only when CRS + local origin are valid).
 */
export function SceneOverlays({
  selectedFeature,
  highlightEnabled,
  routeResult,
  routeBaseY,
  gpsXZ,
}: Props) {
  const selectionRingPts = useMemo(() => {
    if (!selectedFeature || !highlightEnabled) return null;
    if (selectedFeature.polygonRingsXZ && selectedFeature.polygonRingsXZ[0]?.length >= 3) {
      const y = routeBaseY + (selectedFeature.heightM ?? 6) + 0.6;
      return selectedFeature.polygonRingsXZ[0].map(([x, z]) => new THREE.Vector3(x, y, z));
    }
    if (selectedFeature.lineCoordsXZ && selectedFeature.lineCoordsXZ.length >= 2) {
      return selectedFeature.lineCoordsXZ.map(([x, z]) => new THREE.Vector3(x, routeBaseY + 0.9, z));
    }
    const [cx, cz] = selectedFeature.centerXZ;
    const r = 6;
    const y = routeBaseY + 2;
    return [
      new THREE.Vector3(cx - r, y, cz - r),
      new THREE.Vector3(cx + r, y, cz - r),
      new THREE.Vector3(cx + r, y, cz + r),
      new THREE.Vector3(cx - r, y, cz + r),
      new THREE.Vector3(cx - r, y, cz - r),
    ];
  }, [selectedFeature, highlightEnabled, routeBaseY]);

  // Build Google Maps-style blue navigation tube + elevated guide line along the A* path
  const routeData = useMemo(() => {
    if (!routeResult?.found || routeResult.pathXZ.length < 2) return null;
    const y = routeBaseY + 0.65;
    const pts = routeResult.pathXZ.map(([x, z]) => new THREE.Vector3(x, y, z));
    const curve = new THREE.CatmullRomCurve3(pts, false, "catmullrom", 0.05);
    const tubeGeo = new THREE.TubeGeometry(curve, Math.max(pts.length * 4, 24), 1.35, 8, false);
    return { pts, tubeGeo };
  }, [routeResult, routeBaseY]);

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

      {/* Google Maps-style Blue A* Navigation Route */}
      {routeData && (
        <>
          {/* Outer royal-blue road ribbon */}
          <mesh geometry={routeData.tubeGeo}>
            <meshStandardMaterial
              color="#1d4ed8"
              emissive="#2563eb"
              emissiveIntensity={0.65}
              roughness={0.3}
            />
          </mesh>
          {/* Bright sky-blue center line for high visibility in First-Person & Orbit */}
          <Line
            points={routeData.pts.map((p) => new THREE.Vector3(p.x, p.y + 0.9, p.z))}
            color="#60a5fa"
            lineWidth={5}
          />
          {/* Start pin (green) and Destination pin (red) */}
          <mesh position={[routeData.pts[0].x, routeBaseY + 3.2, routeData.pts[0].z]}>
            <sphereGeometry args={[2.4, 16, 16]} />
            <meshStandardMaterial color="#22c55e" emissive="#15803d" emissiveIntensity={0.7} />
          </mesh>
          <mesh
            position={[
              routeData.pts[routeData.pts.length - 1].x,
              routeBaseY + 3.2,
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
