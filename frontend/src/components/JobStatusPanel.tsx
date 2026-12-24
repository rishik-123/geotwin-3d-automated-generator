/**
 * Displays live pipeline stage progress, execution logs, error details, and retry controls for a generation job.
 */
import { useMemo, useState } from "react";
import { Activity, AlertCircle, CheckCircle2, Clock, Loader2, RotateCcw } from "lucide-react";
import type { JobResponse } from "../types/api";
import { Badge } from "./ui/Badge";
import { EmptyState } from "./ui/EmptyState";

interface Props {
  job: JobResponse | null;
  onRetry?: (jobId: string) => Promise<void>;
}

const STATUS_TONE: Record<JobResponse["status"], "neutral" | "blue" | "teal" | "red"> = {
  queued: "neutral",
  running: "blue",
  completed: "teal",
  failed: "red",
};

export function JobStatusPanel({ job, onRetry }: Props) {
  const [levelFilter, setLevelFilter] = useState<string>("all");
  const [stageFilter, setStageFilter] = useState<string>("");

  const filteredLogs = useMemo(() => {
    if (!job) return [];
    const st = stageFilter.trim().toLowerCase();
    return job.logs.filter((entry) => {
      if (levelFilter !== "all" && entry.level !== levelFilter) return false;
      if (st && !entry.stage.toLowerCase().includes(st) && !entry.message.toLowerCase().includes(st)) {
        return false;
      }
      return true;
    });
  }, [job, levelFilter, stageFilter]);

  if (!job) {
    return (
      <EmptyState
        icon={<Activity className="h-5 w-5" />}
        title="No job selected"
        description="Start a build from New Twin or pick an existing project to inspect live stages and logs."
      />
    );
  }

  return (
    <div className="space-y-4">
      <div className="studio-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-base font-semibold text-slate-900">{job.project_name}</h3>
            <p className="mt-0.5 text-xs text-slate-500">
              Job <code className="font-mono text-slate-700">{job.id}</code> · {job.mode.replace("_", " ")}
              {typeof job.retry_count === "number" && job.retry_count > 0 && ` · Retries: ${job.retry_count}`}
            </p>
          </div>
          <Badge tone={STATUS_TONE[job.status]} className="px-2.5 py-1 uppercase text-[11px]">
            {job.status === "queued" && <Clock className="h-3.5 w-3.5" />}
            {job.status === "running" && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            {job.status === "completed" && <CheckCircle2 className="h-3.5 w-3.5" />}
            {job.status === "failed" && <AlertCircle className="h-3.5 w-3.5" />}
            {job.status}
          </Badge>
        </div>

        <div className="mt-4">
          <div className="mb-1.5 flex items-center justify-between text-xs font-medium text-slate-600">
            <span>{job.current_stage}</span>
            <span className="font-mono">{job.progress_percent}%</span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
            <div
              className={`h-full transition-all duration-300 ${
                job.status === "failed" ? "bg-rose-600" : "bg-teal-600"
              }`}
              style={{ width: `${job.progress_percent}%` }}
            />
          </div>
        </div>

        {job.error_message && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700">
            <span>{job.error_message}</span>
            {job.status === "failed" && onRetry && (
              <button
                type="button"
                onClick={() => onRetry(job.id)}
                className="inline-flex items-center gap-1 rounded-md bg-rose-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-rose-700"
              >
                <RotateCcw className="h-3 w-3" />
                Retry Job
              </button>
            )}
          </div>
        )}
      </div>

      <div className="studio-card p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <Activity className="h-4 w-4 text-teal-700" />
            <span>Processing Logs ({filteredLogs.length})</span>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <input
              type="text"
              value={stageFilter}
              onChange={(e) => setStageFilter(e.target.value)}
              placeholder="Filter stage or text..."
              className="studio-input w-44 py-1 text-xs"
            />
            <select
              value={levelFilter}
              onChange={(e) => setLevelFilter(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-700 focus:border-teal-600 focus:outline-none"
            >
              <option value="all">All Levels</option>
              <option value="info">Info</option>
              <option value="warning">Warning</option>
              <option value="error">Error</option>
            </select>
          </div>
        </div>
        <div className="max-h-64 space-y-2 overflow-y-auto font-mono text-xs">
          {filteredLogs.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 px-4 py-6 text-center font-sans text-slate-500">
              <p>No log entries match the current filter.</p>
              {job.logs.length > 0 && (
                <button
                  type="button"
                  onClick={() => {
                    setLevelFilter("all");
                    setStageFilter("");
                  }}
                  className="mt-2 studio-btn-secondary py-1 px-2.5 text-xs"
                >
                  Clear log filters
                </button>
              )}
            </div>
          ) : (
            filteredLogs.map((entry, idx) => (
            <div key={idx} className="rounded-lg border border-slate-200/80 bg-slate-50 px-3 py-2">
              <div className="flex items-center justify-between text-[11px] text-slate-400">
                <span className="font-medium text-slate-600">[{entry.stage}]</span>
                <span>{new Date(entry.timestamp).toLocaleTimeString()}</span>
              </div>
              <p
                className={
                  entry.level === "error"
                    ? "mt-0.5 text-rose-700"
                    : entry.level === "warning"
                    ? "mt-0.5 text-amber-700"
                    : "mt-0.5 text-slate-700"
                }
              >
                {entry.message}
              </p>
            </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
