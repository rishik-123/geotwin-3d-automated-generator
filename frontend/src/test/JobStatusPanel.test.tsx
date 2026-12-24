import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { JobStatusPanel } from "../components/JobStatusPanel";
import type { JobResponse } from "../types/api";

const FAILED_JOB: JobResponse = {
  id: "job-fail-1",
  project_id: "proj-1",
  project_name: "Test Build",
  mode: "without_resources",
  status: "failed",
  current_stage: "Acquisition",
  progress_percent: 38,
  pipeline_implemented: true,
  error_message: "Overpass timeout",
  logs: [
    { timestamp: "2026-12-24T00:00:00Z", stage: "Acquisition", level: "info", message: "Starting" },
    { timestamp: "2026-12-24T00:01:00Z", stage: "Acquisition", level: "error", message: "Timed out" },
  ],
  created_at: "2026-12-24T00:00:00Z",
  updated_at: "2026-12-24T00:01:00Z",
};

describe("JobStatusPanel", () => {
  it("renders empty state when no job is selected", () => {
    render(<JobStatusPanel job={null} />);
    expect(screen.getByText("No job selected")).toBeInTheDocument();
  });

  it("renders failed job error and triggers retry callback", () => {
    const onRetry = vi.fn().mockResolvedValue(undefined);
    render(<JobStatusPanel job={FAILED_JOB} onRetry={onRetry} />);
    expect(screen.getByText("Overpass timeout")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Retry Job/i }));
    expect(onRetry).toHaveBeenCalledWith("job-fail-1");
  });
});
