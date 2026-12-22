/**
 * Persistent project and job history panel with search, mode/status filters, storage KPIs, and 3D viewer launch.
 */
import { useMemo, useState } from "react";
import { Box, FolderKanban, HardDrive, Search } from "lucide-react";
import type { DashboardOverview, JobResponse } from "../types/api";

interface Props {
  jobs: JobResponse[];
  selectedJobId: string | null;
  overview?: DashboardOverview | null;
  onSelectJob: (jobId: string) => void;
  onOpenViewer?: (jobId: string) => void;
}

/**
 * Phase 7 Project & Job History Dashboard:
 * Shows persistent overview KPIs, RustFS storage stats, search/mode/status filters,
 * and direct access to logs and generated 3D models.
 */
export function ProjectsList({ jobs, selectedJobId, overview, onSelectJob, onOpenViewer }: Props) {
  const [search, setSearch] = useState("");
  const [modeFilter, setModeFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return jobs.filter((job) => {
      if (modeFilter !== "all" && job.mode !== modeFilter) return false;
      if (statusFilter !== "all" && job.status !== statusFilter) return false;
      if (q && !job.project_name.toLowerCase().includes(q) && !job.id.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });
  }, [jobs, search, modeFilter, statusFilter]);

  const storageBytes = overview?.storage?.total_bytes ?? 0;

  return (
    <div className="space-y-4">
      {/* Persistent Overview KPIs */}
      {overview && (
        <div className="grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-5">
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
            <span className="text-slate-400">Total Projects</span>
            <p className="mt-1 text-lg font-bold text-white">{overview.total_projects}</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
            <span className="text-slate-400">Active Jobs</span>
            <p className="mt-1 text-lg font-bold text-cyan-300">{overview.active_jobs}</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
            <span className="text-slate-400">Completed Jobs</span>
            <p className="mt-1 text-lg font-bold text-emerald-400">{overview.completed_jobs}</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
            <span className="text-slate-400">Failed Jobs</span>
            <p className="mt-1 text-lg font-bold text-rose-400">{overview.failed_jobs}</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
            <span className="flex items-center gap-1 text-slate-400">
              <HardDrive className="h-3.5 w-3.5 text-cyan-400" />
              RustFS Storage
            </span>
            <p className="mt-1 text-sm font-bold text-slate-100">
              {overview.storage?.object_count ?? 0} objs ({(storageBytes / (1024 * 1024)).toFixed(1)} MB)
            </p>
          </div>
        </div>
      )}

      {/* Search & Filters */}
      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/60 p-3 text-xs">
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search projects by name or job ID..."
            className="w-full rounded-lg border border-slate-700 bg-slate-950 py-1.5 pl-8 pr-3 text-xs text-white placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
        </div>
        <select
          value={modeFilter}
          onChange={(e) => setModeFilter(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
        >
          <option value="all">All Modes</option>
          <option value="without_resources">Without Resources</option>
          <option value="with_resources">With Resources</option>
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
        >
          <option value="all">All Statuses</option>
          <option value="completed">Completed</option>
          <option value="running">Running</option>
          <option value="queued">Queued</option>
          <option value="failed">Failed</option>
        </select>
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 text-sm text-slate-400">
          {jobs.length === 0
            ? "No projects or generation jobs created yet."
            : "No projects match the current search or filter."}
        </div>
      ) : (
        <div className="space-y-2.5">
          {filtered.map((job) => {
            const selected = job.id === selectedJobId;
            return (
              <div
                key={job.id}
                onClick={() => onSelectJob(job.id)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => e.key === "Enter" && onSelectJob(job.id)}
                className={`w-full cursor-pointer rounded-xl border p-4 text-left transition ${
                  selected
                    ? "border-cyan-500/60 bg-cyan-500/10"
                    : "border-slate-800 bg-slate-900/60 hover:border-slate-700"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-sm font-medium text-slate-100">
                    <FolderKanban className="h-4 w-4 text-cyan-400" />
                    <span>{job.project_name}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    {job.model_url && onOpenViewer && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onOpenViewer(job.id);
                        }}
                        className="inline-flex items-center gap-1 rounded-md bg-emerald-600/80 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-500"
                      >
                        <Box className="h-3 w-3" />
                        Open 3D
                      </button>
                    )}
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] uppercase text-slate-300">
                      {job.status}
                    </span>
                  </div>
                </div>
                <p className="mt-1 text-xs text-slate-400">
                  Mode: {job.mode.replace("_", " ")} • Stage: {job.current_stage} •{" "}
                  {new Date(job.created_at).toLocaleString()}
                </p>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
