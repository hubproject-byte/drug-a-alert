import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { LikelihoodScale } from "../components/LikelihoodScale";

afterEach(cleanup);

describe("LikelihoodScale", () => {
  it("flags an eligible patient below the threshold as Low", () => {
    render(<LikelihoodScale likelihood={0.04} threshold={0.15} eligible alert />);
    expect(screen.getByText("Low")).toBeTruthy();
    expect(screen.getByText("4%")).toBeTruthy();
    expect(screen.getByText(/Review whether Drug A is appropriate/)).toBeTruthy();
  });

  it("never flags an ineligible patient, whatever the likelihood", () => {
    render(<LikelihoodScale likelihood={0.02} threshold={0.15} eligible={false} alert={false} />);
    expect(screen.getByText("Not eligible")).toBeTruthy();
    expect(screen.queryByText("Low")).toBeNull();
  });

  it("shows Expected for an eligible patient above the threshold", () => {
    render(<LikelihoodScale likelihood={0.32} threshold={0.15} eligible alert={false} />);
    expect(screen.getByText("Expected")).toBeTruthy();
  });
});
