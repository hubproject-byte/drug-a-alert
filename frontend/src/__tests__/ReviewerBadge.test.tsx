import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReviewerBadge } from "../components/ReviewerBadge";

afterEach(cleanup);

describe("ReviewerBadge", () => {
  it("asks for a name and won't accept a blank one", () => {
    const onChange = vi.fn();
    render(<ReviewerBadge reviewer={null} onChange={onChange} />);
    const button = screen.getByRole("button", { name: "Sign in" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "  Dr Priya Rao " } });
    fireEvent.click(button);
    expect(onChange).toHaveBeenCalledWith("Dr Priya Rao");
  });

  it("shows who is signed in", () => {
    render(<ReviewerBadge reviewer="Dr Priya Rao" onChange={() => undefined} />);
    expect(screen.getByText("Dr Priya Rao")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Change" })).toBeTruthy();
  });
});
