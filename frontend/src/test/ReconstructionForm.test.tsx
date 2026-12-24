import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { ReconstructionForm } from "../components/ReconstructionForm";

describe("ReconstructionForm", () => {
  it("switches between LiDAR and Photogrammetry workflows", () => {
    render(<ReconstructionForm onOpenViewer={vi.fn()} />);
    expect(screen.getByText(/Point Cloud \(\.las, \.laz, \.ply\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Photogrammetry \(COLMAP\)/i }));
    expect(screen.getByText(/Overlapping Photos \(\.jpg, \.png\)/i)).toBeInTheDocument();
  });

  it("disables Run 3D Reconstruction until assets are uploaded", () => {
    render(<ReconstructionForm onOpenViewer={vi.fn()} />);
    expect(screen.getByRole("button", { name: /Run 3D Reconstruction/i })).toBeDisabled();
  });
});
