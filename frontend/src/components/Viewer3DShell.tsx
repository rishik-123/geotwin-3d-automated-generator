import { useEffect, useMemo, useRef, useState } from "react";
import { Canvas } from "@react-three/fiber";
import { GizmoHelper, GizmoViewport, Html, OrbitControls } from "@react-three/drei";
import { AlertTriangle, Box, Compass, Eye, EyeOff, Loader2, Minus, Plus, RotateCcw, Tag } from "lucide-react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import { resolveApiUrl } from "../api/client";
import type { GenerationManifest, SceneLabel } from "../types/api";

interface Props {
  modelUrl?: string | null;
  projectName?: string | null;
  manifest?: GenerationManifest | null;
  jobStatus?: string | null;
}

interface LayerVisibility {
  buildings: boolean;
  roads: boolean;
  terrain: boolean;
  environment: boolean;
  labels: boolean;
}

function applyLayerVisibility(root: THREE.Object3D, visibility: LayerVisibility) {
  root.traverse((obj) => {
    const name = obj.name || "";
    if (name.startsWith("building_")) {
      obj.visible = visibility.buildings;
    } else if (name.startsWith("road_") || name.startsWith("path_")) {
      obj.visible = visibility.roads;
    } else if (name.startsWith("terrain")) {
      obj.visible = visibility.terrain;
    } else if (name.startsWith("water_") || name.startsWith("park_")) {
      obj.visible = visibility.environment;
    }
  });
}

function labelBadgeClasses(category: string): string {
  switch (category) {
    case "religious":
      return "border-emerald-400/50 bg-slate-900/90 text-emerald-300";
    case "hospital":
      return "border-rose-400/50 bg-slate-900/90 text-rose-300";
    case "park":
      return "border-lime-400/50 bg-slate-900/90 text-lime-300";
    case "heritage":
      return "border-amber-400/50 bg-slate-900/90 text-amber-200";
    default:
      return "border-slate-700/80 bg-slate-900/90 text-slate-100";
  }
}

const PRIORITY_CATEGORIES = new Set(["religious", "hospital", "park", "heritage"]);

export function Viewer3DShell({ modelUrl, projectName, manifest, jobStatus }: Props) {
  const [sceneObj, setSceneObj] = useState<THREE.Group | null>(null);
  const [loadingPct, setLoadingPct] = useState<number | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [defaultCamPos, setDefaultCamPos] = useState<[number, number, number]>([180, 130, 200]);
  const [defaultTarget, setDefaultTarget] = useState<[number, number, number]>([0, 0, 0]);
  const [maxDist, setMaxDist] = useState<number>(4000);
  const controlsRef = useRef<OrbitControlsImpl | null>(null);

  const [visibility, setVisibility] = useState<LayerVisibility>({
    buildings: true,
    roads: true,
    terrain: true,
    environment: true,
    labels: true,
  });

  useEffect(() => {
    setSceneObj(null);
    setLoadError(null);
    if (!modelUrl) {
      setLoadingPct(null);
      return;
    }

    let cancelled = false;
    const loader = new GLTFLoader();
    setLoadingPct(0);

    loader.load(
      resolveApiUrl(modelUrl),
      (gltf) => {
        if (cancelled) return;
        applyLayerVisibility(gltf.scene, visibility);
        setSceneObj(gltf.scene);

        // Auto-frame aerial view directly over the actual 3D buildings (falling back to full scene)
        const bBox = new THREE.Box3();
        gltf.scene.traverse((obj) => {
          if ((obj as THREE.Mesh).isMesh && (obj.name || "").startsWith("building_")) {
            bBox.expandByObject(obj);
          }
        });
        const targetBox = !bBox.isEmpty() ? bBox : new THREE.Box3().setFromObject(gltf.scene);

        if (!targetBox.isEmpty()) {
          const size = new THREE.Vector3();
          const center = new THREE.Vector3();
          targetBox.getSize(size);
          targetBox.getCenter(center);

          const span = Math.max(size.x, size.z, 150);
          // True aerial 50-degree overview directly over the building cluster
          const aerialDist = Math.min(Math.max(span * 0.42, 180), 650);
          const aerialHeight = Math.min(Math.max(span * 0.48, 200), 700);
          const camPos: [number, number, number] = [
            center.x,
            aerialHeight,
            center.z + aerialDist,
          ];
          const tgt: [number, number, number] = [center.x, 0, center.z];
          setDefaultCamPos(camPos);
          setDefaultTarget(tgt);
          setMaxDist(Math.max(span * 1.6, 4000));
        }
        setLoadingPct(null);
      },
      (progress) => {
        if (cancelled) return;
        if (progress.total > 0) {
          setLoadingPct(Math.round((progress.loaded / progress.total) * 100));
        }
      },
      (err) => {
        if (cancelled) return;
        setLoadingPct(null);
        setLoadError(err instanceof Error ? err.message : "Failed to load generated GLB model.");
      }
    );

    return () => {
      cancelled = true;
    };
  }, [modelUrl]);

  useEffect(() => {
    if (sceneObj) {
      applyLayerVisibility(sceneObj, visibility);
    }
  }, [sceneObj, visibility]);

  // Apply aerial camera framing whenever sceneObj or computed defaultCamPos changes
  useEffect(() => {
    if (sceneObj && controlsRef.current) {
      controlsRef.current.object.position.set(...defaultCamPos);
      controlsRef.current.target.set(...defaultTarget);
      controlsRef.current.update();
    }
  }, [sceneObj, defaultCamPos, defaultTarget]);

  const toggleLayer = (key: keyof LayerVisibility) => {
    setVisibility((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const handleZoom = (factor: number) => {
    const ctrl = controlsRef.current;
    if (!ctrl) return;
    const cam = ctrl.object;
    const dir = new THREE.Vector3().subVectors(cam.position, ctrl.target);
    dir.multiplyScalar(factor);
    cam.position.copy(ctrl.target).add(dir);
    ctrl.update();
  };

  const handleResetCamera = () => {
    const ctrl = controlsRef.current;
    if (!ctrl) return;
    ctrl.object.position.set(...defaultCamPos);
    ctrl.target.set(...defaultTarget);
    ctrl.update();
  };

  // Prioritize landmarks, stadiums, hospitals, religious places, parks, then named buildings (up to 65 readable screen-space pills)
  const labels: SceneLabel[] = useMemo(() => {
    const raw = manifest?.labels ?? [];
    const isPriority = (l: SceneLabel) =>
      PRIORITY_CATEGORIES.has(l.category) ||
      /stadium|hospital|station|masjid|temple|church|college|school|garden|park/i.test(l.text);
    const prioritized = raw.filter(isPriority);
    const others = raw.filter((l) => !isPriority(l));
    return [...prioritized, ...others].slice(0, 65);
  }, [manifest?.labels]);

  return (
    <div className="space-y-4">
      {/* Layer & Label Visibility Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/60 px-4 py-3 text-xs">
        <div className="flex items-center gap-2 text-slate-300 font-medium">
          <Box className="h-4 w-4 text-cyan-400" />
          <span>{projectName ? `3D Scene — ${projectName}` : "3D Digital Twin Viewer"}</span>
          {jobStatus && (
            <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] uppercase text-cyan-300">
              {jobStatus}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {(
            [
              ["buildings", "Buildings"],
              ["roads", "Roads & Paths"],
              ["terrain", "Terrain"],
              ["environment", "Water & Parks"],
            ] as const
          ).map(([key, label]) => {
            const active = visibility[key];
            return (
              <button
                key={key}
                type="button"
                onClick={() => toggleLayer(key)}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                  active
                    ? "border-cyan-500/40 bg-cyan-500/15 text-cyan-200"
                    : "border-slate-700 bg-slate-900 text-slate-500"
                }`}
              >
                {active ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
                {label}
              </button>
            );
          })}

          <button
            type="button"
            onClick={() => toggleLayer("labels")}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
              visibility.labels
                ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-200"
                : "border-slate-700 bg-slate-900 text-slate-500"
            }`}
          >
            <Tag className="h-3.5 w-3.5" />
            Labels ({labels.length})
          </button>
        </div>
      </div>

      {/* Daylight 3D Canvas (dpr capped & shadow maps disabled for smooth 60 FPS on large localities) */}
      <div className="relative h-[540px] w-full overflow-hidden rounded-xl border border-slate-800 bg-sky-200">
        <Canvas
          dpr={[1, 1.5]}
          gl={{ antialias: true, powerPreference: "high-performance" }}
          camera={{ position: [180, 130, 200], fov: 45, near: 1.0, far: 25000 }}
        >
          <color attach="background" args={["#cfe2f3"]} />
          <fog attach="fog" args={["#cfe2f3", 2500, 14000]} />

          <ambientLight intensity={0.75} />
          <hemisphereLight args={["#e0f2fe", "#78716c", 0.6]} />
          <directionalLight position={[220, 320, 180]} intensity={1.15} />

          {/* Extended horizon ground apron */}
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.35, 0]}>
            <planeGeometry args={[20000, 20000]} />
            <meshStandardMaterial color="#877862" roughness={0.98} />
          </mesh>

          {sceneObj ? (
            <primitive object={sceneObj} />
          ) : (
            <mesh position={[0, 0.25, 0]}>
              <boxGeometry args={[2, 0.5, 2]} />
              <meshStandardMaterial color="#06b6d4" />
            </mesh>
          )}

          {/* Floating 3D Locality Labels (crisp screen-space pills) */}
          {sceneObj &&
            visibility.labels &&
            labels.map((lbl, idx) => (
              <Html
                key={`${lbl.text}-${idx}`}
                position={lbl.position}
                center
                zIndexRange={[10, 0]}
              >
                <div
                  className={`pointer-events-none whitespace-nowrap rounded-md border px-2 py-0.5 text-[11px] font-semibold shadow-md backdrop-blur-sm ${labelBadgeClasses(
                    lbl.category
                  )}`}
                >
                  {lbl.text}
                </div>
              </Html>
            ))}

          <OrbitControls
            ref={controlsRef}
            makeDefault
            enableDamping
            dampingFactor={0.12}
            rotateSpeed={0.45}
            panSpeed={0.55}
            zoomSpeed={0.65}
            screenSpacePanning={false}
            minDistance={25}
            maxDistance={maxDist}
            maxPolarAngle={Math.PI / 2 - 0.05}
          />

          <GizmoHelper alignment="bottom-left" margin={[56, 56]}>
            <GizmoViewport axisColors={["#ef4444", "#22c55e", "#3b82f6"]} labelColor="white" />
          </GizmoHelper>
        </Canvas>

        {/* Bottom-Right Navigation HUD */}
        <div className="absolute bottom-4 right-4 flex flex-col gap-1.5">
          <button
            type="button"
            title="Reset View"
            onClick={handleResetCamera}
            className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-700 bg-slate-900/90 text-rose-400 shadow hover:bg-slate-800"
          >
            <Compass className="h-4 w-4" />
          </button>
          <button
            type="button"
            title="Zoom In"
            onClick={() => handleZoom(0.8)}
            className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-700 bg-slate-900/90 text-slate-100 shadow hover:bg-slate-800"
          >
            <Plus className="h-4 w-4" />
          </button>
          <button
            type="button"
            title="Zoom Out"
            onClick={() => handleZoom(1.25)}
            className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-700 bg-slate-900/90 text-slate-100 shadow hover:bg-slate-800"
          >
            <Minus className="h-4 w-4" />
          </button>
          <button
            type="button"
            title="Reset Camera"
            onClick={handleResetCamera}
            className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-700 bg-slate-900/90 text-slate-100 shadow hover:bg-slate-800"
          >
            <RotateCcw className="h-4 w-4" />
          </button>
        </div>

        {/* Status / Loading / Error Overlays */}
        {loadingPct !== null && (
          <div className="absolute inset-0 flex items-center justify-center bg-slate-950/60 backdrop-blur-sm">
            <div className="flex items-center gap-2.5 rounded-lg border border-slate-700 bg-slate-900 px-4 py-3 text-sm text-cyan-200">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Loading GLB Model ({loadingPct}%)...</span>
            </div>
          </div>
        )}

        {loadError && (
          <div className="absolute left-4 right-16 bottom-4 flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-950/90 px-4 py-3 text-xs text-rose-200">
            <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
            <span>Model load error: {loadError}</span>
          </div>
        )}

        {!modelUrl && !loadError && (
          <div className="pointer-events-none absolute left-4 top-4 rounded-lg border border-slate-800 bg-slate-900/90 px-3.5 py-2.5 backdrop-blur">
            <p className="text-xs font-semibold text-slate-200">3D Viewer Shell Ready</p>
            <p className="mt-0.5 text-[11px] text-slate-400">
              Acquire a locality in Mode B or upload resources in Mode A to load the textured GLB model.
            </p>
          </div>
        )}
      </div>

      {/* Generation Manifest Statistics */}
      {manifest && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6 text-xs">
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
            <span className="text-slate-400">Buildings</span>
            <p className="mt-1 text-base font-semibold text-slate-100">{manifest.building_count}</p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
            <span className="text-slate-400">Roads & Paths</span>
            <p className="mt-1 text-base font-semibold text-slate-100">
              {manifest.road_count} / {manifest.path_count}
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
            <span className="text-slate-400">Parks & Trees</span>
            <p className="mt-1 text-base font-semibold text-emerald-300">
              {manifest.park_count} / {manifest.tree_count}
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
            <span className="text-slate-400">Terrain</span>
            <p className="mt-1 text-xs font-medium text-slate-200">
              {manifest.terrain_info.terrain_derived
                ? `${manifest.terrain_info.source_name}`
                : "Flat-Ground Fallback"}
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
            <span className="text-slate-400">GLB Size / Meshes</span>
            <p className="mt-1 text-sm font-semibold text-cyan-300">
              {(manifest.export_file_size_bytes / 1024).toFixed(1)} KB ({manifest.generated_mesh_count})
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
            <span className="text-slate-400">Projected CRS</span>
            <p className="mt-1 text-sm font-semibold text-emerald-300">{manifest.coordinate_reference_system}</p>
          </div>
        </div>
      )}
    </div>
  );
}
