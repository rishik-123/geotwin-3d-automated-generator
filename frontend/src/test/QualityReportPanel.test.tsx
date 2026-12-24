import { render, screen } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import { QualityReportPanel } from "../components/QualityReportPanel";
import type { QualityReport } from "../types/api";

const REPORT: QualityReport = {
  overall_quality_category: "Good Coverage",
  buildings_detected: 120,
  buildings_with_known_heights: 45,
  buildings_with_estimated_heights: 75,
  road_coverage: "Complete OSM road network",
  terrain_source_and_resolution: "Copernicus DEM 90m",
  image_source_coverage: "N/A",
  missing_data: ["12 buildings lack roof_shape tag"],
  processing_errors: [],
};

describe("QualityReportPanel", () => {
  it("renders empty state when report is missing", () => {
    render(<QualityReportPanel report={null} />);
    expect(screen.getByText("No quality report available yet")).toBeInTheDocument();
  });

  it("renders metrics, missing data list, and export JSON link", () => {
    render(<QualityReportPanel report={REPORT} jobId="job-99" />);
    expect(screen.getByText("120")).toBeInTheDocument();
    expect(screen.getByText("45")).toBeInTheDocument();
    expect(screen.getByText("75")).toBeInTheDocument();
    expect(screen.getByText("12 buildings lack roof_shape tag")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /Export JSON/i });
    expect(link).toHaveAttribute("href", expect.stringContaining("/api/v1/jobs/job-99/report/export"));
  });
});
