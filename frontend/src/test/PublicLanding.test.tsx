import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { PublicLanding } from "../components/PublicLanding";

describe("PublicLanding", () => {
  it("renders empty showcase message when no completed models exist", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => [],
      })
    );
    render(<PublicLanding onOpenAdmin={vi.fn()} />);
    await waitFor(() => {
      expect(screen.getByText(/No public 3D twins published yet/i)).toBeInTheDocument();
    });
  });

  it("renders published 3D twins and triggers preview callback", async () => {
    const onPreview = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => [
          {
            id: "job-1",
            project_id: "proj-1",
            project_name: "Horniman Circle",
            mode: "without_resources",
            status: "completed",
            current_stage: "Done",
            progress_percent: 100,
            pipeline_implemented: true,
            model_url: "/api/v1/jobs/job-1/model",
            logs: [],
            created_at: "2026-12-24T00:00:00Z",
            updated_at: "2026-12-24T00:00:00Z",
          },
        ],
      })
    );
    render(<PublicLanding onOpenAdmin={vi.fn()} onPreviewProject={onPreview} />);
    await waitFor(() => {
      expect(screen.getByText("Horniman Circle")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Inspect 3D Scene/i }));
    expect(onPreview).toHaveBeenCalledTimes(1);
  });
});
