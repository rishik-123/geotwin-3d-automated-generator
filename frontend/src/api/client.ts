import type {
  AOIValidationResult,
  GenerationManifest,
  GeocodingSearchResponse,
  HealthResponse,
  JobCreateRequest,
  JobResponse,
  ProjectSummary,
  ReadinessResponse,
  UnifiedGeographicDataset,
} from "../types/api";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

export function resolveApiUrl(path: string): string {
  if (path.startsWith("http://") || path.startsWith("https://")) {
    return path;
  }
  return `${API_BASE}${path}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const apiClient = {
  getHealth: () => request<HealthResponse>("/api/v1/health"),
  getReadiness: () => request<ReadinessResponse>("/api/v1/health/ready"),
  listProjects: () => request<ProjectSummary[]>("/api/v1/projects"),
  listJobs: () => request<JobResponse[]>("/api/v1/jobs"),
  getJob: (jobId: string) => request<JobResponse>(`/api/v1/jobs/${jobId}`),
  createJob: (payload: JobCreateRequest) =>
    request<JobResponse>("/api/v1/jobs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  retryJob: (jobId: string) =>
    request<JobResponse>(`/api/v1/jobs/${jobId}/retry`, {
      method: "POST",
    }),
  getJobDataset: (jobId: string) =>
    request<UnifiedGeographicDataset>(`/api/v1/jobs/${jobId}/dataset`),
  generate3D: (datasetJobId: string) =>
    request<JobResponse>(`/api/v1/jobs/${datasetJobId}/generate-3d`, {
      method: "POST",
    }),
  getJobManifest: (jobId: string) =>
    request<GenerationManifest>(`/api/v1/jobs/${jobId}/manifest`),
  geocode: (query: string, limit = 5) =>
    request<GeocodingSearchResponse>(
      `/api/v1/geo/geocode?q=${encodeURIComponent(query)}&limit=${limit}`
    ),
  validateAoi: (bbox: [number, number, number, number]) =>
    request<AOIValidationResult>("/api/v1/geo/validate-aoi", {
      method: "POST",
      body: JSON.stringify({ bbox }),
    }),
};
