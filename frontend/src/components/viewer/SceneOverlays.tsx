import { useMemo } from "react";
import { Line } from "@react-three/drei";
import * as THREE from "three";
import type { IndexedFeature } from "../../utils/sceneIndex";
import type { RouteResult } from "../../utils/roadGraph";

interface Props {
  selectedFeature: IndexedFeature | null;
  highlightEnabled: boolean;
  routeResult: RouteResult | null;
  gpsXZ: [number, number] | null;
}

export function SceneOverlays({
  selectedFeature,
  highlightEnabled,
  routeResult,
  gpsXZ,
}: Props) {
  const selectionRingPts = useMemo(() => {
    if (!selectedFeature || !highlightEnabled) return null;
    if (selectedFeature.polygonRingsXZ && selectedFeature.polygonRingsXZ[0]?.length >= 3) {
      const y = (selectedFeature.heightM ?? 6) + 0.6;
      return selectedFeature.polygonRingsXZ[0].map(([x, z]) => new THREE.Vector3(x, y, z));
    }
    if (selectedFeature.lineCoordsXZ && selectedFeature.lineCoordsXZ.length >= 2) {
      return selectedFeature.lineCoordsXZ.map(([x, z]) => new THREE.Vector3(x, 1.2, z));
    }
    const [cx, cz] = selectedFeature.centerXZ;
    const r = 6;
    return [
      new THREE.Vector3(cx - r, 2, cz - r),
      new THREE.Vector3(cx + r, 2, cz - r),
      new THREE.Vector3(cx + r, 2, cz + r),
      new THREE.Vector3(cx - r, 2, cz + r),
      new THREE.Vector3(cx - r, 2, cz - r),
    ];
  }, [selectedFeature, highlightEnabled]);

  const routePts = useMemo(() => {
    if (!routeResult?.found || routeResult.pathXZ.length < 2) return null;
    return routeResult.pathXZ.map(([x, z]) => new THREE.Vector3(x, 1.6, z));
  }, [routeResult]);

  return (
    <group name="phase6_overlays">
      {/* Selected Feature Highlight */}
      {selectedFeature && highlightEnabled && selectionRingPts && (
        <>
          <Line points={selectionRingPts} color="#22d3ee" lineWidth={3.5} />
          <mesh position={[selectedFeature.centerXZ[0], (selectedFeature.heightM ?? 8) + 3.5, selectedFeature.centerXZ[1]]}>
            <octahedronGeometry args={[2.2, 0]} />
            <meshStandardMaterial color="#22d3ee" emissive="#0891b2" emissiveIntensity={0.8} />
          </mesh>
        </>
      )}

      {/* Calculated Route Ribbon */}
      {routePts && (
        <>
          <Line points={routePts} color="#f59e0b" lineWidth={4.5} />
          <mesh position={[routePts[0].x, 3.0, routePts[0].z]}>
            <sphereGeometry args={[2.2, 16, 16]} />
            <meshStandardMaterial color="#22c55e" emissive="#15803d" emissiveIntensity={0.6} />
          </mesh>
          <mesh position={[routePts[routePts.length - 1].x, 3.0, routePts[routePts.length - 1].z]}>
            <sphereGeometry args={[2.2, 16, 16]} />
            <meshStandardMaterial color="#ef4444" emissive="#b91c1c" emissiveIntensity={0.6} />
          </mesh>
        </>
      )}

      {/* Aligned GPS Current Location Marker */}
      {gpsXZ && (
        <group position={[gpsXZ[0], 1.5, gpsXZ[1]]}>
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
