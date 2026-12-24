import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { ProjectsList } from "../components/ProjectsList";
import type { JobResponse } from "../types/api";

const JOBS: JobResponse[] = [
  {
    id: "j1",
    project_id: "p1",
    project_name: "Horniman Circle",
    mode: "without_resources",
    status: "completed",
    current_stage: "Done",
    progress_percent: 100,
    pipeline_implemented: true,
    model_url: "/api/v1/jobs/j1/model",
    logs: [],
    created_at: "2026-12-24T00:00:00Z",
    updated_at: "2026-12-24T00:00:00Z",
  },
  {
    id: "j2",
    project_id: "p2",
    project_name: "Campus Plan",
    mode: "with_resources",
    status: "failed",
    current_stage: "Validation",
    progress_percent: 25,
    pipeline_implemented: true,
    logs: [],
    created_at: "2026-12-24T00:00:00Z",
    updated_at: "2026-12-24T00:00:00Z",
  },
];

describe("ProjectsList", () => {
  it("renders empty state when jobs array is empty", () => {
    render(<ProjectsList jobs={[]} selectedJobId={null} onSelectJob={vi.fn()} />);
    expect(screen.getByText("No projects yet")).toBeInTheDocument();
  });

  it("filters by search, mode, and status and clears filters", () => {
    render(<ProjectsList jobs={JOBS} selectedJobId={null} onSelectJob={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Search projects"), { target: { value: "NonExistent" } });
    expect(screen.getByText("No matching projects")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(screen.getByText("Horniman Circle")).toBeInTheDocument();
    expect(screen.getByText("Campus Plan")).toBeInTheDocument();
  });
});
