export type GenerationMode = "with_resources" | "without_resources";
export type JobStatus = "queued" | "running" | "completed" | "failed";
export type LogLevel = "info" | "warning" | "error";

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
  environment: string;
  timestamp: string;
}

export interface DependencyCheck {
  status: "ok" | "unavailable";
  detail: string;
}

export interface ReadinessResponse {
  status: "ready" | "degraded";
  checks: Record<string, DependencyCheck>;
  timestamp: string;
}

export interface ProjectSummary {
  id: string;
  name: string;
  description?: string | null;
  mode: GenerationMode;
  location_label?: string | null;
  latest_job_id?: string | null;
  latest_job_status?: string | null;
  created_at: string;
  updated_at: string;
}

export interface WithResourcesInput {
  geojson_filename?: string | null;
  geojson_feature_count?: number | null;
  pdf_filename?: string | null;
  image_filenames: string[];
}

export interface WithoutResourcesInput {
  query: string;
  display_name?: string | null;
  bbox?: [number, number, number, number] | null;
  confirmed: boolean;
}

export interface JobCreateRequest {
  project_name: string;
  mode: GenerationMode;
  with_resources?: WithResourcesInput;
  without_resources?: WithoutResourcesInput;
  simulate_failure?: boolean;
}

export interface ProcessingLogEntry {
  timestamp: string;
  stage: string;
  level: LogLevel;
  message: string;
}

export interface QualityReport {
  buildings_detected: number;
  buildings_with_known_heights: number;
  buildings_with_estimated_heights: number;
  road_coverage: string;
  terrain_source_and_resolution: string;
  image_source_coverage: string;
  missing_data: string[];
  processing_errors: string[];
  overall_quality_category: string;
}

export interface SceneLabel {
  text: string;
  category: string;
  position: [number, number, number];
}

export interface TerrainGenerationInfo {
  terrain_derived: boolean;
  source_name: string;
  resolution_m?: number | null;
  crs: string;
  datum_offset_m: number;
  min_elevation_m?: number | null;
  max_elevation_m?: number | null;
  grid_resolution: number;
  vertex_count: number;
  face_count: number;
  fallback_reason?: string | null;
}

export interface GenerationManifest {
  project_id: string;
  dataset_job_id: string;
  generation_job_id: string;
  coordinate_reference_system: string;
  local_origin: Record<string, number>;
  building_count: number;
  road_count: number;
  path_count: number;
  water_count: number;
  park_count: number;
  tree_count: number;
  terrain_info: TerrainGenerationInfo;
  generated_mesh_count: number;
  total_vertices: number;
  total_faces: number;
  export_file_size_bytes: number;
  generation_duration_seconds: number;
  storage_backend: string;
  model_url: string;
  labels: SceneLabel[];
  warnings: string[];
  skipped_features: number;
  provenance_summary: Record<string, unknown>;
}

export interface JobResponse {
  id: string;
  project_id: string;
  project_name: string;
  mode: GenerationMode;
  status: JobStatus;
  current_stage: string;
  progress_percent: number;
  pipeline_implemented: boolean;
  model_url?: string | null;
  error_message?: string | null;
  retry_count?: number;
  logs: ProcessingLogEntry[];
  quality_report?: QualityReport | null;
  generation_manifest?: GenerationManifest | null;
  created_at: string;
  updated_at: string;
  completed_at?: string | null;
}

export interface GeocodingCandidate {
  place_id: string;
  display_name: string;
  lat: number;
  lon: number;
  bbox: [number, number, number, number];
  category?: string | null;
  place_type?: string | null;
  importance?: number | null;
  source_provider: string;
  licence: string;
}

export interface GeocodingSearchResponse {
  query: string;
  provider: string;
  cached: boolean;
  ambiguous: boolean;
  candidates: GeocodingCandidate[];
}

export interface AOIValidationResult {
  valid: boolean;
  bbox: [number, number, number, number];
  area_km2: number;
  centroid_lon: number;
  centroid_lat: number;
  utm_crs: string;
  message: string;
}

export interface TerrainMetadata {
  source_name: string;
  licence: string;
  resolution_m?: number | null;
  crs: string;
  acquisition_date: string;
  coverage_bbox: number[];
  min_elevation_m?: number | null;
  max_elevation_m?: number | null;
  mean_elevation_m?: number | null;
  sample_count: number;
  status: "available" | "unavailable";
  detail: string;
}

export interface ValidationStats {
  raw_elements: number;
  buildings_count: number;
  buildings_with_known_heights: number;
  buildings_with_estimated_heights: number;
  buildings_missing_heights: number;
  roads_count: number;
  pedestrian_paths_count: number;
  total_road_length_m: number;
  water_count: number;
  parks_count: number;
  pois_count: number;
  trees_count: number;
  geometries_repaired: number;
  geometries_dropped: number;
}

export interface GeoJSONFeatureCollection {
  type: "FeatureCollection";
  features: Array<{
    type: "Feature";
    geometry: Record<string, unknown>;
    properties: Record<string, unknown>;
  }>;
}

export interface UnifiedGeographicDataset {
  aoi_bbox: [number, number, number, number];
  original_crs: string;
  normalized_crs: string;
  buildings: GeoJSONFeatureCollection;
  roads: GeoJSONFeatureCollection;
  open_spaces: GeoJSONFeatureCollection;
  pois?: GeoJSONFeatureCollection;
  terrain?: TerrainMetadata | null;
  validation_stats: ValidationStats;
}
