import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { WithoutResourcesForm } from "../components/WithoutResourcesForm";

vi.mock("../components/Map2DPreview", () => ({
  Map2DPreview: () => <div data-testid="map-2d-preview">Map Mock</div>,
}));

describe("WithoutResourcesForm", () => {
  it("disables search button until at least 2 characters are entered", () => {
    render(<WithoutResourcesForm onSubmit={vi.fn()} submitting={false} />);
    const btn = screen.getByRole("button", { name: /Search Location/i });
    expect(btn).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Location Name or Address/i), {
      target: { value: "Fort" },
    });
    expect(btn).not.toBeDisabled();
  });

  it("shows empty search message when no candidates match", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ query: "Nowhere", candidates: [] }),
      })
    );
    render(<WithoutResourcesForm onSubmit={vi.fn()} submitting={false} />);
    fireEvent.change(screen.getByLabelText(/Location Name or Address/i), {
      target: { value: "Nowhere" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Search Location/i }));
    await waitFor(() => {
      expect(screen.getByText(/No locations found for "Nowhere"/i)).toBeInTheDocument();
    });
  });
});
