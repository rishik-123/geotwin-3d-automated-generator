import { useEffect, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import type { IndexedFeature } from "../../utils/sceneIndex";
import { pointInRing2D } from "../../utils/geoCoords";

interface Props {
  active: boolean;
  walkSpeed: number;
  sceneObj: THREE.Group | null;
  features: IndexedFeature[];
  boundsXZ: [number, number, number, number]; // [minX, minZ, maxX, maxZ]
  fallbackGroundY: number;
  spawnXZ?: [number, number];
  onExit: () => void;
}

const EYE_HEIGHT_M = 2.0;
const COLLISION_PAD_M = 0.85;

/** Check whether an Object3D or any of its ancestors is named as terrain/road/path. */
function hasAncestorPrefix(obj: THREE.Object3D, prefixes: string[]): boolean {
  let cur: THREE.Object3D | null = obj;
  while (cur) {
    const n = cur.name || "";
    if (prefixes.some((p) => n.startsWith(p))) return true;
    cur = cur.parent;
  }
  return false;
}

/**
 * Sample ground elevation at (x, z) using terrain, road, or path meshes.
 * Falls back to `fallbackGroundY` (computed from the scene's actual base elevation)
 * so the First-Person camera never spawns underneath floating terrain/buildings.
 */
export function sampleWalkableGroundY(
  x: number,
  z: number,
  sceneObj: THREE.Group | null,
  raycaster: THREE.Raycaster,
  fallbackGroundY: number
): number {
  if (!sceneObj) return fallbackGroundY;

  const walkableMeshes: THREE.Object3D[] = [];
  sceneObj.traverse((obj) => {
    if ((obj as THREE.Mesh).isMesh && hasAncestorPrefix(obj, ["terrain", "road_", "path_"])) {
      walkableMeshes.push(obj);
    }
  });
  if (walkableMeshes.length === 0) return fallbackGroundY;

  raycaster.set(new THREE.Vector3(x, 2000, z), new THREE.Vector3(0, -1, 0));
  raycaster.far = 5000;
  const hits = raycaster.intersectObjects(walkableMeshes, false);
  raycaster.far = Infinity;
  return hits.length > 0 ? hits[0].point.y : fallbackGroundY;
}

/** Prevent walking through indexed building footprints or solid reconstructed meshes. */
function collidesWithBuilding(
  x: number,
  z: number,
  features: IndexedFeature[],
  sceneObj: THREE.Group | null,
  raycaster: THREE.Raycaster,
  moveDir: THREE.Vector3,
  eyeY: number
): boolean {
  let checkedBuildings = false;
  for (const f of features) {
    if (f.layer !== "building" || !f.bboxXZ || !f.polygonRingsXZ) continue;
    checkedBuildings = true;
    const [minX, minZ, maxX, maxZ] = f.bboxXZ;
    if (
      x < minX - COLLISION_PAD_M ||
      x > maxX + COLLISION_PAD_M ||
      z < minZ - COLLISION_PAD_M ||
      z > maxZ + COLLISION_PAD_M
    ) {
      continue;
    }
    if (pointInRing2D(x, z, f.polygonRingsXZ[0])) {
      return true;
    }
  }
  if (checkedBuildings) return false;

  if (!sceneObj || moveDir.lengthSq() < 1e-6) return false;
  const solidMeshes: THREE.Object3D[] = [];
  sceneObj.traverse((obj) => {
    if ((obj as THREE.Mesh).isMesh && !hasAncestorPrefix(obj, ["terrain", "road_", "path_"])) {
      solidMeshes.push(obj);
    }
  });
  if (solidMeshes.length === 0) return false;
  raycaster.set(new THREE.Vector3(x, eyeY - 0.5, z), moveDir.clone().normalize());
  raycaster.far = COLLISION_PAD_M + 0.5;
  const hits = raycaster.intersectObjects(solidMeshes, false);
  raycaster.far = Infinity;
  return hits.length > 0;
}

/**
 * First-Person ground-level walking controller:
 * - Spawns directly on the nearest road/center at ground level (never under terrain).
 * - WASD / Arrow keys move in the camera facing direction; Shift sprints 2x faster.
 * - Drag mouse to look around cleanly.
 */
export function FirstPersonController({
  active,
  walkSpeed,
  sceneObj,
  features,
  boundsXZ,
  fallbackGroundY,
  spawnXZ,
  onExit,
}: Props) {
  const { camera, gl } = useThree();
  const keysRef = useRef<Set<string>>(new Set());
  const draggingRef = useRef(false);
  const lastMouseRef = useRef<{ x: number; y: number }>({ x: 0, y: 0 });
  const yawPitchRef = useRef<{ yaw: number; pitch: number }>({ yaw: 0, pitch: -0.02 });
  const raycasterRef = useRef(new THREE.Raycaster());

  useEffect(() => {
    if (!active) return;

    // Spawn at road-level near scene center (or provided road node), never underground
    const [minX, minZ, maxX, maxZ] = boundsXZ;
    const rawX = spawnXZ ? spawnXZ[0] : (minX + maxX) * 0.5;
    const rawZ = spawnXZ ? spawnXZ[1] : (minZ + maxZ) * 0.5;
    const cx = Math.max(minX, Math.min(maxX, rawX));
    const cz = Math.max(minZ, Math.min(maxZ, rawZ));
    const groundY = sampleWalkableGroundY(cx, cz, sceneObj, raycasterRef.current, fallbackGroundY);

    camera.position.set(cx, groundY + EYE_HEIGHT_M, cz);
    yawPitchRef.current = { yaw: 0, pitch: -0.03 };

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onExit();
        return;
      }
      keysRef.current.add(e.code);
    };
    const onKeyUp = (e: KeyboardEvent) => {
      keysRef.current.delete(e.code);
    };
    const dom = gl.domElement;
    const onMouseDown = (e: MouseEvent) => {
      if (e.button === 0) {
        draggingRef.current = true;
        lastMouseRef.current = { x: e.clientX, y: e.clientY };
      }
    };
    const onMouseMove = (e: MouseEvent) => {
      if (!draggingRef.current) return;
      const dx = e.clientX - lastMouseRef.current.x;
      const dy = e.clientY - lastMouseRef.current.y;
      lastMouseRef.current = { x: e.clientX, y: e.clientY };
      yawPitchRef.current.yaw -= dx * 0.0045;
      yawPitchRef.current.pitch = Math.max(
        -Math.PI / 2.2,
        Math.min(Math.PI / 2.2, yawPitchRef.current.pitch - dy * 0.0045)
      );
    };
    const onMouseUp = () => {
      draggingRef.current = false;
    };

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    dom.addEventListener("mousedown", onMouseDown);
    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseup", onMouseUp);

    return () => {
      keysRef.current.clear();
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      dom.removeEventListener("mousedown", onMouseDown);
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseup", onMouseUp);
    };
  }, [active, boundsXZ, camera, fallbackGroundY, gl.domElement, onExit, sceneObj, spawnXZ]);

  useFrame((_, delta) => {
    if (!active) return;

    const euler = new THREE.Euler(yawPitchRef.current.pitch, yawPitchRef.current.yaw, 0, "YXZ");
    camera.quaternion.setFromEuler(euler);

    const keys = keysRef.current;
    const forward = new THREE.Vector3(0, 0, -1).applyEuler(new THREE.Euler(0, yawPitchRef.current.yaw, 0));
    const right = new THREE.Vector3(1, 0, 0).applyEuler(new THREE.Euler(0, yawPitchRef.current.yaw, 0));

    const move = new THREE.Vector3();
    if (keys.has("KeyW") || keys.has("ArrowUp")) move.add(forward);
    if (keys.has("KeyS") || keys.has("ArrowDown")) move.sub(forward);
    if (keys.has("KeyD") || keys.has("ArrowRight")) move.add(right);
    if (keys.has("KeyA") || keys.has("ArrowLeft")) move.sub(right);

    const sprint = keys.has("ShiftLeft") || keys.has("ShiftRight") ? 2.0 : 1.0;

    if (move.lengthSq() > 0) {
      move.normalize().multiplyScalar(walkSpeed * sprint * Math.min(delta, 0.1));
      const [minX, minZ, maxX, maxZ] = boundsXZ;
      const nextX = Math.max(minX, Math.min(maxX, camera.position.x + move.x));
      const nextZ = Math.max(minZ, Math.min(maxZ, camera.position.z + move.z));

      if (!collidesWithBuilding(nextX, nextZ, features, sceneObj, raycasterRef.current, move, camera.position.y)) {
        camera.position.x = nextX;
        camera.position.z = nextZ;
      }
    }

    const groundY = sampleWalkableGroundY(
      camera.position.x,
      camera.position.z,
      sceneObj,
      raycasterRef.current,
      fallbackGroundY
    );
    const targetEyeY = groundY + EYE_HEIGHT_M;
    camera.position.y = camera.position.y * 0.65 + targetEyeY * 0.35;
    if (camera.position.y < targetEyeY - 0.1) {
      camera.position.y = targetEyeY;
    }
  });

  return null;
}
