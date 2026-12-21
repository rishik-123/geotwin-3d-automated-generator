"""Feature matching, duplicate detection, and conflict resolution across multiple resources."""

import uuid
from typing import Any

from shapely.geometry import shape

from app.schemas.resource import ConflictResolution, FeatureConflict


def match_and_merge_layer(
    *,
    layer_name: str,
    primary_features: list[dict[str, Any]],
    secondary_features: list[dict[str, Any]],
    primary_label: str,
    secondary_label: str,
    resolutions: dict[str, ConflictResolution] | None = None,
) -> tuple[list[dict[str, Any]], list[FeatureConflict], int]:
    """
    Compare secondary_features (e.g., PDF-derived or OSM) against primary_features (e.g., user GeoJSON).
    Source-priority rule: primary_features are never overwritten by uncertain secondary_features.
    Returns (merged_features, detected_conflicts, duplicate_count).
    """
    resolutions = resolutions or {}
    merged = list(primary_features)
    conflicts: list[FeatureConflict] = []
    duplicate_count = 0

    primary_shapes = []
    for pf in primary_features:
        try:
            primary_shapes.append((pf, shape(pf["geometry"])))
        except Exception:
            continue

    for s_idx, sf in enumerate(secondary_features):
        try:
            s_geom = shape(sf["geometry"])
        except Exception:
            continue
        if s_geom.is_empty:
            continue

        s_props = sf.get("properties") or {}
        matched_conflict: FeatureConflict | None = None
        is_exact_dup = False

        for p_idx, (pf, p_geom) in enumerate(primary_shapes):
            if p_geom.is_empty or not p_geom.intersects(s_geom):
                continue

            inter_area = p_geom.intersection(s_geom).area
            union_area = p_geom.union(s_geom).area
            iou = (inter_area / union_area) if union_area > 0 else 0.0

            if iou >= 0.90:
                is_exact_dup = True
                duplicate_count += 1
                break

            if iou >= 0.25 or (p_geom.geom_type in ("LineString", "MultiLineString") and p_geom.distance(s_geom) < 1e-5):
                p_props = pf.get("properties") or {}
                cid = f"conflict_{layer_name}_{p_idx}_{s_idx}"
                matched_conflict = FeatureConflict(
                    id=cid,
                    layer=layer_name,
                    primary_source=primary_label,
                    secondary_source=secondary_label,
                    primary_name=p_props.get("name") or p_props.get("osm_id"),
                    secondary_name=s_props.get("name") or s_props.get("osm_id"),
                    overlap_score=round(float(iou), 3),
                    reason=f"Overlapping {layer_name} geometry (IoU={iou:.2f}) between {primary_label} and {secondary_label}.",
                    resolution=resolutions.get(cid, "pending"),
                )
                break

        if is_exact_dup:
            continue

        if matched_conflict is not None:
            conflicts.append(matched_conflict)
            if matched_conflict.resolution == "keep_both":
                merged.append(sf)
            elif matched_conflict.resolution == "keep_secondary":
                merged.append(sf)
            # For "pending" or "keep_primary", primary is preserved and uncertain secondary is not auto-overwritten.
        else:
            merged.append(sf)

    return merged, conflicts, duplicate_count
