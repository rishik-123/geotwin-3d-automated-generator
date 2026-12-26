/**
 * Shared TypeScript interfaces matching the FastAPI backend Pydantic contracts.
 */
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

export interface DashboardOverview {
  total_projects: number;
  total_jobs: number;
  active_jobs: number;
  completed_jobs: number;
  failed_jobs: number;
  storage: {
    backend?: string;
    bucket?: string;
    status?: string;
    object_count?: number;
    models_count?: number;
    resources_count?: number;
    total_bytes?: number;
  };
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

export type ResourceType = "geojson" | "pdf" | "image";
export type ConflictResolution = "pending" | "keep_primary" | "keep_secondary" | "keep_both";

export interface ResourceRecord {
  id: string;
  session_id: string;
  filename: string;
  resource_type: ResourceType;
  content_type: string;
  size_bytes: number;
  storage_backend: string;
  status: "uploaded" | "processing" | "processed" | "failed";
  page_count?: number | null;
  selected_pages: number[];
  summary: Record<string, unknown>;
  error_message?: string | null;
  uploaded_at: string;
}

export interface GeoreferenceInfo {
  status: "georeferenced" | "unreferenced";
  method?: string | null;
  target_crs: string;
  bbox?: [number, number, number, number] | null;
  rmse_meters?: number | null;
  detail: string;
}

export interface FeatureConflict {
  id: string;
  layer: string;
  primary_source: string;
  secondary_source: string;
  primary_name?: string | null;
  secondary_name?: string | null;
  overlap_score: number;
  reason: string;
  resolution: ConflictResolution;
}

export interface ResourceProcessingReport {
  total_resources_uploaded: number;
  successfully_processed: number;
  failed_resources: number;
  failed_details: string[];
  features_by_source: Record<string, number>;
  valid_geometries: number;
  invalid_or_repaired_geometries: number;
  unsupported_or_skipped: number;
  duplicate_features: number;
  conflicting_features: number;
  features_requiring_review: number;
  georeferencing: GeoreferenceInfo;
  provenance_notes: string[];
}

export interface ResourceSessionResponse {
  id: string;
  project_name: string;
  status: "draft" | "processing" | "ready_for_review" | "integrated" | "failed";
  resources: ResourceRecord[];
  georeferencing: GeoreferenceInfo;
  conflicts: FeatureConflict[];
  extracted_preview: Record<string, unknown>;
  report?: ResourceProcessingReport | null;
  integrated_job_id?: string | null;
  error_message?: string | null;
}

export type ReconstructionMode = "lidar" | "photogrammetry";
export type SurfaceMethod = "poisson" | "ball_pivoting" | "alpha_shape";
export type AssetRole = "point_cloud" | "image" | "reference_geometry";

export interface ReconstructionConfig {
  surface_method: SurfaceMethod;
  voxel_size: number;
  sor_nb_neighbors: number;
  sor_std_ratio: number;
  poisson_depth: number;
  poisson_density_quantile: number;
  run_ground_segmentation: boolean;
  matcher_type: "exhaustive" | "sequential";
  max_image_size: number;
  target_crs?: string | null;
}

export interface ReconstructionAssetRecord {
  id: string;
  filename: string;
  role: AssetRole;
  format: string;
  size_bytes: number;
  bucket: string;
  object_key: string;
  sha256: string;
  content_type: string;
  storage_backend: string;
  metadata: Record<string, unknown>;
  uploaded_at: string;
}

export interface ReferenceComparisonMetrics {
  reference_filename: string;
  unit: string;
  method: string;
  source_points_sampled: number;
  reference_points_sampled: number;
  mean_distance: number;
  median_distance: number;
  rmse: number;
  max_distance: number;
  chamfer_distance: number;
  threshold_unit: number;
  coverage_ratio_within_threshold: number;
}

export interface ReconstructionQualityReport {
  mode: ReconstructionMode;
  input_files: string[];
  input_formats: string[];
  input_image_count: number;
  registered_image_count: number;
  imported_point_count: number;
  valid_point_count: number;
  downsampled_point_count: number;
  filtered_point_count: number;
  bounds_min: number[];
  bounds_max: number[];
  crs?: string | null;
  unit: string;
  classification_stats: Record<string, number>;
  classification_method?: string | null;
  surface_method: SurfaceMethod;
  reconstructed_vertex_count: number;
  reconstructed_face_count: number;
  mesh_file_size_bytes: number;
  has_vertex_colors: boolean;
  texture_available: boolean;
  alignment_status: string;
  local_origin: Record<string, number>;
  reference_comparison?: ReferenceComparisonMetrics | null;
  failed_or_skipped_stages: string[];
  known_limitations: string[];
}

export interface ReconstructionSessionResponse {
  id: string;
  project_name: string;
  mode: ReconstructionMode;
  status: JobStatus;
  current_stage: string;
  progress_percent: number;
  assets: ReconstructionAssetRecord[];
  config: ReconstructionConfig;
  model_url?: string | null;
  glb_bucket?: string | null;
  glb_object_key?: string | null;
  glb_sha256?: string | null;
  quality_report?: ReconstructionQualityReport | null;
  logs: ProcessingLogEntry[];
  error_message?: string | null;
  created_at: string;
  updated_at: string;
  completed_at?: string | null;
}

export interface AuthUser {
  username: string;
  role: string;
  email?: string | null;
  auth_provider?: string;
}

export interface LoginRequest {
  username: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: AuthUser;
}

export interface SessionStatusResponse {
  authenticated: boolean;
  username: string;
  role: string;
  email?: string | null;
  auth_provider?: string;
}

export interface AuthProvidersResponse {
  password_enabled: boolean;
  microsoft_sso_enabled: boolean;
  microsoft_login_url: string | null;
}

export interface SSOExchangeRequest {
  code: string;
}
