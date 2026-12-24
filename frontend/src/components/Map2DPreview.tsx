/**
 * Interactive 2D Leaflet map preview rendering AOI bounding boxes and acquired building/road/park/water GeoJSON layers.
 */
import { useEffect, useRef } from "react";
import L from "leaflet";
import type { UnifiedGeographicDataset } from "../types/api";

interface Props {
  bbox: [number, number, number, number];
  dataset?: UnifiedGeographicDataset | null;
  heightClass?: string;
}

export function Map2DPreview({ bbox, dataset, heightClass = "h-[360px]" }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      zoomControl: true,
      attributionControl: true,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(map);

    const group = L.layerGroup().addTo(map);
    mapRef.current = map;
    layerGroupRef.current = group;

    return () => {
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const group = layerGroupRef.current;
    if (!map || !group) return;

    group.clearLayers();
    const [minLon, minLat, maxLon, maxLat] = bbox;
    const bounds = L.latLngBounds([minLat, minLon], [maxLat, maxLon]);

    L.rectangle(bounds, {
      color: "#0f766e",
      weight: 2,
      dashArray: "6 4",
      fillColor: "#0f766e",
      fillOpacity: 0.06,
    }).addTo(group);

    if (dataset) {
      if (dataset.open_spaces.features.length > 0) {
        L.geoJSON(dataset.open_spaces as unknown as GeoJSON.GeoJsonObject, {
          style: (feature) => {
            const isWater = feature?.properties?.feature_layer === "water";
            return {
              color: isWater ? "#38bdf8" : "#22c55e",
              weight: 1.5,
              fillColor: isWater ? "#0284c7" : "#16a34a",
              fillOpacity: 0.25,
            };
          },
          onEachFeature: (feature, layer) => {
            const p = feature.properties || {};
            layer.bindPopup(
              `<strong>${p.name || p.category || "Open Space"}</strong><br/>Layer: ${p.feature_layer}<br/>Area: ${p.area_m2 ?? "—"} m²`
            );
          },
        }).addTo(group);
      }

      if (dataset.roads.features.length > 0) {
        L.geoJSON(dataset.roads as unknown as GeoJSON.GeoJsonObject, {
          style: (feature) => {
            const isPed = Boolean(feature?.properties?.is_pedestrian);
            return {
              color: isPed ? "#f59e0b" : "#94a3b8",
              weight: isPed ? 2 : 3,
              dashArray: isPed ? "4 3" : undefined,
              opacity: 0.9,
            };
          },
          onEachFeature: (feature, layer) => {
            const p = feature.properties || {};
            layer.bindPopup(
              `<strong>${p.name || p.highway || "Road"}</strong><br/>Class: ${p.highway}<br/>Length: ${p.length_m ?? "—"} m`
            );
          },
        }).addTo(group);
      }

      if (dataset.buildings.features.length > 0) {
        L.geoJSON(dataset.buildings as unknown as GeoJSON.GeoJsonObject, {
          style: (feature) => {
            const hs = feature?.properties?.height_source;
            const color =
              hs === "source_verified" ? "#10b981" : hs === "estimated" ? "#f59e0b" : "#38bdf8";
            return {
              color,
              weight: 1.5,
              fillColor: color,
              fillOpacity: 0.45,
            };
          },
          onEachFeature: (feature, layer) => {
            const p = feature.properties || {};
            layer.bindPopup(
              `<strong>${p.name || "Building"}</strong> (${p.category || "building"})<br/>` +
                `Height: ${p.height_m != null ? `${p.height_m} m` : "Missing"} (${p.height_source})<br/>` +
                `Area: ${p.area_m2 ?? "—"} m²`
            );
          },
        }).addTo(group);
      }
    }

    map.fitBounds(bounds, { padding: [20, 20] });
  }, [bbox, dataset]);

  return (
    <div className="space-y-2">
      <div
        ref={containerRef}
        className={`${heightClass} w-full rounded-xl border border-slate-200 bg-slate-100 z-0`}
      />
      {dataset && (
        <div className="flex flex-wrap items-center gap-4 text-[11px] text-slate-600">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-emerald-500" /> Verified Height Building
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-amber-500" /> Estimated Height / Pedestrian
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-sky-400" /> Missing Height Building / Water
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-slate-400" /> Road
          </span>
        </div>
      )}
    </div>
  );
}
