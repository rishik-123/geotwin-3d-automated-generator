/**
 * Typed HTTP client for communicating with the GeoTwin 3D FastAPI backend.
 * Covers health checks, geocoding, resource uploads, 3D generation, reconstruction, and project history.
 */
import type {
  AOIValidationResult,
  AuthProvidersResponse,
  ConflictResolution,
  DashboardOverview,
  GenerationManifest,
  GeocodingSearchResponse,
  HealthResponse,
  JobCreateRequest,
  JobResponse,
  LoginRequest,
  LoginResponse,
  ProjectSummary,
  ReadinessResponse,
  ReconstructionAssetRecord,
  ReconstructionConfig,
  ReconstructionMode,
  ReconstructionSessionResponse,
  ResourceRecord,
  ResourceSessionResponse,
  SessionStatusResponse,
  UnifiedGeographicDataset,
} from "../types/api";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
const AUTH_TOKEN_KEY = "geotwin_admin_token";

export function getStoredAuthToken(): string | null {
  try {
    return window.localStorage.getItem(AUTH_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setStoredAuthToken(token: string): void {
  try {
    window.localStorage.setItem(AUTH_TOKEN_KEY, token);
  } catch {
    // ignore storage quota/SSR errors
  }
}

export function clearStoredAuthToken(): void {
  try {
    window.localStorage.removeItem(AUTH_TOKEN_KEY);
  } catch {
    // ignore storage errors
  }
}

export function resolveApiUrl(path: string): string {
  if (path.startsWith("http://") || path.startsWith("https://")) {
    return path;
  }
  return `${API_BASE}${path}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getStoredAuthToken();
  const authHeaders: Record<string, string> = token
    ? { Authorization: `Bearer ${token}` }
    : {};
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...authHeaders,
      ...(init?.headers || {}),
    },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const apiClient = {
  getAuthProviders: () => request<AuthProvidersResponse>("/api/v1/auth/providers"),
  exchangeSsoCode: (code: string) =>
    request<LoginResponse>("/api/v1/auth/sso/exchange", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),
  getSsoLoginUrl: (path: string) => resolveApiUrl(path),
  login: (payload: LoginRequest) =>
    request<LoginResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  verifySession: () => request<SessionStatusResponse>("/api/v1/auth/me"),
  logout: () =>
    request<{ ok: boolean }>("/api/v1/auth/logout", {
      method: "POST",
    }),
  getHealth: () => request<HealthResponse>("/api/v1/health"),
  getReadiness: () => request<ReadinessResponse>("/api/v1/health/ready"),
  listProjects: () => request<ProjectSummary[]>("/api/v1/projects"),
  getOverview: () => request<DashboardOverview>("/api/v1/projects/overview"),
  getReportExportUrl: (jobId: string) => `${API_BASE}/api/v1/jobs/${jobId}/report/export`,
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
  createResourceSession: (project_name: string) =>
    request<ResourceSessionResponse>("/api/v1/resources/sessions", {
      method: "POST",
      body: JSON.stringify({ project_name }),
    }),
  uploadSessionFiles: async (sessionId: string, files: File[]): Promise<ResourceRecord[]> => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    const token = getStoredAuthToken();
    const res = await fetch(`${API_BASE}/api/v1/resources/sessions/${sessionId}/upload`, {
      method: "POST",
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
      body: fd,
    });
    if (!res.ok) {
      throw new Error((await res.text()) || `HTTP ${res.status}`);
    }
    return res.json() as Promise<ResourceRecord[]>;
  },
  processResourceSession: (sessionId: string, pdf_pages: Record<string, number[]> = {}) =>
    request<ResourceSessionResponse>(`/api/v1/resources/sessions/${sessionId}/process`, {
      method: "POST",
      body: JSON.stringify({ pdf_pages }),
    }),
  georeferenceResourceSession: (sessionId: string, target_bbox: [number, number, number, number]) =>
    request<ResourceSessionResponse>(`/api/v1/resources/sessions/${sessionId}/georeference`, {
      method: "POST",
      body: JSON.stringify({ target_bbox }),
    }),
  integrateResourceSession: (
    sessionId: string,
    confirmed: boolean,
    conflict_resolutions: Record<string, ConflictResolution>
  ) =>
    request<ResourceSessionResponse>(`/api/v1/resources/sessions/${sessionId}/integrate`, {
      method: "POST",
      body: JSON.stringify({ confirmed, conflict_resolutions }),
    }),
  generate3DFromSession: (sessionId: string) =>
    request<JobResponse>(`/api/v1/resources/sessions/${sessionId}/generate-3d`, {
      method: "POST",
    }),
  createReconstructionSession: (project_name: string, mode: ReconstructionMode) =>
    request<ReconstructionSessionResponse>("/api/v1/reconstruction/sessions", {
      method: "POST",
      body: JSON.stringify({ project_name, mode }),
    }),
  listReconstructionSessions: () =>
    request<ReconstructionSessionResponse[]>("/api/v1/reconstruction/sessions"),
  getReconstructionSession: (sessionId: string) =>
    request<ReconstructionSessionResponse>(`/api/v1/reconstruction/sessions/${sessionId}`),
  uploadReconstructionAssets: async (
    sessionId: string,
    role: "point_cloud" | "image" | "reference_geometry",
    files: File[]
  ): Promise<ReconstructionAssetRecord[]> => {
    const fd = new FormData();
    fd.append("role", role);
    files.forEach((f) => fd.append("files", f));
    const token = getStoredAuthToken();
    const res = await fetch(`${API_BASE}/api/v1/reconstruction/sessions/${sessionId}/upload`, {
      method: "POST",
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
      body: fd,
    });
    if (!res.ok) {
      throw new Error((await res.text()) || `HTTP ${res.status}`);
    }
    return res.json() as Promise<ReconstructionAssetRecord[]>;
  },
  runReconstruction: (sessionId: string, config: ReconstructionConfig) =>
    request<ReconstructionSessionResponse>(`/api/v1/reconstruction/sessions/${sessionId}/run`, {
      method: "POST",
      body: JSON.stringify(config),
    }),
  computeWalkingRoute: (startLonLat: [number, number], endLonLat: [number, number]) =>
    request<{ provider: string; distance_m: number; time_ms: number; coordinates: [number, number][] }>(
      "/api/v1/geo/route",
      {
        method: "POST",
        body: JSON.stringify({
          start_lon: startLonLat[0],
          start_lat: startLonLat[1],
          end_lon: endLonLat[0],
          end_lat: endLonLat[1],
          profile: "foot",
        }),
      }
    ),
};
