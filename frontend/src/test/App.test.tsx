/**
 * Unit tests for the root GeoTwin 3D Admin Dashboard navigation and mode switching.
 */
import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import App from "../App";

// Mock Three.js R3F Canvas and Leaflet Map2DPreview since jsdom does not provide WebGL/layout
vi.mock("../components/Viewer3DShell", () => ({
  Viewer3DShell: () => <div data-testid="viewer-3d-shell">3D Viewer Shell Mock</div>,
}));

vi.mock("../components/Map2DPreview", () => ({
  Map2DPreview: () => <div data-testid="map-2d-preview">2D Map Preview Mock</div>,
}));

describe("GeoTwin 3D Admin Dashboard", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => [],
      })
    );
  });

  it("renders both generation mode tabs and switches between Mode A and Mode B", () => {
    render(<App />);
    expect(screen.getByText("Create New Digital Twin")).toBeInTheDocument();
    expect(screen.getByText(/Mode A — With Resources/i)).toBeInTheDocument();
    expect(screen.getByText(/Mode B — Without Resources/i)).toBeInTheDocument();

    fireEvent.click(screen.getByText(/Mode B — Without Resources/i));
    expect(screen.getByLabelText(/Location Name or Address/i)).toBeInTheDocument();
  });

  it("navigates to 3D Viewer Shell tab", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: /3D Viewer Shell/i }));
    expect(screen.getByTestId("viewer-3d-shell")).toBeInTheDocument();
  });
});
