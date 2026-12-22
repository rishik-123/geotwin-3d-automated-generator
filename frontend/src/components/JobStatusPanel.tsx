/**
 * Displays live pipeline stage progress, execution logs, error details, and retry controls for a generation job.
 */
import { useMemo, useState } from "react";
import { Activity, AlertCircle, CheckCircle2, Clock, Loader2, RotateCcw } from "lucide-react";
import type { JobResponse } from "../types/api";

interface Props {
  job: JobResponse | null;
  onRetry?: (jobId: string) => Promise<void>;
}

const STATUS_BADGES: Record<JobResponse["status"], string> = {
  queued: "bg-slate-800 text-slate-300 border-slate-700",
  running: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
  completed: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  failed: "bg-rose-500/15 text-rose-300 border-rose-500/30",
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
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 text-sm text-slate-400">
        No generation job selected. Submit a job from Mode A or Mode B to monitor real-time status and processing logs.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-base font-semibold text-slate-100">{job.project_name}</h3>
            <p className="text-xs text-slate-400">
              Job ID: <code>{job.id}</code> • Mode: {job.mode.replace("_", " ")}
              {typeof job.retry_count === "number" && job.retry_count > 0 && ` • Retries: ${job.retry_count}`}
            </p>
          </div>
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium ${STATUS_BADGES[job.status]}`}
          >
            {job.status === "queued" && <Clock className="h-3.5 w-3.5" />}
            {job.status === "running" && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            {job.status === "completed" && <CheckCircle2 className="h-3.5 w-3.5" />}
            {job.status === "failed" && <AlertCircle className="h-3.5 w-3.5" />}
            {job.status.toUpperCase()}
          </span>
        </div>

        <div className="mt-4">
          <div className="mb-1.5 flex items-center justify-between text-xs text-slate-300">
            <span>{job.current_stage}</span>
            <span>{job.progress_percent}%</span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              className={`h-full transition-all duration-300 ${
                job.status === "failed" ? "bg-rose-500" : "bg-cyan-500"
              }`}
              style={{ width: `${job.progress_percent}%` }}
            />
          </div>
        </div>

        {job.error_message && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
            <span>{job.error_message}</span>
            {job.status === "failed" && onRetry && (
              <button
                type="button"
                onClick={() => onRetry(job.id)}
                className="inline-flex items-center gap-1 rounded bg-rose-600/80 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-rose-500"
              >
                <RotateCcw className="h-3 w-3" />
                Retry Job
              </button>
            )}
          </div>
        )}
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-200">
            <Activity className="h-4 w-4 text-cyan-400" />
            <span>Processing Logs ({filteredLogs.length})</span>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <input
              type="text"
              value={stageFilter}
              onChange={(e) => setStageFilter(e.target.value)}
              placeholder="Filter stage or text..."
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white placeholder-slate-500"
            />
            <select
              value={levelFilter}
              onChange={(e) => setLevelFilter(e.target.value)}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200"
            >
              <option value="all">All Levels</option>
              <option value="info">Info</option>
              <option value="warning">Warning</option>
              <option value="error">Error</option>
            </select>
          </div>
        </div>
        <div className="max-h-60 space-y-2 overflow-y-auto font-mono text-xs">
          {filteredLogs.map((entry, idx) => (
            <div key={idx} className="rounded border border-slate-800/80 bg-slate-950/70 px-3 py-2">
              <div className="flex items-center justify-between text-[11px] text-slate-500">
                <span>[{entry.stage}]</span>
                <span>{new Date(entry.timestamp).toLocaleTimeString()}</span>
              </div>
              <p
                className={
                  entry.level === "error"
                    ? "mt-0.5 text-rose-400"
                    : entry.level === "warning"
                    ? "mt-0.5 text-amber-300"
                    : "mt-0.5 text-slate-200"
                }
              >
                {entry.message}
              </p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
