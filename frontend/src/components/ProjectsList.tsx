/**
 * Persistent project and job history panel with search, mode/status filters, storage KPIs, and 3D viewer launch.
 */
import { useMemo, useState } from "react";
import { Box, FolderKanban, HardDrive, Search } from "lucide-react";
import type { DashboardOverview, JobResponse } from "../types/api";
import { formatBytes } from "../utils/formatters";
import { Badge } from "./ui/Badge";
import { EmptyState } from "./ui/EmptyState";

interface Props {
  jobs: JobResponse[];
  selectedJobId: string | null;
  overview?: DashboardOverview | null;
  onSelectJob: (jobId: string) => void;
  onOpenViewer?: (jobId: string) => void;
}

const STATUS_TONE: Record<string, "teal" | "blue" | "amber" | "red" | "neutral"> = {
  completed: "teal",
  running: "blue",
  queued: "amber",
  failed: "red",
};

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
      {/* Overview KPIs */}
      {overview && (
        <div className="grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-5">
          <div className="studio-card p-3.5">
            <span className="text-slate-500">Total Projects</span>
            <p className="mt-1 text-lg font-semibold text-slate-900">{overview.total_projects}</p>
          </div>
          <div className="studio-card p-3.5">
            <span className="text-slate-500">Active Jobs</span>
            <p className="mt-1 text-lg font-semibold text-sky-700">{overview.active_jobs}</p>
          </div>
          <div className="studio-card p-3.5">
            <span className="text-slate-500">Completed Jobs</span>
            <p className="mt-1 text-lg font-semibold text-teal-700">{overview.completed_jobs}</p>
          </div>
          <div className="studio-card p-3.5">
            <span className="text-slate-500">Failed Jobs</span>
            <p className="mt-1 text-lg font-semibold text-rose-600">{overview.failed_jobs}</p>
          </div>
          <div className="studio-card p-3.5">
            <span className="flex items-center gap-1.5 text-slate-500">
              <HardDrive className="h-3.5 w-3.5 text-teal-700" />
              Object Storage
            </span>
            <p className="mt-1 text-sm font-semibold text-slate-900">
              {overview.storage?.object_count ?? 0} objs ({formatBytes(storageBytes)})
            </p>
          </div>
        </div>
      )}

      {/* Search & Filters */}
      <div className="studio-card flex flex-wrap items-center gap-2.5 p-3 text-xs">
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
          <input
            type="text"
            aria-label="Search projects"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search projects by name or job ID..."
            className="studio-input py-1.5 pl-8 text-xs"
          />
        </div>
        <select
          aria-label="Filter by mode"
          value={modeFilter}
          onChange={(e) => setModeFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700 focus:border-teal-600 focus:outline-none"
        >
          <option value="all">All Modes</option>
          <option value="without_resources">Location Search</option>
          <option value="with_resources">Uploaded Files</option>
        </select>
        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700 focus:border-teal-600 focus:outline-none"
        >
          <option value="all">All Statuses</option>
          <option value="completed">Completed</option>
          <option value="running">Running</option>
          <option value="queued">Queued</option>
          <option value="failed">Failed</option>
        </select>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          icon={<FolderKanban className="h-5 w-5" />}
          title={jobs.length === 0 ? "No projects yet" : "No matching projects"}
          description={
            jobs.length === 0
              ? "Create your first 3D digital twin from Location Search or Uploaded Files."
              : "Try clearing your search query or adjusting the mode/status filters."
          }
          action={
            jobs.length > 0 ? (
              <button
                type="button"
                onClick={() => {
                  setSearch("");
                  setModeFilter("all");
                  setStatusFilter("all");
                }}
                className="studio-btn-secondary text-xs"
              >
                Clear filters
              </button>
            ) : undefined
          }
        />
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
                    ? "border-teal-600 bg-teal-50/40 shadow-card"
                    : "border-slate-200 bg-white hover:border-slate-300 shadow-card"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5 text-sm font-medium text-slate-900">
                    <FolderKanban className="h-4 w-4 text-teal-700" />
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
                        className="studio-btn-primary py-1 px-2.5 text-[11px]"
                      >
                        <Box className="h-3 w-3" />
                        Open 3D
                      </button>
                    )}
                    <Badge tone={STATUS_TONE[job.status] ?? "neutral"} className="uppercase text-[11px]">
                      {job.status}
                    </Badge>
                  </div>
                </div>
                <p className="mt-1.5 text-xs text-slate-500">
                  {job.mode.replace("_", " ")} · {job.current_stage} ·{" "}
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
