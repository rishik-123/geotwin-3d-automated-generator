import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { AdminLogin } from "../components/AdminLogin";

describe("AdminLogin", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("shows validation error when submitted empty", async () => {
    render(<AdminLogin onSuccess={vi.fn()} onBackToPublic={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /Sign in to Studio/i }));
    expect(screen.getByRole("alert")).toHaveTextContent(/Please enter both/i);
  });

  it("toggles password visibility", () => {
    render(<AdminLogin onSuccess={vi.fn()} onBackToPublic={vi.fn()} />);
    const input = screen.getByPlaceholderText("Enter your password") as HTMLInputElement;
    expect(input.type).toBe("password");
    fireEvent.click(screen.getByRole("button", { name: /Show password/i }));
    expect(input.type).toBe("text");
  });

  it("displays error on invalid credentials", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        text: async () => "Invalid username or password",
      })
    );
    render(<AdminLogin onSuccess={vi.fn()} onBackToPublic={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/^Username$/i), { target: { value: "admin" } });
    fireEvent.change(screen.getByPlaceholderText("Enter your password"), { target: { value: "bad" } });
    fireEvent.click(screen.getByRole("button", { name: /Sign in to Studio/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Incorrect username or password/i);
    });
  });

  it("invokes onBackToPublic when Back to GeoTwin is clicked", () => {
    const onBack = vi.fn();
    render(<AdminLogin onSuccess={vi.fn()} onBackToPublic={onBack} />);
    fireEvent.click(screen.getByRole("button", { name: /Back to GeoTwin/i }));
    expect(onBack).toHaveBeenCalledTimes(1);
  });

  it("hides Microsoft SSO button when disabled", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          password_enabled: true,
          microsoft_sso_enabled: false,
          microsoft_login_url: null,
        }),
      })
    );
    render(<AdminLogin onSuccess={vi.fn()} onBackToPublic={vi.fn()} />);
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: /Sign in with Microsoft/i })).not.toBeInTheDocument();
    });
  });

  it("renders Microsoft SSO button when enabled and triggers external redirect", async () => {
    const onNavigateExternal = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          password_enabled: true,
          microsoft_sso_enabled: true,
          microsoft_login_url: "/api/v1/auth/sso/microsoft/login",
        }),
      })
    );
    render(
      <AdminLogin
        onSuccess={vi.fn()}
        onBackToPublic={vi.fn()}
        onNavigateExternal={onNavigateExternal}
      />
    );
    const msBtn = await screen.findByRole("button", { name: /Sign in with Microsoft/i });
    fireEvent.click(msBtn);
    expect(onNavigateExternal).toHaveBeenCalledTimes(1);
    expect(onNavigateExternal.mock.calls[0][0]).toContain("/api/v1/auth/sso/microsoft/login");
  });
});
