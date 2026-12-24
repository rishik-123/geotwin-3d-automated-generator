/**
 * Renders the data-coverage and provenance report, distinguishing verified, estimated, and missing data.
 */
import { Download, ShieldCheck } from "lucide-react";
import { apiClient } from "../api/client";
import type { QualityReport } from "../types/api";
import { Badge } from "./ui/Badge";
import { EmptyState } from "./ui/EmptyState";

interface Props {
  report: QualityReport | null | undefined;
  jobId?: string | null;
}

export function QualityReportPanel({ report, jobId }: Props) {
  if (!report) {
    return (
      <EmptyState
        icon={<ShieldCheck className="h-5 w-5" />}
        title="No quality report available yet"
        description="Complete a digital twin build to inspect height coverage, road completeness, and terrain metadata."
      />
    );
  }

  return (
    <div className="studio-card space-y-5 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-4">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <ShieldCheck className="h-4 w-4 text-teal-700" />
          <span>Data Coverage &amp; Quality Report</span>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone="amber">{report.overall_quality_category}</Badge>
          {jobId && (
            <a
              href={apiClient.getReportExportUrl(jobId)}
              download={`geotwin-report-${jobId}.json`}
              className="studio-btn-secondary py-1 px-2.5 text-xs"
            >
              <Download className="h-3.5 w-3.5" />
              Export JSON
            </a>
          )}
        </div>
      </div>

      <div className="grid gap-3 text-xs sm:grid-cols-3">
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5">
          <span className="text-slate-500">Buildings Detected</span>
          <p className="mt-1 text-lg font-semibold text-slate-900">{report.buildings_detected}</p>
        </div>
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5">
          <span className="text-slate-500">Known Heights (Verified)</span>
          <p className="mt-1 text-lg font-semibold text-teal-700">
            {report.buildings_with_known_heights}
          </p>
        </div>
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5">
          <span className="text-slate-500">Estimated Heights</span>
          <p className="mt-1 text-lg font-semibold text-amber-700">
            {report.buildings_with_estimated_heights}
          </p>
        </div>
      </div>

      <div className="grid gap-3 text-xs sm:grid-cols-3">
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <span className="text-slate-500">Road Coverage</span>
          <p className="mt-1 font-medium text-slate-800">{report.road_coverage}</p>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <span className="text-slate-500">Terrain Source &amp; Resolution</span>
          <p className="mt-1 font-medium text-slate-800">{report.terrain_source_and_resolution}</p>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <span className="text-slate-500">Image Source Coverage</span>
          <p className="mt-1 font-medium text-slate-800">{report.image_source_coverage}</p>
        </div>
      </div>

      {report.missing_data.length > 0 && (
        <div className="text-xs">
          <h4 className="mb-1.5 font-semibold text-slate-700">Missing Data / Limitations</h4>
          <ul className="list-disc space-y-1 pl-5 text-slate-600">
            {report.missing_data.map((item, idx) => (
              <li key={idx}>{item}</li>
            ))}
          </ul>
        </div>
      )}

      {report.processing_errors.length > 0 && (
        <div className="text-xs rounded-lg border border-amber-200 bg-amber-50 p-3.5">
          <h4 className="mb-1.5 font-semibold text-amber-800">Warnings / Processing Notes</h4>
          <ul className="list-disc space-y-1 pl-5 text-amber-700">
            {report.processing_errors.map((item, idx) => (
              <li key={idx}>{item}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
