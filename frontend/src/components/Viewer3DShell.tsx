/**
 * Interactive Phase 3/6 3D Digital Twin Viewer built with React Three Fiber.
 * Supports GLB loading, Orbit & First-Person camera modes, object selection, feature search, routing, and GPS.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Canvas, type ThreeEvent, useFrame, useThree } from "@react-three/fiber";
import { GizmoHelper, GizmoViewport, Html, OrbitControls, Sky } from "@react-three/drei";
import {
  AlertTriangle,
  Box,
  Compass,
  Eye,
  EyeOff,
  Footprints,
  Loader2,
  LocateFixed,
  Maximize2,
  Minimize2,
  Minus,
  Navigation,
  Plus,
  RotateCcw,
  Route as RouteIcon,
  Search,
  SlidersHorizontal,
  Tag,
  X,
} from "lucide-react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import { apiClient, resolveApiUrl } from "../api/client";
import type {
  GenerationManifest,
  ReconstructionQualityReport,
  SceneLabel,
  UnifiedGeographicDataset,
} from "../types/api";
import { hasGeographicReference, localXZToLonLat, lonLatToLocalXZ } from "../utils/geoCoords";
import { formatBytes } from "../utils/formatters";
import { buildRoadGraph, findShortestRoute, type RouteResult } from "../utils/roadGraph";
import { buildFeatureIndex, findFeatureAtPoint, searchFeatures, type IndexedFeature } from "../utils/sceneIndex";
import { FirstPersonController } from "./viewer/FirstPersonController";
import { SceneOverlays } from "./viewer/SceneOverlays";

interface Props {
  modelUrl?: string | null;
  projectName?: string | null;
  jobId?: string | null;
  manifest?: GenerationManifest | null;
  dataset?: UnifiedGeographicDataset | null;
  reconstructionReport?: ReconstructionQualityReport | null;
  jobStatus?: string | null;
  initialCameraMode?: "orbit" | "first_person";
  fullPage?: boolean;
}

export interface LayerVisibility {
  buildings: boolean;
  roads: boolean;
  paths: boolean;
  terrain: boolean;
  water: boolean;
  parks: boolean;
  reconstructed: boolean;
  labels: boolean;
}

const DEFAULT_LAYERS: LayerVisibility = {
  buildings: true,
  roads: true,
  paths: true,
  terrain: true,
  water: true,
  parks: true,
  reconstructed: true,
  labels: true,
};

function applyLayerAndDisplaySettings(
  root: THREE.Object3D,
  visibility: LayerVisibility,
  wireframeBuildings: boolean
) {
  root.traverse((obj) => {
    const name = obj.name || "";
    if (name.startsWith("building_")) {
      obj.visible = visibility.buildings;
      if ((obj as THREE.Mesh).isMesh) {
        const mat = (obj as THREE.Mesh).material;
        const mats = Array.isArray(mat) ? mat : [mat];
        mats.forEach((m) => {
          if (m && "wireframe" in m) {
            (m as THREE.MeshStandardMaterial).wireframe = wireframeBuildings;
          }
        });
      }
    } else if (name.startsWith("road_")) {
      obj.visible = visibility.roads;
    } else if (name.startsWith("path_")) {
      obj.visible = visibility.paths;
    } else if (name.startsWith("terrain")) {
      obj.visible = visibility.terrain;
    } else if (name.startsWith("water_")) {
      obj.visible = visibility.water;
    } else if (name.startsWith("park_")) {
      obj.visible = visibility.parks;
    } else if (name.startsWith("reconstructed_")) {
      obj.visible = visibility.reconstructed;
    }
  });
}

function disposeObject3D(root: THREE.Object3D | null) {
  if (!root) return;
  root.traverse((obj) => {
    const mesh = obj as THREE.Mesh;
    if (mesh.geometry) mesh.geometry.dispose();
    if (mesh.material) {
      const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      mats.forEach((m) => m?.dispose());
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

const PRIORITY_CATEGORIES = new Set(["religious", "hospital", "park", "heritage", "stadium"]);

function CameraFlyHelper({
  flyTo,
  controlsRef,
  cameraXZRef,
  onDone,
}: {
  flyTo: { pos: THREE.Vector3; target: THREE.Vector3 } | null;
  controlsRef: React.MutableRefObject<OrbitControlsImpl | null>;
  cameraXZRef: React.MutableRefObject<[number, number]>;
  onDone: () => void;
}) {
  const { camera } = useThree();
  useFrame(() => {
    cameraXZRef.current = [camera.position.x, camera.position.z];
    if (!flyTo || !controlsRef.current) return;
    camera.position.lerp(flyTo.pos, 0.14);
    controlsRef.current.target.lerp(flyTo.target, 0.14);
    controlsRef.current.update();
    if (camera.position.distanceTo(flyTo.pos) < 1.2) {
      camera.position.copy(flyTo.pos);
      controlsRef.current.target.copy(flyTo.target);
      controlsRef.current.update();
      onDone();
    }
  });
  return null;
}

export function Viewer3DShell({
  modelUrl,
  projectName,
  jobId,
  manifest,
  dataset,
  reconstructionReport,
  jobStatus,
  initialCameraMode = "orbit",
  fullPage = false,
}: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const controlsRef = useRef<OrbitControlsImpl | null>(null);
  const cameraXZRef = useRef<[number, number]>([0, 0]);

  const [sceneObj, setSceneObj] = useState<THREE.Group | null>(null);
  const [loadingPct, setLoadingPct] = useState<number | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [defaultCamPos, setDefaultCamPos] = useState<[number, number, number]>([180, 130, 200]);
  const [defaultTarget, setDefaultTarget] = useState<[number, number, number]>([0, 0, 0]);
  const [maxDist, setMaxDist] = useState<number>(4000);
  const [boundsXZ, setBoundsXZ] = useState<[number, number, number, number]>([-500, -500, 500, 500]);
  const [groundBaseY, setGroundBaseY] = useState<number>(0);

  const [cameraMode, setCameraMode] = useState<"orbit" | "first_person">(initialCameraMode);
  const [isPointerLocked, setIsPointerLocked] = useState<boolean>(false);
  const [orbitSensitivity, setOrbitSensitivity] = useState<number>(0.55);
  const [walkSpeed, setWalkSpeed] = useState<number>(25);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [flyTo, setFlyTo] = useState<{ pos: THREE.Vector3; target: THREE.Vector3 } | null>(null);

  const [visibility, setVisibility] = useState<LayerVisibility>(DEFAULT_LAYERS);
  const [wireframeBuildings, setWireframeBuildings] = useState<boolean>(false);
  const [highlightEnabled, setHighlightEnabled] = useState<boolean>(true);
  const [showSettings, setShowSettings] = useState<boolean>(false);

  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selectedFeature, setSelectedFeature] = useState<IndexedFeature | null>(null);

  const [showRoutePanel, setShowRoutePanel] = useState<boolean>(false);
  const [startFeatureId, setStartFeatureId] = useState<string>("");
  const [endFeatureId, setEndFeatureId] = useState<string>("");
  const [routeResult, setRouteResult] = useState<RouteResult | null>(null);

  const [gpsEnabled, setGpsEnabled] = useState<boolean>(false);
  const [gpsReading, setGpsReading] = useState<{ lat: number; lon: number; acc: number } | null>(null);
  const [gpsError, setGpsError] = useState<string | null>(null);

  const featureIndex = useMemo(
    () => buildFeatureIndex(dataset, manifest, reconstructionReport),
    [dataset, manifest, reconstructionReport]
  );

  const searchResults = useMemo(
    () => searchFeatures(featureIndex, searchQuery, 15),
    [featureIndex, searchQuery]
  );

  const [sceneCenterXZ, setSceneCenterXZ] = useState<[number, number]>([0, 0]);
  const roadGraph = useMemo(() => buildRoadGraph(dataset, manifest), [dataset, manifest]);

  // Spawn near the actual buildings' center (or nearest road within 150m of buildings)
  const roadSpawnXZ = useMemo<[number, number]>(() => {
    let best: [number, number] | undefined;
    let bestD = Infinity;
    for (const n of roadGraph.nodes.values()) {
      const dx = n.xz[0] - sceneCenterXZ[0];
      const dz = n.xz[1] - sceneCenterXZ[1];
      const d = dx * dx + dz * dz;
      if (d < bestD) {
        bestD = d;
        best = n.xz;
      }
    }
    return best && bestD <= 150 * 150 ? best : sceneCenterXZ;
  }, [roadGraph, sceneCenterXZ]);

  // Prioritize landmarks + unique named buildings/POIs so A-B duplicates never cut off C-Z places
  const routableFeatures = useMemo(() => {
    const candidates = featureIndex.filter(
      (f) => f.layer === "building" || f.layer === "poi" || f.layer === "park"
    );
    const isUnnamed = (name: string) =>
      /^(Building|Road|Path|POI|Park|Water)\s+\(/i.test(name) ||
      /^(Apartments|Residential|House|Building|Commercial|School|Shop|Hotel)\s+#\d+$/i.test(name);
    const isLandmark = (f: (typeof candidates)[number]) =>
      PRIORITY_CATEGORIES.has(f.category) ||
      /stadium|hospital|station|masjid|temple|church|college|school|university|museum|hotel|garden|park|ground|mall|airport/i.test(
        f.name
      );

    // Deduplicate by normalized name (preferring landmarks/POIs)
    const uniqueMap = new Map<string, (typeof candidates)[number]>();
    for (const f of candidates) {
      const trimmed = f.name.trim();
      if (!trimmed || isUnnamed(trimmed)) continue;
      const key = trimmed.toLowerCase();
      const existing = uniqueMap.get(key);
      if (!existing || (isLandmark(f) && !isLandmark(existing))) {
        uniqueMap.set(key, f);
      }
    }

    const uniqueNamed = Array.from(uniqueMap.values()).sort((a, b) => {
      const aLand = isLandmark(a) ? 0 : 1;
      const bLand = isLandmark(b) ? 0 : 1;
      if (aLand !== bLand) return aLand - bLand;
      return a.name.localeCompare(b.name);
    });

    const baseList = uniqueNamed.length >= 2 ? uniqueNamed.slice(0, 500) : candidates.slice(0, 100);
    // Always preserve manually clicked Set Start / Set Dest / Selected building in dropdown
    const extraIds = [startFeatureId, endFeatureId, selectedFeature?.id].filter(Boolean) as string[];
    for (const eid of extraIds) {
      if (!baseList.some((f) => f.id === eid)) {
        const found = candidates.find((f) => f.id === eid);
        if (found) baseList.unshift(found);
      }
    }
    return baseList;
  }, [featureIndex, startFeatureId, endFeatureId, selectedFeature]);

  const gpsAlignedXZ = useMemo(() => {
    if (!gpsEnabled || !gpsReading || !manifest || !hasGeographicReference(manifest)) return null;
    return lonLatToLocalXZ(gpsReading.lon, gpsReading.lat, manifest);
  }, [gpsEnabled, gpsReading, manifest]);

  useEffect(() => {
    setSelectedFeature(null);
    setRouteResult(null);
    setLoadError(null);
    setCameraMode(initialCameraMode);

    setSceneObj((prev) => {
      disposeObject3D(prev);
      return null;
    });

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
        if (cancelled) {
          disposeObject3D(gltf.scene);
          return;
        }
        applyLayerAndDisplaySettings(gltf.scene, visibility, wireframeBuildings);
        setSceneObj(gltf.scene);

        const bBox = new THREE.Box3();
        const gBox = new THREE.Box3();
        gltf.scene.traverse((obj) => {
          if (!(obj as THREE.Mesh).isMesh) return;
          const n = obj.name || "";
          if (n.startsWith("building_")) bBox.expandByObject(obj);
          if (n.startsWith("terrain") || n.startsWith("road_") || n.startsWith("path_")) {
            gBox.expandByObject(obj);
          }
        });
        const fullBox = new THREE.Box3().setFromObject(gltf.scene);
        const targetBox = !bBox.isEmpty() ? bBox : fullBox;

        // Determine actual ground base Y so First-Person & blue route sit flush on the model
        if (!gBox.isEmpty()) {
          setGroundBaseY(gBox.min.y);
        } else if (!bBox.isEmpty()) {
          setGroundBaseY(bBox.min.y);
        } else if (!fullBox.isEmpty()) {
          setGroundBaseY(fullBox.min.y);
        }

        if (!fullBox.isEmpty()) {
          setBoundsXZ([
            fullBox.min.x - 40,
            fullBox.min.z - 40,
            fullBox.max.x + 40,
            fullBox.max.z + 40,
          ]);
        }

        if (!targetBox.isEmpty()) {
          const size = new THREE.Vector3();
          const center = new THREE.Vector3();
          targetBox.getSize(size);
          targetBox.getCenter(center);
          setSceneCenterXZ([center.x, center.z]);

          const span = Math.max(size.x, size.z, 150);
          const aerialDist = Math.min(Math.max(span * 0.42, 180), 650);
          const aerialHeight = Math.min(Math.max(span * 0.48, 200), 700);
          setDefaultCamPos([center.x, aerialHeight, center.z + aerialDist]);
          setDefaultTarget([center.x, 0, center.z]);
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
    return () => {
      disposeObject3D(sceneObj);
    };
  }, [sceneObj]);

  useEffect(() => {
    if (sceneObj) {
      applyLayerAndDisplaySettings(sceneObj, visibility, wireframeBuildings);
    }
  }, [sceneObj, visibility, wireframeBuildings]);

  useEffect(() => {
    if (sceneObj && controlsRef.current && cameraMode === "orbit") {
      controlsRef.current.object.position.set(...defaultCamPos);
      controlsRef.current.target.set(...defaultTarget);
      controlsRef.current.update();
    }
  }, [sceneObj, defaultCamPos, defaultTarget]);

  useEffect(() => {
    if (!gpsEnabled) {
      setGpsReading(null);
      setGpsError(null);
      return;
    }
    if (!("geolocation" in navigator)) {
      setGpsError("Browser Geolocation API is unavailable on this device.");
      return;
    }
    const watchId = navigator.geolocation.watchPosition(
      (pos) => {
        setGpsError(null);
        setGpsReading({
          lat: pos.coords.latitude,
          lon: pos.coords.longitude,
          acc: Math.round(pos.coords.accuracy),
        });
      },
      (err) => {
        setGpsError(err.message || "GPS permission denied or location unavailable.");
      },
      { enableHighAccuracy: true, maximumAge: 5000, timeout: 10000 }
    );
    return () => navigator.geolocation.clearWatch(watchId);
  }, [gpsEnabled]);

  useEffect(() => {
    const onFsChange = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", onFsChange);
    return () => document.removeEventListener("fullscreenchange", onFsChange);
  }, []);

  const toggleFullscreen = async () => {
    if (!containerRef.current) return;
    if (!document.fullscreenElement) {
      await containerRef.current.requestFullscreen().catch(() => {});
    } else {
      await document.exitFullscreen().catch(() => {});
    }
  };

  const toggleLayer = (key: keyof LayerVisibility) => {
    setVisibility((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const handleZoom = (factor: number) => {
    const ctrl = controlsRef.current;
    if (!ctrl || cameraMode !== "orbit") return;
    const cam = ctrl.object;
    const dir = new THREE.Vector3().subVectors(cam.position, ctrl.target);
    dir.multiplyScalar(factor);
    cam.position.copy(ctrl.target).add(dir);
    ctrl.update();
  };

  const handleResetCamera = useCallback(() => {
    setCameraMode("orbit");
    setFlyTo({
      pos: new THREE.Vector3(...defaultCamPos),
      target: new THREE.Vector3(...defaultTarget),
    });
  }, [defaultCamPos, defaultTarget]);

  const handleFitToScreen = useCallback(() => {
    if (!sceneObj) return;
    const box = new THREE.Box3().setFromObject(sceneObj);
    if (box.isEmpty()) return;
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    box.getSize(size);
    box.getCenter(center);
    const span = Math.max(size.x, size.z, 100);
    setCameraMode("orbit");
    setFlyTo({
      pos: new THREE.Vector3(center.x, span * 0.6, center.z + span * 0.6),
      target: new THREE.Vector3(center.x, center.y, center.z),
    });
  }, [sceneObj]);

  const focusOnFeature = (feat: IndexedFeature) => {
    setSelectedFeature(feat);
    setSearchQuery("");
    const [cx, cz] = feat.centerXZ;
    const h = feat.heightM ?? 10;
    setCameraMode("orbit");
    setFlyTo({
      pos: new THREE.Vector3(cx + 45, h + 55, cz + 55),
      target: new THREE.Vector3(cx, h * 0.4, cz),
    });
  };

  const handleSceneClick = (e: ThreeEvent<MouseEvent>) => {
    if (cameraMode === "first_person") return;
    e.stopPropagation();
    const hit = findFeatureAtPoint(featureIndex, e.point.x, e.point.z);
    if (hit) {
      setSelectedFeature(hit);
    }
  };

  const handleCalculateRoute = async () => {
    const isCurrentCam = startFeatureId === "__current_camera__";
    const startFeat = isCurrentCam ? null : routableFeatures.find((f) => f.id === startFeatureId);
    const endFeat = routableFeatures.find((f) => f.id === endFeatureId);
    if ((!isCurrentCam && !startFeat) || !endFeat) {
      setRouteResult({
        found: false,
        pathXZ: [],
        distanceMeters: 0,
        nodeCount: 0,
        algorithm: "A*",
        reason: "Select both a valid start and destination feature.",
      });
      return;
    }

    const startXZ: [number, number] = isCurrentCam ? cameraXZRef.current : startFeat!.centerXZ;
    const startLonLat: [number, number] | null = isCurrentCam
      ? manifest
        ? localXZToLonLat(startXZ[0], startXZ[1], manifest)
        : null
      : startFeat!.lonLat;

    // 1. Run local A* on the densified OSM road + pedestrian footpath graph first
    const localRes = findShortestRoute(roadGraph, startXZ, endFeat.centerXZ);
    if (localRes.found) {
      const firstPt = localRes.pathXZ[0];
      const prependStart =
        isCurrentCam &&
        firstPt &&
        Math.hypot(firstPt[0] - startXZ[0], firstPt[1] - startXZ[1]) > 2.0;
      setRouteResult(
        prependStart
          ? {
              ...localRes,
              pathXZ: [startXZ, ...localRes.pathXZ],
              nodeCount: localRes.pathXZ.length + 1,
            }
          : localRes
      );
      return;
    }

    // 2. Fallback to GraphHopper pedestrian routing if local OSM paths are disconnected
    if (startLonLat && endFeat.lonLat && manifest) {
      try {
        const gh = await apiClient.computeWalkingRoute(startLonLat, endFeat.lonLat);
        const pathXZ: [number, number][] = [];
        for (const [lon, lat] of gh.coordinates) {
          const xz = lonLatToLocalXZ(lon, lat, manifest);
          if (xz) pathXZ.push(xz);
        }
        if (pathXZ.length >= 2) {
          setRouteResult({
            found: true,
            pathXZ: isCurrentCam ? [startXZ, ...pathXZ] : pathXZ,
            distanceMeters: gh.distance_m,
            nodeCount: pathXZ.length + (isCurrentCam ? 1 : 0),
            algorithm: "A*",
          });
          return;
        }
      } catch {
        // Ignore if GraphHopper is offline
      }
    }

    setRouteResult(localRes);
  };

  const labels: SceneLabel[] = useMemo(() => {
    const raw = manifest?.labels ?? [];
    const seen = new Set<string>();
    const deduped: SceneLabel[] = [];
    for (const l of raw) {
      const k = l.text.trim().toLowerCase();
      if (!k || seen.has(k)) continue;
      seen.add(k);
      deduped.push(l);
    }
    const isPriority = (l: SceneLabel) =>
      PRIORITY_CATEGORIES.has(l.category) ||
      /stadium|hospital|station|masjid|temple|church|college|school|garden|park/i.test(l.text);
    const prioritized = deduped.filter(isPriority);
    const others = deduped.filter((l) => !isPriority(l));
    // Cap DOM <Html> badges in First-Person mode to prevent browser layout/paint lag during mouse look
    const cap = cameraMode === "first_person" ? 24 : 65;
    return [...prioritized, ...others].slice(0, cap);
  }, [manifest?.labels, cameraMode]);

  const hasGeoRef = hasGeographicReference(manifest);

  return (
    <div ref={containerRef} className="space-y-3 rounded-xl bg-transparent">
      {/* Top Toolbar */}
      <div className="studio-card flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-1.5 font-semibold text-slate-900">
            <Box className="h-4 w-4 text-teal-700" />
            <span>{projectName ? `3D Scene — ${projectName}` : "3D Digital Twin Viewer"}</span>
            {jobStatus && (
              <span className="rounded-md border border-teal-200 bg-teal-50 px-2 py-0.5 text-[10px] font-medium uppercase text-teal-800">
                {jobStatus}
              </span>
            )}
          </div>

          <div className="inline-flex rounded-lg border border-slate-200 bg-slate-100 p-0.5">
            <button
              type="button"
              onClick={() => setCameraMode("orbit")}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-medium transition ${
                cameraMode === "orbit"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <Compass className="h-3.5 w-3.5" />
              Orbit
            </button>
            <button
              type="button"
              disabled={!sceneObj}
              onClick={() => {
                if (!fullPage && modelUrl) {
                  const params = new URLSearchParams({
                    view: "fp",
                    modelUrl,
                    projectName: projectName || "GeoTwin 3D Explorer",
                  });
                  if (jobId) params.set("jobId", jobId);
                  const win = window.open(`${window.location.origin}/?${params.toString()}`, "_blank");
                  if (win) return;
                }
                setCameraMode("first_person");
              }}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-medium transition disabled:opacity-40 ${
                cameraMode === "first_person"
                  ? "bg-teal-700 text-white shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <Footprints className="h-3.5 w-3.5" />
              First-Person
            </button>
          </div>
        </div>

        {/* In-Viewer Search */}
        <div className="relative min-w-[220px] max-w-xs flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
          <input
            type="text"
            aria-label="Search 3D scene features"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder={`Search ${featureIndex.length} indexed features...`}
            className="studio-input py-1.5 pl-8 text-xs"
          />
          {searchResults.length > 0 && (
            <div className="absolute left-0 right-0 top-9 z-30 max-h-60 overflow-y-auto rounded-lg border border-slate-200 bg-white shadow-elevated">
              {searchResults.map((feat) => (
                <button
                  key={`${feat.layer}-${feat.id}`}
                  type="button"
                  onClick={() => focusOnFeature(feat)}
                  className="flex w-full items-center justify-between border-b border-slate-100 px-3 py-2 text-left text-xs hover:bg-slate-50"
                >
                  <span className="truncate font-medium text-slate-900">{feat.name}</span>
                  <span className="ml-2 shrink-0 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                    {feat.layer}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Action Toggles */}
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setShowRoutePanel((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition ${
              showRoutePanel
                ? "border-amber-300 bg-amber-50 text-amber-800"
                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            <RouteIcon className="h-3.5 w-3.5" />
            Route
          </button>
          <button
            type="button"
            onClick={() => setGpsEnabled((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition ${
              gpsEnabled
                ? "border-sky-300 bg-sky-50 text-sky-800"
                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            <LocateFixed className="h-3.5 w-3.5" />
            GPS
          </button>
          <button
            type="button"
            onClick={() => setShowSettings((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition ${
              showSettings
                ? "border-teal-300 bg-teal-50 text-teal-800"
                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            Layers & Settings
          </button>
          <button
            type="button"
            onClick={toggleFullscreen}
            title="Toggle Fullscreen"
            className="inline-flex items-center justify-center rounded-lg border border-slate-200 bg-white p-1.5 text-slate-600 hover:bg-slate-50 hover:text-slate-900"
          >
            {isFullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
          </button>
        </div>
      </div>

      {/* Expandable Layer & Sensitivity Controls */}
      {showSettings && (
        <div className="studio-card space-y-3 p-3.5 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                ["buildings", "Buildings"],
                ["roads", "Roads"],
                ["paths", "Paths"],
                ["terrain", "Terrain"],
                ["water", "Water"],
                ["parks", "Parks"],
                ["reconstructed", "Reconstructed"],
              ] as const
            ).map(([key, label]) => {
              const active = visibility[key];
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => toggleLayer(key)}
                  className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                    active
                      ? "border-teal-200 bg-teal-50 text-teal-800"
                      : "border-slate-200 bg-slate-50 text-slate-400"
                  }`}
                >
                  {active ? <Eye className="h-3 w-3" /> : <EyeOff className="h-3 w-3" />}
                  {label}
                </button>
              );
            })}
            <button
              type="button"
              onClick={() => toggleLayer("labels")}
              className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                visibility.labels
                  ? "border-teal-200 bg-teal-50 text-teal-800"
                  : "border-slate-200 bg-slate-50 text-slate-400"
              }`}
            >
              <Tag className="h-3 w-3" />
              Labels ({labels.length})
            </button>
            <button
              type="button"
              onClick={() => setWireframeBuildings((v) => !v)}
              className={`rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                wireframeBuildings
                  ? "border-indigo-200 bg-indigo-50 text-indigo-800"
                  : "border-slate-200 bg-white text-slate-600"
              }`}
            >
              Wireframe Buildings
            </button>
            <button
              type="button"
              onClick={() => setHighlightEnabled((v) => !v)}
              className={`rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                highlightEnabled
                  ? "border-teal-200 bg-teal-50 text-teal-800"
                  : "border-slate-200 bg-white text-slate-600"
              }`}
            >
              Selection Highlight
            </button>
            <button
              type="button"
              onClick={() => {
                setVisibility(DEFAULT_LAYERS);
                setWireframeBuildings(false);
                setHighlightEnabled(true);
              }}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] text-slate-600 hover:bg-slate-50 hover:text-slate-900"
            >
              Reset Layers
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-6 text-[11px] text-slate-600">
            <label className="flex items-center gap-2">
              <span>Orbit Sensitivity ({orbitSensitivity.toFixed(2)})</span>
              <input
                type="range"
                min={0.2}
                max={1.5}
                step={0.05}
                value={orbitSensitivity}
                onChange={(e) => setOrbitSensitivity(Number(e.target.value))}
              />
            </label>
            <label className="flex items-center gap-2">
              <span>Walk Speed ({walkSpeed} m/s)</span>
              <input
                type="range"
                min={10}
                max={80}
                step={2}
                value={walkSpeed}
                onChange={(e) => setWalkSpeed(Number(e.target.value))}
              />
            </label>
          </div>
        </div>
      )}

      {/* Main 3D Canvas */}
      <div
        className={`relative w-full overflow-hidden rounded-xl border border-slate-200 bg-sky-100 shadow-card ${
          fullPage ? "h-[calc(100vh-88px)]" : isFullscreen ? "h-[85vh]" : "h-[560px]"
        }`}
      >
        <Canvas
          dpr={[1, 1.5]}
          gl={{
            antialias: true,
            powerPreference: "high-performance",
            toneMapping: THREE.ACESFilmicToneMapping,
            toneMappingExposure: 1.12,
          }}
          camera={{ position: [180, 130, 200], fov: 46, near: 0.25, far: 25000 }}
        >
          <color attach="background" args={["#d8e8f8"]} />
          <fog attach="fog" args={["#e2ecf5", 1200, 12000]} />
          <Sky sunPosition={[180, 95, 130]} turbidity={4.5} rayleigh={0.9} mieCoefficient={0.005} />

          {/* Bright sunlit architectural daylight matching 3DMAP */}
          <ambientLight intensity={0.48} />
          <hemisphereLight args={["#ffffff", "#a3acb5", 0.85]} />
          <directionalLight position={[180, 115, 130]} intensity={2.35} color="#fff6e8" />
          <directionalLight position={[-150, 85, -110]} intensity={0.65} color="#dbeafe" />

          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, groundBaseY - 0.35, 0]}>
            <planeGeometry args={[20000, 20000]} />
            <meshStandardMaterial color="#877862" roughness={0.98} />
          </mesh>

          {sceneObj ? (
            <primitive object={sceneObj} onClick={handleSceneClick} />
          ) : (
            <mesh position={[0, 0.25, 0]}>
              <boxGeometry args={[2, 0.5, 2]} />
              <meshStandardMaterial color="#06b6d4" />
            </mesh>
          )}

          <SceneOverlays
            sceneObj={sceneObj}
            selectedFeature={selectedFeature}
            highlightEnabled={highlightEnabled}
            routeResult={routeResult}
            routeBaseY={groundBaseY}
            gpsXZ={gpsAlignedXZ}
          />

          {/* Building & Landmark Labels visible in both Orbit and First-Person modes */}
          {sceneObj &&
            visibility.labels &&
            labels.map((lbl, idx) => (
              <Html
                key={`${lbl.text}-${idx}`}
                position={lbl.position}
                center
                distanceFactor={cameraMode === "first_person" ? 115 : undefined}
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

          {cameraMode === "orbit" ? (
            <OrbitControls
              ref={controlsRef}
              makeDefault
              enableDamping
              dampingFactor={0.12}
              rotateSpeed={orbitSensitivity * 0.85}
              panSpeed={orbitSensitivity}
              zoomSpeed={orbitSensitivity * 1.1}
              screenSpacePanning={false}
              minDistance={10}
              maxDistance={maxDist}
              maxPolarAngle={Math.PI / 2 - 0.04}
            />
          ) : (
            <FirstPersonController
              active={cameraMode === "first_person"}
              walkSpeed={walkSpeed}
              sceneObj={sceneObj}
              features={featureIndex}
              boundsXZ={boundsXZ}
              fallbackGroundY={groundBaseY}
              spawnXZ={roadSpawnXZ}
              isPointerLocked={isPointerLocked}
              onPointerLockChange={setIsPointerLocked}
              onExit={() => setCameraMode("orbit")}
            />
          )}

          <CameraFlyHelper flyTo={flyTo} controlsRef={controlsRef} cameraXZRef={cameraXZRef} onDone={() => setFlyTo(null)} />

          <GizmoHelper alignment="bottom-left" margin={[56, 56]}>
            <GizmoViewport axisColors={["#ef4444", "#22c55e", "#3b82f6"]} labelColor="white" />
          </GizmoHelper>
        </Canvas>

        {/* First-Person Mode Banner & PointerLock Prompt */}
        {cameraMode === "first_person" && (
          <>
            <div className="absolute left-4 top-4 flex items-center gap-3 rounded-xl border border-slate-200 bg-white/95 px-3.5 py-2 text-xs text-slate-700 shadow-elevated backdrop-blur">
              <Footprints className="h-4 w-4 text-teal-700" />
              <span>
                {isPointerLocked
                  ? "Mouse locked · WASD/Arrows walk · Shift sprint · Space jump · Esc unlock"
                  : "Click 3D view to lock mouse & look · WASD/Arrows walk · Shift sprint"}
              </span>
              <button
                type="button"
                onClick={() => setCameraMode("orbit")}
                className="rounded-md bg-teal-700 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-teal-800"
              >
                Exit to Orbit
              </button>
            </div>
            {!isPointerLocked && sceneObj && (
              <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
                <div className="rounded-xl border border-slate-200 bg-white/95 px-4 py-2.5 text-xs font-medium text-slate-800 shadow-elevated backdrop-blur">
                  Click anywhere on the 3D scene to look around (360°)
                </div>
              </div>
            )}
          </>
        )}

        {/* Contextual Selected Feature Panel */}
        {selectedFeature && (
          <div className="absolute left-4 top-16 z-20 w-72 rounded-xl border border-slate-200 bg-white/95 p-4 text-xs text-slate-700 shadow-elevated backdrop-blur">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="text-[10px] font-semibold uppercase tracking-wider text-teal-700">
                  {selectedFeature.layer} · {selectedFeature.category}
                </div>
                <h4 className="mt-0.5 text-sm font-semibold text-slate-900">{selectedFeature.name}</h4>
              </div>
              <button
                type="button"
                onClick={() => setSelectedFeature(null)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            <dl className="mt-2.5 space-y-1.5 text-[11px]">
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Feature ID:</dt>
                <dd className="truncate font-mono text-slate-800">{selectedFeature.id}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Source:</dt>
                <dd className="text-slate-800">{selectedFeature.sourceDataset}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Height / Floors:</dt>
                <dd className="text-slate-800">
                  {selectedFeature.heightM !== null
                    ? `${selectedFeature.heightM} m (${selectedFeature.heightSource || "unknown"})`
                    : selectedFeature.levels !== null
                    ? `${selectedFeature.levels} floors`
                    : "Information not available"}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-500">Coordinates:</dt>
                <dd className="font-mono text-slate-800">
                  {selectedFeature.lonLat
                    ? `${selectedFeature.lonLat[1].toFixed(5)}, ${selectedFeature.lonLat[0].toFixed(5)}`
                    : "Information not available"}
                </dd>
              </div>
            </dl>
            {(selectedFeature.layer === "building" || selectedFeature.layer === "poi" || selectedFeature.layer === "park") && (
              <div className="mt-3 flex gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setStartFeatureId(selectedFeature.id);
                    setShowRoutePanel(true);
                  }}
                  className="flex-1 rounded-md border border-teal-200 bg-teal-50 py-1.5 text-[11px] font-medium text-teal-800 hover:bg-teal-100"
                >
                  Set Start
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setEndFeatureId(selectedFeature.id);
                    setShowRoutePanel(true);
                  }}
                  className="flex-1 rounded-md border border-rose-200 bg-rose-50 py-1.5 text-[11px] font-medium text-rose-700 hover:bg-rose-100"
                >
                  Set Dest
                </button>
              </div>
            )}
          </div>
        )}

        {/* Route Planner Overlay */}
        {showRoutePanel && (
          <div className="absolute right-16 top-4 z-20 w-72 rounded-xl border border-slate-200 bg-white/95 p-4 text-xs text-slate-700 shadow-elevated backdrop-blur">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                <Navigation className="h-3.5 w-3.5 text-amber-600" />
                Road &amp; Path Route Planner
              </div>
              <button type="button" onClick={() => setShowRoutePanel(false)} className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700">
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            <div className="mt-2.5 space-y-2">
              <select
                aria-label="Route start location"
                value={startFeatureId}
                onChange={(e) => setStartFeatureId(e.target.value)}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] text-slate-800 focus:border-teal-600 focus:outline-none"
              >
                <option value="">Select start building/POI...</option>
                <option value="__current_camera__">Current Camera Position</option>
                {routableFeatures.map((f) => (
                  <option key={`s-${f.id}`} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
              <select
                aria-label="Route destination"
                value={endFeatureId}
                onChange={(e) => setEndFeatureId(e.target.value)}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] text-slate-800 focus:border-teal-600 focus:outline-none"
              >
                <option value="">Select destination...</option>
                {routableFeatures.map((f) => (
                  <option key={`e-${f.id}`} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={handleCalculateRoute}
                  className="flex-1 rounded-lg bg-amber-600 py-1.5 text-[11px] font-medium text-white hover:bg-amber-700"
                >
                  Find Route
                </button>
                <button
                  type="button"
                  onClick={() => setRouteResult(null)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                >
                  Reset
                </button>
              </div>
              {routeResult && (
                <div
                  className={`rounded-lg border p-2 text-[11px] ${
                    routeResult.found
                      ? "border-teal-200 bg-teal-50 text-teal-800"
                      : "border-rose-200 bg-rose-50 text-rose-700"
                  }`}
                >
                  {routeResult.found
                    ? "Route ready — follow the blue line"
                    : routeResult.reason}
                </div>
              )}
            </div>
          </div>
        )}

        {/* GPS Status Overlay */}
        {gpsEnabled && (
          <div className="absolute bottom-4 left-24 z-20 rounded-xl border border-slate-200 bg-white/95 px-3 py-2 text-[11px] text-slate-700 shadow-elevated backdrop-blur">
            {gpsError ? (
              <span className="text-rose-600">GPS: {gpsError}</span>
            ) : gpsReading ? (
              <div>
                <div className="font-mono">
                  GPS: {gpsReading.lat.toFixed(6)}, {gpsReading.lon.toFixed(6)} (±{gpsReading.acc} m)
                </div>
                {!hasGeoRef && (
                  <div className="mt-0.5 text-amber-700">
                    Model is unreferenced/local-only — GPS marker cannot be aligned.
                  </div>
                )}
              </div>
            ) : (
              <span>Acquiring GPS fix...</span>
            )}
          </div>
        )}

        {/* Bottom-Right Navigation HUD */}
        <div className="absolute bottom-4 right-4 flex flex-col gap-1.5">
          <button
            type="button"
            title="Fit Model to Screen"
            onClick={handleFitToScreen}
            className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white/95 text-teal-700 shadow-card hover:bg-white"
          >
            <Maximize2 className="h-4 w-4" />
          </button>
          <button
            type="button"
            title="Zoom In"
            onClick={() => handleZoom(0.8)}
            className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white/95 text-slate-700 shadow-card hover:bg-white hover:text-slate-900"
          >
            <Plus className="h-4 w-4" />
          </button>
          <button
            type="button"
            title="Zoom Out"
            onClick={() => handleZoom(1.25)}
            className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white/95 text-slate-700 shadow-card hover:bg-white hover:text-slate-900"
          >
            <Minus className="h-4 w-4" />
          </button>
          <button
            type="button"
            title="Reset Camera"
            onClick={handleResetCamera}
            className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white/95 text-slate-700 shadow-card hover:bg-white hover:text-slate-900"
          >
            <RotateCcw className="h-4 w-4" />
          </button>
        </div>

        {/* Loading & Error Overlays */}
        {loadingPct !== null && (
          <div className="absolute inset-0 flex items-center justify-center bg-slate-950/60 backdrop-blur-sm">
            <div className="flex items-center gap-2.5 rounded-lg border border-slate-700 bg-slate-900 px-4 py-3 text-sm text-cyan-200">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Loading GLB Model ({loadingPct}%)...</span>
            </div>
          </div>
        )}

        {loadError && (
          <div className="absolute bottom-4 left-4 right-16 flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-950/90 px-4 py-3 text-xs text-rose-200">
            <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
            <span>Model load error: {loadError}</span>
          </div>
        )}

        {!modelUrl && !loadError && (
          <div className="pointer-events-none absolute left-4 top-4 rounded-xl border border-slate-200 bg-white/95 px-4 py-3 shadow-card backdrop-blur">
            <p className="text-xs font-semibold text-slate-900">3D Viewer Ready</p>
            <p className="mt-0.5 text-[11px] text-slate-500">
              Generate a twin from Location Search, Uploaded Files, or 3D Scan to inspect it here.
            </p>
          </div>
        )}
      </div>

      {/* Generation Manifest Statistics */}
      {manifest && (
        <div className="grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-6">
          <div className="studio-card p-3">
            <span className="text-slate-500">Buildings</span>
            <p className="mt-1 text-base font-semibold text-slate-900">{manifest.building_count}</p>
          </div>
          <div className="studio-card p-3">
            <span className="text-slate-500">Roads &amp; Paths</span>
            <p className="mt-1 text-base font-semibold text-slate-900">
              {manifest.road_count} / {manifest.path_count}
            </p>
          </div>
          <div className="studio-card p-3">
            <span className="text-slate-500">Parks &amp; Trees</span>
            <p className="mt-1 text-base font-semibold text-teal-700">
              {manifest.park_count} / {manifest.tree_count}
            </p>
          </div>
          <div className="studio-card p-3">
            <span className="text-slate-500">Terrain</span>
            <p className="mt-1 text-xs font-medium text-slate-700">
              {manifest.terrain_info.terrain_derived ? manifest.terrain_info.source_name : "Flat-Ground Fallback"}
            </p>
          </div>
          <div className="studio-card p-3">
            <span className="text-slate-500">GLB Size / Meshes</span>
            <p className="mt-1 text-sm font-semibold font-mono text-slate-900">
              {formatBytes(manifest.export_file_size_bytes)} ({manifest.generated_mesh_count})
            </p>
          </div>
          <div className="studio-card p-3">
            <span className="text-slate-500">Projected CRS</span>
            <p className="mt-1 text-sm font-semibold font-mono text-teal-700">
              {manifest.coordinate_reference_system}
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
