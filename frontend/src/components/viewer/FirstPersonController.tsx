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
  onExit: () => void;
}

const EYE_HEIGHT_M = 1.75;
const COLLISION_PAD_M = 0.9;

function sampleTerrainHeight(
  x: number,
  z: number,
  sceneObj: THREE.Group | null,
  raycaster: THREE.Raycaster
): number {
  if (!sceneObj) return 0;
  const terrainMeshes: THREE.Object3D[] = [];
  sceneObj.traverse((obj) => {
    if ((obj as THREE.Mesh).isMesh && (obj.name || "").startsWith("terrain")) {
      terrainMeshes.push(obj);
    }
  });
  if (terrainMeshes.length === 0) return 0;
  raycaster.set(new THREE.Vector3(x, 1000, z), new THREE.Vector3(0, -1, 0));
  const hits = raycaster.intersectObjects(terrainMeshes, false);
  return hits.length > 0 ? hits[0].point.y : 0;
}

function collidesWithBuilding(
  x: number,
  z: number,
  features: IndexedFeature[],
  sceneObj: THREE.Group | null,
  raycaster: THREE.Raycaster,
  moveDir: THREE.Vector3,
  eyeY: number
): boolean {
  // 1. Fast spatial index check against indexed building footprints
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

  // 2. Fallback raycast against solid non-terrain meshes (e.g. Phase 5 reconstructed meshes)
  if (!sceneObj || moveDir.lengthSq() < 1e-6) return false;
  const solidMeshes: THREE.Object3D[] = [];
  sceneObj.traverse((obj) => {
    const n = obj.name || "";
    if ((obj as THREE.Mesh).isMesh && !n.startsWith("terrain") && !n.startsWith("road_") && !n.startsWith("path_")) {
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

export function FirstPersonController({
  active,
  walkSpeed,
  sceneObj,
  features,
  boundsXZ,
  onExit,
}: Props) {
  const { camera, gl } = useThree();
  const keysRef = useRef<Set<string>>(new Set());
  const draggingRef = useRef(false);
  const lastMouseRef = useRef<{ x: number; y: number }>({ x: 0, y: 0 });
  const yawPitchRef = useRef<{ yaw: number; pitch: number }>({ yaw: 0, pitch: -0.05 });
  const raycasterRef = useRef(new THREE.Raycaster());

  useEffect(() => {
    if (!active) return;

    // Position camera at ground level near center (or current XZ clamped to bounds)
    const [minX, minZ, maxX, maxZ] = boundsXZ;
    const cx = Math.max(minX, Math.min(maxX, camera.position.x));
    const cz = Math.max(minZ, Math.min(maxZ, camera.position.z));
    const groundY = sampleTerrainHeight(cx, cz, sceneObj, raycasterRef.current);
    camera.position.set(cx, groundY + EYE_HEIGHT_M, cz);

    const euler = new THREE.Euler(0, 0, 0, "YXZ");
    euler.setFromQuaternion(camera.quaternion);
    yawPitchRef.current = { yaw: euler.y, pitch: Math.max(-0.6, Math.min(0.6, euler.x)) };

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
      yawPitchRef.current.yaw -= dx * 0.004;
      yawPitchRef.current.pitch = Math.max(
        -Math.PI / 2.2,
        Math.min(Math.PI / 2.2, yawPitchRef.current.pitch - dy * 0.004)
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
  }, [active, boundsXZ, camera, gl.domElement, onExit, sceneObj]);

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

    if (move.lengthSq() > 0) {
      move.normalize().multiplyScalar(walkSpeed * Math.min(delta, 0.1));
      const [minX, minZ, maxX, maxZ] = boundsXZ;
      const nextX = Math.max(minX, Math.min(maxX, camera.position.x + move.x));
      const nextZ = Math.max(minZ, Math.min(maxZ, camera.position.z + move.z));

      if (!collidesWithBuilding(nextX, nextZ, features, sceneObj, raycasterRef.current, move, camera.position.y)) {
        camera.position.x = nextX;
        camera.position.z = nextZ;
      }
    }

    const groundY = sampleTerrainHeight(camera.position.x, camera.position.z, sceneObj, raycasterRef.current);
    camera.position.y = Math.max(groundY + EYE_HEIGHT_M, camera.position.y * 0.7 + (groundY + EYE_HEIGHT_M) * 0.3);
  });

  return null;
}
