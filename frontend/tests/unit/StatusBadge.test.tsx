import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StatusBadge } from "@/components/StatusBadge";

describe("StatusBadge", () => {
  it("shows text and an icon rather than colour alone", () => {
    render(<StatusBadge status="IDENTIFIER_CONFLICT" />);
    expect(screen.getByText("Identifier conflict")).toBeTruthy();
    expect(screen.getByText("≠")).toBeTruthy();
  });
});
