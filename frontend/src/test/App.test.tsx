/**
 * Unit tests for the authenticated GeoTwin 3D /admin Studio navigation and mode switching.
 */
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import App from "../App";

// Mock Three.js R3F Canvas and Leaflet Map2DPreview since jsdom does not provide WebGL/layout
vi.mock("../components/Viewer3DShell", () => ({
  Viewer3DShell: () => <div data-testid="viewer-3d-shell">3D Viewer Shell Mock</div>,
}));

vi.mock("../components/Map2DPreview", () => ({
  Map2DPreview: () => <div data-testid="map-2d-preview">2D Map Preview Mock</div>,
}));

describe("GeoTwin 3D Admin Studio", () => {
  beforeEach(() => {
    window.history.replaceState({}, "", "/admin");
    window.localStorage.setItem("geotwin_admin_token", "test-token");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("/api/v1/auth/me")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({ authenticated: true, username: "admin", role: "admin" }),
          });
        }
        if (url.includes("/api/v1/health")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({ status: "ok", version: "0.3.0-phase3" }),
          });
        }
        return Promise.resolve({
          ok: true,
          json: async () => [],
        });
      })
    );
  });

  it("renders generation modes and switches between Location Search and Uploaded Files", async () => {
    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Create Digital Twin")).toBeInTheDocument();
    });

    expect(screen.getByText(/From Files \(GIS \/ PDF \/ Image\)/i)).toBeInTheDocument();
    expect(screen.getByText(/From Location Search/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Location Name or Address/i)).toBeInTheDocument();

    fireEvent.click(screen.getByText(/From Files \(GIS \/ PDF \/ Image\)/i));
    expect(screen.getByText(/Drop GeoJSON, Site Plan PDFs, or Site Photos here/i)).toBeInTheDocument();
  });

  it("navigates to 3D Viewer tab", async () => {
    render(<App />);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /3D Viewer/i })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /3D Viewer/i }));
    expect(screen.getByTestId("viewer-3d-shell")).toBeInTheDocument();
  });
});
