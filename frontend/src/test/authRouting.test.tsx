/**
 * Tests for / vs /admin routing and authentication gating.
 */
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import App from "../App";

vi.mock("../components/Viewer3DShell", () => ({
  Viewer3DShell: () => <div data-testid="viewer-3d-shell">3D Viewer Mock</div>,
}));

vi.mock("../components/Map2DPreview", () => ({
  Map2DPreview: () => <div data-testid="map-2d-preview">2D Map Mock</div>,
}));

describe("GeoTwin Public vs /admin Routing & Auth Gate", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("/api/v1/auth/login")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              access_token: "signed-demo-token",
              token_type: "bearer",
              expires_in: 86400,
              user: { username: "admin", role: "admin" },
            }),
          });
        }
        return Promise.resolve({
          ok: true,
          json: async () => [],
        });
      })
    );
  });

  it("serves PublicLanding on / without exposing admin studio", async () => {
    window.history.replaceState({}, "", "/");
    render(<App />);
    await waitFor(() => {
      expect(screen.getByText(/Turn maps, site plans, and point clouds/i)).toBeInTheDocument();
    });
    expect(screen.queryByText("Create Digital Twin")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Admin Console/i })).toBeInTheDocument();
  });

  it("requires login on /admin when unauthenticated and opens Studio after sign-in", async () => {
    window.history.replaceState({}, "", "/admin");
    render(<App />);

    expect(screen.getByText("GeoTwin Admin")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/^Username$/i), { target: { value: "admin" } });
    fireEvent.change(screen.getByLabelText(/^Password$/i), { target: { value: "secret" } });
    fireEvent.click(screen.getByRole("button", { name: /Sign in to Studio/i }));

    await waitFor(() => {
      expect(screen.getByText("Create Digital Twin")).toBeInTheDocument();
    });
    expect(window.localStorage.getItem("geotwin_admin_token")).toBe("signed-demo-token");
  });

  it("exchanges Microsoft SSO callback code, stores token, and opens Admin Studio", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("/api/v1/auth/sso/exchange")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              access_token: "ms-sso-jwt",
              token_type: "bearer",
              expires_in: 86400,
              user: {
                username: "Ada Lovelace",
                role: "admin",
                email: "ada@contoso.com",
                auth_provider: "microsoft",
              },
            }),
          });
        }
        return Promise.resolve({
          ok: true,
          json: async () => [],
        });
      })
    );

    window.history.replaceState({}, "", "/admin/auth/callback?code=handoff-123");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Create Digital Twin")).toBeInTheDocument();
    });
    expect(window.localStorage.getItem("geotwin_admin_token")).toBe("ms-sso-jwt");
    expect(window.location.pathname).toBe("/admin");
    expect(window.location.search).toBe("");
    expect(screen.getByText("ada@contoso.com")).toBeInTheDocument();
    expect(screen.getByText(/Microsoft SSO/i)).toBeInTheDocument();
  });

  it("shows authorization error on /admin/auth/callback?error=access_denied", async () => {
    window.history.replaceState({}, "", "/admin/auth/callback?error=access_denied");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        /Microsoft account is not authorized/i
      );
    });
    expect(window.location.pathname).toBe("/admin");
    expect(window.location.search).toBe("");
  });
});
