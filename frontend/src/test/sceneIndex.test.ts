import { describe, it, expect } from "vitest";
import * as THREE from "three";
import { buildFeatureIndex, searchFeatures } from "../utils/sceneIndex";

describe("sceneIndex utilities", () => {
  it("indexes named building meshes and searches by substring", () => {
    const root = new THREE.Group();
    const bldg = new THREE.Mesh(new THREE.BoxGeometry(10, 20, 10));
    bldg.name = "building_way_123";
    bldg.userData = { name: "Horniman Circle Pavilion", category: "heritage" };
    root.add(bldg);

    const index = buildFeatureIndex(null, null, root, null);
    expect(index.length).toBeGreaterThanOrEqual(1);

    const matches = searchFeatures(index, "Horniman");
    expect(matches.some((m) => m.name.includes("Horniman"))).toBe(true);
  });
});
