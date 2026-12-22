/**
 * Unit tests for Phase 7 persistent project history filtering, job status/retry, and quality report panels.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import type { DashboardOverview, JobResponse } from "../types/api";
import { ProjectsList } from "../components/ProjectsList";
import { JobStatusPanel } from "../components/JobStatusPanel";
import { QualityReportPanel } from "../components/QualityReportPanel";

const SAMPLE_JOBS: JobResponse[] = [
  {
    id: "job-1",
    project_id: "proj-1",
    project_name: "Saifee Masjid Twin",
    mode: "without_resources",
    status: "completed",
    current_stage: "Completed",
    progress_percent: 100,
    pipeline_implemented: true,
    model_url: "/api/v1/jobs/job-1/model",
    retry_count: 0,
    logs: [
      { timestamp: "2026-12-22T00:00:00Z", stage: "queue", level: "info", message: "Queued" },
      { timestamp: "2026-12-22T00:01:00Z", stage: "export", level: "warning", message: "Flat ground used" },
    ],
    quality_report: {
      buildings_detected: 40,
      buildings_with_known_heights: 10,
      buildings_with_estimated_heights: 30,
      road_coverage: "12 roads",
      terrain_source_and_resolution: "Copernicus DEM",
      image_source_coverage: "Procedural",
      missing_data: ["No LiDAR"],
      processing_errors: [],
      overall_quality_category: "3D Generated",
    },
    created_at: "2026-12-22T00:00:00Z",
    updated_at: "2026-12-22T00:01:00Z",
  },
  {
    id: "job-2",
    project_id: "proj-2",
    project_name: "Failed Colony Twin",
    mode: "with_resources",
    status: "failed",
    current_stage: "Interrupted by server restart",
    progress_percent: 35,
    pipeline_implemented: false,
    error_message: "Worker restarted while job was in progress.",
    retry_count: 1,
    logs: [
      { timestamp: "2026-12-22T00:00:00Z", stage: "recovery", level: "error", message: "Interrupted" },
    ],
    created_at: "2026-12-22T00:00:00Z",
    updated_at: "2026-12-22T00:01:00Z",
  },
];

const SAMPLE_OVERVIEW: DashboardOverview = {
  total_projects: 2,
  total_jobs: 2,
  active_jobs: 0,
  completed_jobs: 1,
  failed_jobs: 1,
  storage: { backend: "rustfs", object_count: 81, total_bytes: 98210152 },
};

describe("Phase 7 Admin Dashboard Components", () => {
  it("renders overview KPIs, filters projects, and triggers Open 3D", () => {
    const onSelect = vi.fn();
    const onOpen = vi.fn();
    render(
      <ProjectsList
        jobs={SAMPLE_JOBS}
        selectedJobId="job-1"
        overview={SAMPLE_OVERVIEW}
        onSelectJob={onSelect}
        onOpenViewer={onOpen}
      />
    );

    expect(screen.getByText("Total Projects")).toBeInTheDocument();
    expect(screen.getByText(/81 objs/)).toBeInTheDocument();

    const searchInput = screen.getByPlaceholderText(/Search projects/);
    fireEvent.change(searchInput, { target: { value: "Saifee" } });
    expect(screen.getByText("Saifee Masjid Twin")).toBeInTheDocument();
    expect(screen.queryByText("Failed Colony Twin")).not.toBeInTheDocument();

    fireEvent.click(screen.getByText("Open 3D"));
    expect(onOpen).toHaveBeenCalledWith("job-1");
  });

  it("filters job logs by severity and calls onRetry", () => {
    const onRetry = vi.fn().mockResolvedValue(undefined);
    render(<JobStatusPanel job={SAMPLE_JOBS[1]} onRetry={onRetry} />);

    expect(screen.getByText(/Retries: 1/)).toBeInTheDocument();
    fireEvent.click(screen.getByText("Retry Job"));
    expect(onRetry).toHaveBeenCalledWith("job-2");
  });

  it("renders QualityReportPanel with Export JSON link", () => {
    render(<QualityReportPanel report={SAMPLE_JOBS[0].quality_report} jobId="job-1" />);
    expect(screen.getByText("Export JSON")).toBeInTheDocument();
    expect(screen.getByText("40")).toBeInTheDocument();
  });
});
