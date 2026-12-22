/**
 * Root GeoTwin 3D Admin Dashboard application component.
 * Manages navigation between generation modes, project history, 2D map preview, quality reports, and the 3D viewer.
 */
import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Box,
  FileText,
  FolderKanban,
  Globe,
  Layers,
  Map as MapIcon,
  PlusCircle,
  Server,
} from "lucide-react";
import { apiClient } from "./api/client";
import { JobStatusPanel } from "./components/JobStatusPanel";
import { Map2DPreview } from "./components/Map2DPreview";
import { ProjectsList } from "./components/ProjectsList";
import { QualityReportPanel } from "./components/QualityReportPanel";
import { Viewer3DShell } from "./components/Viewer3DShell";
import { WithResourcesForm } from "./components/WithResourcesForm";
import { WithoutResourcesForm } from "./components/WithoutResourcesForm";
import { ReconstructionForm } from "./components/ReconstructionForm";
import type {
  DashboardOverview,
  HealthResponse,
  JobCreateRequest,
  JobResponse,
  UnifiedGeographicDataset,
} from "./types/api";

type Tab = "create" | "projects" | "status" | "map2d" | "quality" | "viewer";
type CreateMode = "with_resources" | "without_resources" | "reconstruction";

export default function App() {
  const urlParams = new URLSearchParams(window.location.search);
  const isStandaloneFp = urlParams.get("view") === "fp";
  const fpJobId = urlParams.get("jobId");
  const fpModelUrl = urlParams.get("modelUrl");
  const fpProjectName = urlParams.get("projectName");

  const [fpJob, setFpJob] = useState<JobResponse | null>(null);
  const [fpDataset, setFpDataset] = useState<UnifiedGeographicDataset | null>(null);

  const [activeTab, setActiveTab] = useState<Tab>("create");
  const [createMode, setCreateMode] = useState<CreateMode>("with_resources");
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
    apiClient
      .getHealth()
      .then((h) => {
        setHealth(h);
        setHealthError(false);
      })
      .catch(() => setHealthError(true));

    refreshJobs();
  }, [refreshJobs]);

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
  }, [selectedJob?.id, selectedJob?.status, selectedJob?.generation_manifest?.dataset_job_id, selectedJob?.model_url]);

  const handleCreateJob = async (payload: JobCreateRequest) => {
    setSubmitting(true);
    setSubmitError(null);
    try {
      const created = await apiClient.createJob(payload);
      setJobs((prev) => [created, ...prev]);
      setSelectedJobId(created.id);
      setActiveTab("status");
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to enqueue generation job");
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

  const navItems: { id: Tab; label: string; icon: typeof PlusCircle }[] = [
    { id: "create", label: "Create Digital Twin", icon: PlusCircle },
    { id: "projects", label: "Previous Projects", icon: FolderKanban },
    { id: "status", label: "Status & Logs", icon: Activity },
    { id: "map2d", label: "2D Map Preview", icon: MapIcon },
    { id: "quality", label: "Quality Reports", icon: FileText },
    { id: "viewer", label: "3D Viewer Shell", icon: Box },
  ];

  if (isStandaloneFp) {
    return (
      <div className="min-h-screen bg-slate-950 p-2 text-slate-100">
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

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col lg:flex-row">
      <aside className="w-full lg:w-64 border-b lg:border-b-0 lg:border-r border-slate-800 bg-slate-900/50 p-5 flex flex-col justify-between">
        <div>
          <div className="flex items-center gap-2.5 mb-6">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-cyan-500/15 border border-cyan-500/30">
              <Globe className="h-5 w-5 text-cyan-400" />
            </div>
            <div>
              <h1 className="text-sm font-bold tracking-tight text-white">GeoTwin 3D</h1>
              <p className="text-[11px] text-slate-400">Phase 3 3D Engine</p>
            </div>
          </div>

          <nav className="space-y-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = activeTab === item.id;
              if (isStandaloneFp) {
    return (
      <div className="min-h-screen bg-slate-950 p-2 text-slate-100">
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

  return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveTab(item.id)}
                  className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                    active
                      ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                      : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-200"
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        <div className="mt-6 rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs">
          <div className="flex items-center gap-2 font-medium text-slate-300">
            <Server className="h-3.5 w-3.5 text-cyan-400" />
            <span>Backend API</span>
          </div>
          {health ? (
            <p className="mt-1 text-emerald-400">Connected ({health.version})</p>
          ) : healthError ? (
            <p className="mt-1 text-rose-400">API unreachable</p>
          ) : (
            <p className="mt-1 text-slate-500">Checking...</p>
          )}
        </div>
      </aside>

      <main className="flex-1 p-6 lg:p-8 max-w-6xl">
        {activeTab === "create" && (
          <div className="space-y-6">
            <div>
              <h2 className="text-xl font-bold text-white">Create New Digital Twin</h2>
              <p className="mt-1 text-sm text-slate-400">
                Choose a generation mode. Both modes feed the same unified geospatial and 3D engine.
              </p>
            </div>

            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900 p-1">
              <button
                type="button"
                onClick={() => setCreateMode("with_resources")}
                className={`flex items-center gap-2 rounded-md px-4 py-2 text-sm font-medium transition ${
                  createMode === "with_resources"
                    ? "bg-cyan-600 text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Layers className="h-4 w-4" />
                Mode A — With Resources
              </button>
              <button
                type="button"
                onClick={() => setCreateMode("without_resources")}
                className={`flex items-center gap-2 rounded-md px-4 py-2 text-sm font-medium transition ${
                  createMode === "without_resources"
                    ? "bg-cyan-600 text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Globe className="h-4 w-4" />
                Mode B — Without Resources
              </button>
              <button
                type="button"
                onClick={() => setCreateMode("reconstruction")}
                className={`flex items-center gap-2 rounded-md px-4 py-2 text-sm font-medium transition ${
                  createMode === "reconstruction"
                    ? "bg-cyan-600 text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Box className="h-4 w-4" />
                Phase 5 — LiDAR & Photogrammetry
              </button>
            </div>

            {submitError && (
              <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
                {submitError}
              </div>
            )}

            <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-6">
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
          <div className="space-y-4">
            <h2 className="text-xl font-bold text-white">Previous Projects & Overview</h2>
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
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-xl font-bold text-white">Generation Status & Processing Logs</h2>
              {selectedJob &&
                selectedJob.status === "completed" &&
                selectedJob.mode === "without_resources" &&
                !selectedJob.model_url && (
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => handleGenerate3D(selectedJob.id)}
                    className="inline-flex items-center gap-2 rounded-lg bg-cyan-600 px-4 py-2 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-40"
                  >
                    <Box className="h-4 w-4" />
                    Generate 3D Digital Twin
                  </button>
                )}
              {selectedJob?.model_url && (
                <button
                  type="button"
                  onClick={() => setActiveTab("viewer")}
                  className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500"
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
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-xl font-bold text-white">2D Map Preview (Acquired OSM & Terrain)</h2>
              {selectedJob && selectedJob.status === "completed" && dataset && (
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => handleGenerate3D(selectedJob.id)}
                  className="inline-flex items-center gap-2 rounded-lg bg-cyan-600 px-4 py-2 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-40"
                >
                  <Box className="h-4 w-4" />
                  Generate 3D Digital Twin
                </button>
              )}
            </div>
            {dataset ? (
              <div className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-4 text-xs">
                  <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
                    <span className="text-slate-400">Buildings</span>
                    <p className="mt-1 text-lg font-semibold text-slate-100">
                      {dataset.validation_stats.buildings_count}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
                    <span className="text-slate-400">Roads & Paths</span>
                    <p className="mt-1 text-lg font-semibold text-slate-100">
                      {dataset.validation_stats.roads_count} ({dataset.validation_stats.total_road_length_m.toFixed(0)} m)
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
                    <span className="text-slate-400">Normalized CRS</span>
                    <p className="mt-1 text-lg font-semibold text-cyan-300">{dataset.normalized_crs}</p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
                    <span className="text-slate-400">Terrain</span>
                    <p className="mt-1 text-xs font-medium text-slate-200">
                      {dataset.terrain?.status === "available"
                        ? `${dataset.terrain.min_elevation_m}–${dataset.terrain.max_elevation_m} m (${dataset.terrain.resolution_m}m)`
                        : "Unavailable"}
                    </p>
                  </div>
                </div>
                <Map2DPreview bbox={dataset.aoi_bbox} dataset={dataset} heightClass="h-[460px]" />
              </div>
            ) : (
              <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 text-sm text-slate-400">
                {datasetError || "Complete a Mode B (Without Resources) acquisition job to inspect the real 2D map preview."}
              </div>
            )}
          </div>
        )}

        {activeTab === "quality" && (
          <div className="space-y-4">
            <h2 className="text-xl font-bold text-white">Quality Reports</h2>
            <QualityReportPanel report={selectedJob?.quality_report} jobId={selectedJob?.id} />
          </div>
        )}

        {activeTab === "viewer" && (
          <div className="space-y-4">
            <h2 className="text-xl font-bold text-white">3D Digital Twin Viewer</h2>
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
