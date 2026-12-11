import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FacetBar } from "./FacetBar";

describe("FacetBar", () => {
  it("lists states and LGAs A–Z after All sentinels (no used-state promotion)", () => {
    render(
      <FacetBar
        state=""
        lga=""
        year=""
        states={[
          { code: "EK", name: "Ekiti" },
          { code: "BO", name: "Borno" },
          { code: "BY", name: "Bayelsa" },
          { code: "AB", name: "Abia" },
        ]}
        years={[2026, 2025]}
        lgas={["IKEJA", "ADO-EKITI", "SURULERE"]}
        onChange={vi.fn()}
      />,
    );

    const stateSelect = screen.getByLabelText("State");
    const stateOptions = within(stateSelect)
      .getAllByRole("option")
      .map((option) => option.textContent);
    expect(stateOptions[0]).toBe("All states");
    expect(stateOptions.slice(1)).toEqual(["Abia", "Bayelsa", "Borno", "Ekiti"]);

    const lgaSelect = screen.getByLabelText("LGA");
    const lgaOptions = within(lgaSelect)
      .getAllByRole("option")
      .map((option) => option.textContent);
    expect(lgaOptions[0]).toBe("All LGAs");
    expect(lgaOptions.slice(1)).toEqual(["ADO-EKITI", "IKEJA", "SURULERE"]);

    const yearSelect = screen.getByLabelText("Year");
    const yearOptions = within(yearSelect)
      .getAllByRole("option")
      .map((option) => option.textContent);
    expect(yearOptions[0]).toBe("All years");
    expect(yearOptions.slice(1)).toEqual(["2026", "2025"]);
  });
});
