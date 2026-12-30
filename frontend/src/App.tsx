/**
 * Root GeoTwin 3D Application.
 * - "/" (and any non-/admin path): Public Showcase & Landing Page.
 * - "/admin": Authenticated Admin Studio for generating, inspecting, and managing 3D digital twins.
 * - "?view=fp": Standalone First-Person 3D walkthrough tab.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  ArrowLeft,
  Box,
  FileText,
  FolderKanban,
  Globe,
  Layers,
  LogOut,
  Map as MapIcon,
  MapPin,
  PlusCircle,
  Scan,
} from "lucide-react";
import {
  apiClient,
  clearStoredAuthToken,
  getStoredAuthToken,
  setStoredAuthToken,
} from "./api/client";
import { AdminLogin } from "./components/AdminLogin";
import { JobStatusPanel } from "./components/JobStatusPanel";
import { Map2DPreview } from "./components/Map2DPreview";
import { ProjectsList } from "./components/ProjectsList";
import { PublicLanding } from "./components/PublicLanding";
import { QualityReportPanel } from "./components/QualityReportPanel";
import { ReconstructionForm } from "./components/ReconstructionForm";
import { Viewer3DShell } from "./components/Viewer3DShell";
import { WithResourcesForm } from "./components/WithResourcesForm";
import { WithoutResourcesForm } from "./components/WithoutResourcesForm";
import type {
  AuthUser,
  DashboardOverview,
  HealthResponse,
  JobCreateRequest,
  JobResponse,
  UnifiedGeographicDataset,
} from "./types/api";

type Tab = "create" | "projects" | "status" | "map2d" | "quality" | "viewer";
type CreateMode = "with_resources" | "without_resources" | "reconstruction";

function isAdminPath(pathname: string): boolean {
  return pathname === "/admin" || pathname.startsWith("/admin/");
}

function isSsoCallbackPath(pathname: string): boolean {
  return pathname === "/admin/auth/callback";
}

export default function App() {
  const urlParams = new URLSearchParams(window.location.search);
  const isStandaloneFp = urlParams.get("view") === "fp";
  const fpJobId = urlParams.get("jobId");
  const fpModelUrl = urlParams.get("modelUrl");
  const fpProjectName = urlParams.get("projectName");

  const [pathname, setPathname] = useState<string>(window.location.pathname);
  const inAdmin = isAdminPath(pathname);
  const inSsoCallback = isSsoCallbackPath(pathname);

  const [authUser, setAuthUser] = useState<AuthUser | null>(null);
  const [authChecking, setAuthChecking] = useState<boolean>(() =>
    Boolean(
      isAdminPath(window.location.pathname) &&
        !isSsoCallbackPath(window.location.pathname) &&
        getStoredAuthToken()
    )
  );
  const [ssoExchanging, setSsoExchanging] = useState<boolean>(() =>
    isSsoCallbackPath(window.location.pathname)
  );
  const [ssoError, setSsoError] = useState<string | null>(null);
  const handledSsoCodeRef = useRef<string | null>(null);

  const [publicPreviewProject, setPublicPreviewProject] = useState<JobResponse | null>(null);

  const [fpJob, setFpJob] = useState<JobResponse | null>(null);
  const [fpDataset, setFpDataset] = useState<UnifiedGeographicDataset | null>(null);

  const [activeTab, setActiveTab] = useState<Tab>("create");
  const [createMode, setCreateMode] = useState<CreateMode>("without_resources");
  const [reconViewerModel, setReconViewerModel] = useState<{ url: string; name: string } | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState(false);
  const [jobs, setJobs] = useState<JobResponse[]>([]);
  const [overview, setOverview] = useState<DashboardOverview | null>(null);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [dataset, setDataset] = useState<UnifiedGeographicDataset | null>(null);
  const [datasetError, setDatasetError] = useState<string | null>(null);

  const selectedJob = jobs.find((j) => j.id === selectedJobId) ?? jobs[0] ?? null;

  const navigateTo = useCallback((nextPath: string) => {
    if (window.location.pathname !== nextPath) {
      window.history.pushState({}, "", nextPath);
    }
    setPathname(nextPath);
  }, []);

  useEffect(() => {
    const handlePopState = () => setPathname(window.location.pathname);
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  useEffect(() => {
    if (isStandaloneFp) {
      document.title = `${fpProjectName || "First-Person Explorer"} — GeoTwin 3D`;
    } else if (inAdmin) {
      document.title = authUser ? "Admin Studio — GeoTwin 3D" : "Admin Sign In — GeoTwin 3D";
    } else {
      document.title = "GeoTwin 3D — Spatial Digital Twin Studio";
    }
  }, [inAdmin, authUser, isStandaloneFp, fpProjectName]);

  useEffect(() => {
    if (!publicPreviewProject) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setPublicPreviewProject(null);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [publicPreviewProject]);

  // Complete Microsoft SSO callback (/admin/auth/callback?code=... or ?error=...)
  useEffect(() => {
    if (!inSsoCallback) return;
    const params = new URLSearchParams(window.location.search);
    const code = params.get("code");
    const errCode = params.get("error");

    if (errCode || !code) {
      const msg =
        errCode === "access_denied"
          ? "Your Microsoft account is not authorized to access GeoTwin Admin."
          : "Microsoft single sign-on failed. Please try again.";
      setSsoError(msg);
      setSsoExchanging(false);
      setAuthChecking(false);
      window.history.replaceState({}, "", "/admin");
      setPathname("/admin");
      return;
    }

    if (handledSsoCodeRef.current === code) return;
    handledSsoCodeRef.current = code;
    setSsoExchanging(true);

    apiClient
      .exchangeSsoCode(code)
      .then((res) => {
        setStoredAuthToken(res.access_token);
        setAuthUser(res.user);
        setSsoError(null);
      })
      .catch(() => {
        clearStoredAuthToken();
        setAuthUser(null);
        setSsoError("Microsoft single sign-on failed or expired. Please try again.");
      })
      .finally(() => {
        setSsoExchanging(false);
        setAuthChecking(false);
        window.history.replaceState({}, "", "/admin");
        setPathname("/admin");
      });
  }, [inSsoCallback]);

  // Verify existing session token when entering /admin
  useEffect(() => {
    if (!inAdmin || inSsoCallback) return;
    const token = getStoredAuthToken();
    if (!token) {
      setAuthUser(null);
      setAuthChecking(false);
      return;
    }
    setAuthChecking(true);
    apiClient
      .verifySession()
      .then((res) => {
        setAuthUser({
          username: res.username,
          role: res.role,
          email: res.email ?? null,
          auth_provider: res.auth_provider ?? "password",
        });
      })
      .catch(() => {
        clearStoredAuthToken();
        setAuthUser(null);
      })
      .finally(() => setAuthChecking(false));
  }, [inAdmin, inSsoCallback]);

  const refreshJobs = useCallback(async () => {
    try {
      const [list, ov] = await Promise.all([
        apiClient.listJobs(),
        apiClient.getOverview().catch(() => null),
      ]);
      setJobs(list);
      if (ov) setOverview(ov);
    } catch {
      // Backend may be offline during isolated frontend preview
    }
  }, []);

  useEffect(() => {
    if (!inAdmin || !authUser) return;
    apiClient
      .getHealth()
      .then((h) => {
        setHealth(h);
        setHealthError(false);
      })
      .catch(() => setHealthError(true));

    refreshJobs();
  }, [inAdmin, authUser, refreshJobs]);

  // Standalone First-Person tab loader (?view=fp&jobId=...&modelUrl=...)
  useEffect(() => {
    if (!isStandaloneFp || !fpJobId) return;
    apiClient
      .getJob(fpJobId)
      .then((job) => {
        setFpJob(job);
        const dsJobId = job.generation_manifest?.dataset_job_id ?? job.id;
        return apiClient.getJobDataset(dsJobId).then(setFpDataset).catch(() => {});
      })
      .catch(() => {});
  }, [isStandaloneFp, fpJobId]);

  useEffect(() => {
    if (!selectedJob || (selectedJob.status !== "queued" && selectedJob.status !== "running")) {
      return;
    }
    const timer = setInterval(async () => {
      try {
        const updated = await apiClient.getJob(selectedJob.id);
        setJobs((prev) => prev.map((j) => (j.id === updated.id ? updated : j)));
      } catch {
        // ignore transient poll errors
      }
    }, 300);
    return () => clearInterval(timer);
  }, [selectedJob]);

  useEffect(() => {
    setDataset(null);
    setDatasetError(null);
    if (!selectedJob || selectedJob.status !== "completed") {
      return;
    }
    const targetDatasetJobId = selectedJob.generation_manifest?.dataset_job_id ?? selectedJob.id;
    apiClient
      .getJobDataset(targetDatasetJobId)
      .then((ds) => setDataset(ds))
      .catch((err) => {
        if (!selectedJob.model_url) {
          setDatasetError(err instanceof Error ? err.message : "Could not load dataset");
        }
      });
  }, [
    selectedJob?.id,
    selectedJob?.status,
    selectedJob?.generation_manifest?.dataset_job_id,
    selectedJob?.model_url,
  ]);

  const handleCreateJob = async (payload: JobCreateRequest) => {
    setSubmitting(true);
    setSubmitError(null);
    try {
      const created = await apiClient.createJob(payload);
      setJobs((prev) => [created, ...prev]);
      setSelectedJobId(created.id);
      setActiveTab("status");
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to start generation job");
    } finally {
      setSubmitting(false);
    }
  };

  const handleRetryJob = async (jobId: string) => {
    try {
      const retried = await apiClient.retryJob(jobId);
      setJobs((prev) => prev.map((j) => (j.id === retried.id ? retried : j)));
    } catch {
      // ignore
    }
  };

  const handleGenerate3D = async (datasetJobId: string) => {
    setSubmitting(true);
    setSubmitError(null);
    try {
      const genJob = await apiClient.generate3D(datasetJobId);
      setJobs((prev) => [genJob, ...prev]);
      setSelectedJobId(genJob.id);
      setActiveTab("status");
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to start 3D generation");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSignOut = async () => {
    try {
      await apiClient.logout();
    } catch {
      // ignore
    }
    clearStoredAuthToken();
    setAuthUser(null);
  };

  if (isStandaloneFp) {
    return (
      <div className="min-h-screen bg-[#F6F7F9] p-2 text-slate-900">
        <Viewer3DShell
          modelUrl={fpJob?.model_url ?? fpModelUrl}
          projectName={fpJob?.project_name ?? fpProjectName}
          jobId={fpJobId}
          manifest={fpJob?.generation_manifest ?? null}
          dataset={fpDataset}
          jobStatus={fpJob?.status ?? "completed"}
          initialCameraMode="first_person"
          fullPage
        />
      </div>
    );
  }

  // Public route ("/") — never exposes the admin studio
  if (!inAdmin) {
    if (publicPreviewProject) {
      return (
        <div className="min-h-screen bg-[#F6F7F9] text-slate-900">
          <header className="border-b border-slate-200 bg-white px-6 py-3 flex items-center justify-between">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setPublicPreviewProject(null)}
                className="studio-btn-secondary text-xs py-1.5"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                Back to Gallery
              </button>
              <span className="text-sm font-semibold text-slate-900">
                {publicPreviewProject.project_name}
              </span>
            </div>
            <button
              type="button"
              onClick={() => {
                setPublicPreviewProject(null);
                navigateTo("/admin");
              }}
              className="studio-btn-primary text-xs py-1.5"
            >
              Open Admin Console
            </button>
          </header>
          <main className="mx-auto max-w-6xl p-6">
            <Viewer3DShell
              modelUrl={publicPreviewProject.model_url}
              projectName={publicPreviewProject.project_name}
              jobId={publicPreviewProject.id}
              manifest={publicPreviewProject.generation_manifest ?? null}
              jobStatus={publicPreviewProject.status}
            />
          </main>
        </div>
      );
    }

    return (
      <PublicLanding
        onOpenAdmin={() => navigateTo("/admin")}
        onPreviewProject={(project) => setPublicPreviewProject(project)}
      />
    );
  }

  // /admin/auth/callback — exchanging one-time SSO handoff code
  if (inSsoCallback || ssoExchanging) {
    return (
      <div className="min-h-screen bg-[#F6F7F9] flex items-center justify-center text-sm text-slate-500">
        Completing Microsoft sign-in...
      </div>
    );
  }

  // /admin route — verify session or show login screen
  if (authChecking) {
    return (
      <div className="min-h-screen bg-[#F6F7F9] flex items-center justify-center text-sm text-slate-500">
        Verifying admin session...
      </div>
    );
  }

  if (!authUser) {
    return (
      <AdminLogin
        initialError={ssoError}
        onSuccess={(user) => {
          setSsoError(null);
          setAuthUser(user);
        }}
        onBackToPublic={() => {
          setSsoError(null);
          navigateTo("/");
        }}
      />
    );
  }

  const navItems: { id: Tab; label: string; icon: typeof PlusCircle }[] = [
    { id: "create", label: "New Twin", icon: PlusCircle },
    { id: "projects", label: "Projects", icon: FolderKanban },
    { id: "status", label: "Activity & Logs", icon: Activity },
    { id: "map2d", label: "2D Map", icon: MapIcon },
    { id: "quality", label: "Quality Check", icon: FileText },
    { id: "viewer", label: "3D Viewer", icon: Box },
  ];

  return (
    <div className="min-h-screen bg-[#F6F7F9] text-slate-900 flex flex-col lg:flex-row">
      {/* Left Studio Navigation Rail */}
      <aside className="w-full lg:w-60 shrink-0 border-b lg:border-b-0 lg:border-r border-slate-200 bg-white p-4 flex flex-col justify-between">
        <div>
          <div className="flex items-center justify-between gap-2 px-1.5 pb-4 mb-3 border-b border-slate-100">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-teal-700 text-white">
                <MapPin className="h-4 w-4" />
              </div>
              <div>
                <h1 className="text-sm font-semibold tracking-tight text-slate-900">GeoTwin</h1>
                <p className="text-[11px] text-slate-500">Admin Studio</p>
              </div>
            </div>
          </div>

          <nav className="space-y-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-current={active ? "page" : undefined}
                  onClick={() => setActiveTab(item.id)}
                  className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                    active
                      ? "bg-teal-50 text-teal-800"
                      : "text-slate-600 hover:bg-slate-100/80 hover:text-slate-900"
                  }`}
                >
                  <Icon className={`h-4 w-4 ${active ? "text-teal-700" : "text-slate-400"}`} />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        <div className="mt-6 space-y-2.5 border-t border-slate-100 pt-4">
          <div className="flex items-center justify-between px-1.5 text-xs">
            <span className="text-slate-500">API Status</span>
            {health ? (
              <span className="inline-flex items-center gap-1.5 font-medium text-teal-700">
                <span className="h-1.5 w-1.5 rounded-full bg-teal-600" />
                Online
              </span>
            ) : healthError ? (
              <span className="inline-flex items-center gap-1.5 font-medium text-rose-600">
                <span className="h-1.5 w-1.5 rounded-full bg-rose-500" />
                Offline
              </span>
            ) : (
              <span className="text-slate-400">Checking...</span>
            )}
          </div>

          <div className="flex items-center justify-between rounded-lg bg-slate-50 border border-slate-200/80 px-2.5 py-2">
            <div className="min-w-0">
              <p className="text-xs font-medium text-slate-800 truncate">
                {authUser.email || authUser.username}
              </p>
              <p className="text-[11px] text-slate-400 capitalize">
                {authUser.auth_provider === "microsoft"
                  ? `${authUser.role} · Microsoft SSO`
                  : authUser.role}
              </p>
            </div>
            <button
              type="button"
              onClick={handleSignOut}
              title="Sign out"
              className="rounded-md p-1.5 text-slate-500 hover:bg-white hover:text-slate-900 transition"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 p-5 sm:p-8 max-w-6xl">
        {activeTab === "create" && (
          <div className="space-y-6">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <h2 className="text-xl font-semibold tracking-tight text-slate-900">
                  Create Digital Twin
                </h2>
                <p className="mt-1 text-sm text-slate-500">
                  Start from uploaded site files, a location search, or a 3D point-cloud scan.
                </p>
              </div>
            </div>

            <div className="inline-flex flex-wrap rounded-xl border border-slate-200 bg-white p-1 shadow-card">
              <button
                type="button"
                onClick={() => setCreateMode("with_resources")}
                className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition ${
                  createMode === "with_resources"
                    ? "bg-teal-700 text-white shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <Layers className="h-4 w-4" />
                From Files (GIS / PDF / Image)
              </button>
              <button
                type="button"
                onClick={() => setCreateMode("without_resources")}
                className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition ${
                  createMode === "without_resources"
                    ? "bg-teal-700 text-white shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <Globe className="h-4 w-4" />
                From Location Search
              </button>
              <button
                type="button"
                onClick={() => setCreateMode("reconstruction")}
                className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition ${
                  createMode === "reconstruction"
                    ? "bg-teal-700 text-white shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <Scan className="h-4 w-4" />
                3D Scan (LiDAR / Photos)
              </button>
            </div>

            {submitError && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
                {submitError}
              </div>
            )}

            <div className="studio-card p-6">
              {createMode === "with_resources" ? (
                <WithResourcesForm
                  onJobStarted={(genJob) => {
                    setReconViewerModel(null);
                    setJobs((prev) => [genJob, ...prev]);
                    setSelectedJobId(genJob.id);
                    setActiveTab("status");
                  }}
                />
              ) : createMode === "without_resources" ? (
                <WithoutResourcesForm onSubmit={handleCreateJob} submitting={submitting} />
              ) : (
                <ReconstructionForm
                  onOpenViewer={(url, name) => {
                    setReconViewerModel({ url, name });
                    setActiveTab("viewer");
                  }}
                />
              )}
            </div>
          </div>
        )}

        {activeTab === "projects" && (
          <div className="space-y-5">
            <div>
              <h2 className="text-xl font-semibold tracking-tight text-slate-900">Projects</h2>
              <p className="mt-1 text-sm text-slate-500">
                Browse generated environments, inspect status, or open scenes in 3D.
              </p>
            </div>
            <ProjectsList
              jobs={jobs}
              selectedJobId={selectedJob?.id ?? null}
              overview={overview}
              onSelectJob={(id) => {
                setSelectedJobId(id);
                setActiveTab("status");
              }}
              onOpenViewer={(id) => {
                setReconViewerModel(null);
                setSelectedJobId(id);
                setActiveTab("viewer");
              }}
            />
          </div>
        )}

        {activeTab === "status" && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-xl font-semibold tracking-tight text-slate-900">
                  Activity &amp; Logs
                </h2>
                <p className="mt-1 text-sm text-slate-500">
                  Live pipeline progress and processing diagnostics.
                </p>
              </div>
              {selectedJob &&
                selectedJob.status === "completed" &&
                selectedJob.mode === "without_resources" &&
                !selectedJob.model_url && (
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => handleGenerate3D(selectedJob.id)}
                    className="studio-btn-primary text-xs"
                  >
                    <Box className="h-4 w-4" />
                    Generate 3D Model
                  </button>
                )}
              {selectedJob?.model_url && (
                <button
                  type="button"
                  onClick={() => setActiveTab("viewer")}
                  className="studio-btn-primary text-xs"
                >
                  <Box className="h-4 w-4" />
                  Open in 3D Viewer
                </button>
              )}
            </div>
            <JobStatusPanel job={selectedJob} onRetry={handleRetryJob} />
          </div>
        )}

        {activeTab === "map2d" && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-xl font-semibold tracking-tight text-slate-900">2D Map</h2>
                <p className="mt-1 text-sm text-slate-500">
                  Inspect acquired footprints, roads, and elevation coverage before 3D export.
                </p>
              </div>
              {selectedJob && selectedJob.status === "completed" && dataset && (
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => handleGenerate3D(selectedJob.id)}
                  className="studio-btn-primary text-xs"
                >
                  <Box className="h-4 w-4" />
                  Generate 3D Model
                </button>
              )}
            </div>
            {dataset ? (
              <div className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-4 text-xs">
                  <div className="studio-card p-3.5">
                    <span className="text-slate-500">Buildings</span>
                    <p className="mt-1 text-lg font-semibold text-slate-900">
                      {dataset.validation_stats.buildings_count}
                    </p>
                  </div>
                  <div className="studio-card p-3.5">
                    <span className="text-slate-500">Roads &amp; Paths</span>
                    <p className="mt-1 text-lg font-semibold text-slate-900">
                      {dataset.validation_stats.roads_count} (
                      {dataset.validation_stats.total_road_length_m.toFixed(0)} m)
                    </p>
                  </div>
                  <div className="studio-card p-3.5">
                    <span className="text-slate-500">Projected CRS</span>
                    <p className="mt-1 text-lg font-semibold font-mono text-teal-700">
                      {dataset.normalized_crs}
                    </p>
                  </div>
                  <div className="studio-card p-3.5">
                    <span className="text-slate-500">Terrain</span>
                    <p className="mt-1 text-xs font-medium text-slate-700">
                      {dataset.terrain?.status === "available"
                        ? `${dataset.terrain.min_elevation_m}–${dataset.terrain.max_elevation_m} m (${dataset.terrain.resolution_m}m)`
                        : "Flat ground fallback"}
                    </p>
                  </div>
                </div>
                <Map2DPreview bbox={dataset.aoi_bbox} dataset={dataset} heightClass="h-[460px]" />
              </div>
            ) : (
              <div className="studio-card p-6 text-sm text-slate-500">
                {datasetError ||
                  "Run a Location Search job to inspect the 2D footprints and terrain preview."}
              </div>
            )}
          </div>
        )}

        {activeTab === "quality" && (
          <div className="space-y-5">
            <div>
              <h2 className="text-xl font-semibold tracking-tight text-slate-900">
                Quality Check
              </h2>
              <p className="mt-1 text-sm text-slate-500">
                Geometry completeness, height coverage, and export validation metrics.
              </p>
            </div>
            <QualityReportPanel report={selectedJob?.quality_report} jobId={selectedJob?.id} />
          </div>
        )}

        {activeTab === "viewer" && (
          <div className="space-y-5">
            <div>
              <h2 className="text-xl font-semibold tracking-tight text-slate-900">3D Viewer</h2>
              <p className="mt-1 text-sm text-slate-500">
                Orbit inspection, street-level walkthroughs, and route planning.
              </p>
            </div>
            <Viewer3DShell
              modelUrl={reconViewerModel?.url ?? selectedJob?.model_url}
              projectName={reconViewerModel?.name ?? selectedJob?.project_name}
              jobId={reconViewerModel ? null : selectedJob?.id}
              manifest={reconViewerModel ? null : selectedJob?.generation_manifest}
              dataset={reconViewerModel ? null : dataset}
              jobStatus={reconViewerModel ? "completed" : selectedJob?.status}
            />
          </div>
        )}
      </main>
    </div>
  );
}
