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
});
