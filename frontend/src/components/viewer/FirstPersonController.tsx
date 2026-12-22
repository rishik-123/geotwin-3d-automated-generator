/**
 * Ground-level First-Person navigation controller (WASD/Arrows, mouse look, terrain following, and building collision).
 * Pre-caches scene meshes on load to avoid per-frame scene traversal overhead.
 */
import { useEffect, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import { PointerLockControls } from "@react-three/drei";
import * as THREE from "three";
import type { IndexedFeature } from "../../utils/sceneIndex";
import { pointInRing2D } from "../../utils/geoCoords";

interface Props {
  active: boolean;
  walkSpeed: number;
  sceneObj: THREE.Group | null;
  features: IndexedFeature[];
  boundsXZ: [number, number, number, number];
  fallbackGroundY: number;
  spawnXZ?: [number, number];
  isPointerLocked: boolean;
  onPointerLockChange: (locked: boolean) => void;
  onExit: () => void;
}

const EYE_HEIGHT_M = 1.85;
const COLLISION_PAD_M = 0.85;
const JUMP_VELOCITY = 6.5;
const GRAVITY = -16.0;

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

/** Raycast downward against pre-cached walkable meshes (terrain/road/path). */
function sampleCachedGroundY(
  x: number,
  z: number,
  walkableMeshes: THREE.Object3D[],
  raycaster: THREE.Raycaster,
  fallbackGroundY: number
): number {
  if (walkableMeshes.length === 0) return fallbackGroundY;
  raycaster.set(new THREE.Vector3(x, 2000, z), new THREE.Vector3(0, -1, 0));
  raycaster.far = 5000;
  const hits = raycaster.intersectObjects(walkableMeshes, false);
  raycaster.far = Infinity;
  return hits.length > 0 ? hits[0].point.y : fallbackGroundY;
}

/** Exported helper for overlays: samples ground elevation at (x, z) on a scene group. */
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
  return sampleCachedGroundY(x, z, walkableMeshes, raycaster, fallbackGroundY);
}

/** Fast 2D AABB + polygon collision check (falls back to cached solid-mesh raycast for Phase 5). */
function collidesWithBuilding(
  x: number,
  z: number,
  buildingFeatures: IndexedFeature[],
  solidMeshes: THREE.Object3D[],
  raycaster: THREE.Raycaster,
  moveDir: THREE.Vector3,
  eyeY: number
): boolean {
  if (buildingFeatures.length > 0) {
    for (let i = 0; i < buildingFeatures.length; i++) {
      const f = buildingFeatures[i];
      const bbox = f.bboxXZ;
      const rings = f.polygonRingsXZ;
      if (!bbox || !rings) continue;
      if (
        x < bbox[0] - COLLISION_PAD_M ||
        x > bbox[2] + COLLISION_PAD_M ||
        z < bbox[1] - COLLISION_PAD_M ||
        z > bbox[3] + COLLISION_PAD_M
      ) {
        continue;
      }
      if (pointInRing2D(x, z, rings[0])) {
        return true;
      }
    }
    return false;
  }

  if (solidMeshes.length === 0 || moveDir.lengthSq() < 1e-6) return false;
  raycaster.set(new THREE.Vector3(x, eyeY - 0.5, z), moveDir.clone().normalize());
  raycaster.far = COLLISION_PAD_M + 0.5;
  const hits = raycaster.intersectObjects(solidMeshes, false);
  raycaster.far = Infinity;
  return hits.length > 0;
}

/**
 * Lag-free 3DMAP-style First-Person walking controller:
 * - Pre-caches walkable/solid mesh lists & building footprints once on scene load (zero per-frame traversal).
 * - Skips ground raycasting when stationary and grounded.
 * - Uses PointerLockControls for 360-degree mouse look + damped WASD/Shift/Space movement.
 */
export function FirstPersonController({
  active,
  walkSpeed,
  sceneObj,
  features,
  boundsXZ,
  fallbackGroundY,
  spawnXZ,
  isPointerLocked,
  onPointerLockChange,
  onExit,
}: Props) {
  const { camera } = useThree();
  const keysRef = useRef<Set<string>>(new Set());
  const velocityRef = useRef(new THREE.Vector3());
  const verticalVelRef = useRef(0);
  const isGroundedRef = useRef(true);
  const lastGroundYRef = useRef(fallbackGroundY);
  const forwardRef = useRef(new THREE.Vector3());
  const rightRef = useRef(new THREE.Vector3());
  const moveDirRef = useRef(new THREE.Vector3());
  const upRef = useRef(new THREE.Vector3(0, 1, 0));
  const raycasterRef = useRef(new THREE.Raycaster());

  // Pre-cached mesh & building lists so useFrame never calls sceneObj.traverse()
  const walkableMeshesRef = useRef<THREE.Object3D[]>([]);
  const solidMeshesRef = useRef<THREE.Object3D[]>([]);
  const buildingFeaturesRef = useRef<IndexedFeature[]>([]);

  useEffect(() => {
    const walkable: THREE.Object3D[] = [];
    const solid: THREE.Object3D[] = [];
    if (sceneObj) {
      sceneObj.traverse((obj) => {
        if (!(obj as THREE.Mesh).isMesh) return;
        // Raycast only terrain meshes for ground elevation so hundreds of road meshes don't lag Mode A
        if ((obj.name || "").startsWith("terrain")) {
          walkable.push(obj);
        } else if (!hasAncestorPrefix(obj, ["road_", "path_"])) {
          solid.push(obj);
        }
      });
    }
    walkableMeshesRef.current = walkable;
    solidMeshesRef.current = solid;
  }, [sceneObj]);

  useEffect(() => {
    buildingFeaturesRef.current = features.filter(
      (f) => f.layer === "building" && f.bboxXZ && f.polygonRingsXZ
    );
  }, [features]);

  // Set ground-level road spawn when entering First-Person mode
  useEffect(() => {
    if (!active) return;
    const [minX, minZ, maxX, maxZ] = boundsXZ;
    const rawX = spawnXZ ? spawnXZ[0] : (minX + maxX) * 0.5;
    const rawZ = spawnXZ ? spawnXZ[1] : (minZ + maxZ) * 0.5;
    const cx = Math.max(minX, Math.min(maxX, rawX));
    const cz = Math.max(minZ, Math.min(maxZ, rawZ));
    const groundY = sampleCachedGroundY(
      cx,
      cz,
      walkableMeshesRef.current,
      raycasterRef.current,
      fallbackGroundY
    );
    lastGroundYRef.current = groundY;

    camera.position.set(cx, groundY + EYE_HEIGHT_M, cz);
    camera.rotation.set(0, 0, 0, "YXZ");
    velocityRef.current.set(0, 0, 0);
    verticalVelRef.current = 0;
    isGroundedRef.current = true;
  }, [active, boundsXZ, camera, fallbackGroundY, spawnXZ]);

  useEffect(() => {
    if (!active) {
      keysRef.current.clear();
      return;
    }

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement) {
        return;
      }
      if (e.code === "Escape" && !isPointerLocked) {
        onExit();
        return;
      }
      keysRef.current.add(e.code);
      if (e.code === "Space" && isGroundedRef.current) {
        verticalVelRef.current = JUMP_VELOCITY;
        isGroundedRef.current = false;
      }
    };
    const onKeyUp = (e: KeyboardEvent) => {
      keysRef.current.delete(e.code);
    };

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      keysRef.current.clear();
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
    };
  }, [active, isPointerLocked, onExit]);

  useFrame((_, delta) => {
    if (!active) return;
    const dt = Math.min(delta, 0.05);

    const forward = forwardRef.current;
    camera.getWorldDirection(forward);
    forward.y = 0;
    if (forward.lengthSq() > 1e-6) forward.normalize();
    const right = rightRef.current.crossVectors(forward, upRef.current).normalize();

    const moveDir = moveDirRef.current.set(0, 0, 0);
    const keys = keysRef.current;
    if (keys.has("KeyW") || keys.has("ArrowUp")) moveDir.add(forward);
    if (keys.has("KeyS") || keys.has("ArrowDown")) moveDir.sub(forward);
    if (keys.has("KeyD") || keys.has("ArrowRight")) moveDir.add(right);
    if (keys.has("KeyA") || keys.has("ArrowLeft")) moveDir.sub(right);

    const isSprinting = keys.has("ShiftLeft") || keys.has("ShiftRight");
    const targetSpeed = isSprinting ? walkSpeed * 2.0 : walkSpeed;
    if (moveDir.lengthSq() > 0) {
      moveDir.normalize().multiplyScalar(targetSpeed);
    }

    const damping = 1 - Math.exp(-12 * dt);
    velocityRef.current.x = THREE.MathUtils.lerp(velocityRef.current.x, moveDir.x, damping);
    velocityRef.current.z = THREE.MathUtils.lerp(velocityRef.current.z, moveDir.z, damping);

    const movingHoriz = Math.abs(velocityRef.current.x) > 0.05 || Math.abs(velocityRef.current.z) > 0.05;
    if (!movingHoriz && isGroundedRef.current && verticalVelRef.current === 0) {
      return;
    }

    const [minX, minZ, maxX, maxZ] = boundsXZ;
    const nextX = THREE.MathUtils.clamp(camera.position.x + velocityRef.current.x * dt, minX, maxX);
    const nextZ = THREE.MathUtils.clamp(camera.position.z + velocityRef.current.z * dt, minZ, maxZ);

    let resolvedX = camera.position.x;
    let resolvedZ = camera.position.z;
    if (
      movingHoriz &&
      !collidesWithBuilding(
        nextX,
        nextZ,
        buildingFeaturesRef.current,
        solidMeshesRef.current,
        raycasterRef.current,
        velocityRef.current,
        camera.position.y
      )
    ) {
      resolvedX = nextX;
      resolvedZ = nextZ;
    }

    const groundY = movingHoriz
      ? sampleCachedGroundY(
          resolvedX,
          resolvedZ,
          walkableMeshesRef.current,
          raycasterRef.current,
          fallbackGroundY
        )
      : lastGroundYRef.current;
    lastGroundYRef.current = groundY;
    const minEyeY = groundY + EYE_HEIGHT_M;

    let nextY = camera.position.y;
    if (!isGroundedRef.current || verticalVelRef.current !== 0) {
      verticalVelRef.current += GRAVITY * dt;
      nextY += verticalVelRef.current * dt;
      if (nextY <= minEyeY) {
        nextY = minEyeY;
        verticalVelRef.current = 0;
        isGroundedRef.current = true;
      }
    } else {
      nextY = minEyeY;
    }

    camera.position.set(resolvedX, nextY, resolvedZ);
  });

  if (!active) return null;

  return (
    <PointerLockControls
      onLock={() => onPointerLockChange(true)}
      onUnlock={() => onPointerLockChange(false)}
    />
  );
}
