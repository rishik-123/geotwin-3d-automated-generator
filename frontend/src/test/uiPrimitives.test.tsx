import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import {
  Alert,
  Badge,
  Button,
  Card,
  EmptyState,
  FieldLabel,
  SectionHeader,
  StatCard,
} from "../components/ui";

describe("Studio UI Primitives", () => {
  it("renders Card and Badge with expected text", () => {
    render(
      <Card>
        <Badge tone="teal" dot>
          Verified
        </Badge>
      </Card>
    );
    expect(screen.getByText("Verified")).toBeInTheDocument();
  });

  it("renders Button variants and triggers onClick", () => {
    const onClick = vi.fn();
    render(
      <Button variant="primary" onClick={onClick}>
        Save Twin
      </Button>
    );
    fireEvent.click(screen.getByRole("button", { name: "Save Twin" }));
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("renders Alert with role=alert for error tone", () => {
    render(<Alert tone="error">Something failed</Alert>);
    expect(screen.getByRole("alert")).toHaveTextContent("Something failed");
  });

  it("renders SectionHeader, FieldLabel, StatCard, and EmptyState", () => {
    render(
      <div>
        <SectionHeader title="Projects" description="Manage twins" />
        <FieldLabel htmlFor="x" hint="Optional">
          Name
        </FieldLabel>
        <StatCard label="Total" value={42} accent="teal" />
        <EmptyState icon={<span>*</span>} title="Empty" description="Nothing yet" />
      </div>
    );
    expect(screen.getByText("Projects")).toBeInTheDocument();
    expect(screen.getByText("Optional")).toBeInTheDocument();
    expect(screen.getByText("42")).toBeInTheDocument();
    expect(screen.getByText("Nothing yet")).toBeInTheDocument();
  });
});
