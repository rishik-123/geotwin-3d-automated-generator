import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { WithResourcesForm } from "../components/WithResourcesForm";

describe("WithResourcesForm", () => {
  it("renders upload dropzone with supported extensions", () => {
    render(<WithResourcesForm onJobStarted={vi.fn()} />);
    expect(screen.getByText(/Drop GeoJSON, Site Plan PDFs, or Site Photos here/i)).toBeInTheDocument();
  });

  it("rejects unsupported file extensions with a clear error message", () => {
    const { container } = render(<WithResourcesForm onJobStarted={vi.fn()} />);
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    const badFile = new File(["hello"], "malware.exe", { type: "application/octet-stream" });
    fireEvent.change(input, { target: { files: [badFile] } });
    expect(screen.getByText(/Unsupported file\(s\): malware\.exe/i)).toBeInTheDocument();
  });
});
