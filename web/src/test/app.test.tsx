// @vitest-environment jsdom
// The whole page with a stand-in model: results appear, a change can be tried and undone, the assistant
// fills the form from the owner's words (and one Undo takes that back), and the page's notes show.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import type { Predictor } from "../domain/rank";

const fake: Predictor = {
  info: { inputs: [], categories: {}, ranges: { floor_area_m2: [250, 1200] }, elements: [], per_m2: true },
  async predict(rows) {
    return rows.map((r) => {
      const a = Number(r.floor_area_m2);
      return {
        heat_windows_m2: (400 * Number(r.sun_glass_W_per_floor) + 50 * Number(r.ua_glass_per_floor)) * a,
        heat_walls_m2: 30 * Number(r.ua_wall_per_floor) * a,
        heat_roof_m2: 60 * Number(r.roof_sun_per_floor) * a,
        heat_floor_m2: 5 * a,
        heat_air_m2: 100 * Number(r.ach) * a,
        heat_indoor_m2: 80 * a,
      };
    });
  },
};

vi.mock("../domain/model", async (original) => ({
  ...(await original<typeof import("../domain/model")>()),
  loadFromSite: async () => fake,
}));

const { default: App } = await import("../App");

const total = () => screen.getByText(/kWh$/, { selector: ".big" }).textContent;

afterEach(cleanup);

describe("the page", () => {
  test("shows the heat, its breakdown and the ranked changes", async () => {
    render(<App />);
    expect(await screen.findByText("Heat your AC removes in a year")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Where the heat comes in" })).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Try it" }).length).toBeGreaterThan(0);
  });

  test("a change can be tried and undone", async () => {
    render(<App />);
    await screen.findByText("Heat your AC removes in a year");
    const before = total();
    const paid = screen.getByText("Paid upgrades").closest(".change-group") as HTMLElement;
    fireEvent.click(within(paid).getAllByRole("button", { name: "Try it" })[0]);
    await waitFor(() => expect(total()).not.toBe(before));
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(total()).toBe(before));
  });

  test("the assistant fills the form from the owner's words", async () => {
    render(<App />);
    await screen.findByText("Heat your AC removes in a year");
    fireEvent.change(screen.getByLabelText("Your message"), {
      target: { value: "We live in Dubai, 600 m2, facing south" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText(/^Updated:/)).toBeTruthy();
    const place = screen.getByLabelText("Where the villa is") as HTMLSelectElement;
    await waitFor(() => expect(place.value).toBe("dubai"));
    expect(screen.getByText(/Understood with word matching/)).toBeTruthy();
  });

  test("one Undo takes back everything the assistant changed", async () => {
    render(<App />);
    await screen.findByText("Heat your AC removes in a year");
    const before = total();
    const area = screen.getByRole("slider", { name: /^Built-up floor area/ }) as HTMLInputElement;
    const place = screen.getByLabelText("Where the villa is") as HTMLSelectElement;
    fireEvent.change(screen.getByLabelText("Your message"), {
      target: { value: "We live in Dubai, 600 m2, facing south" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect([place.value, area.value]).toEqual(["dubai", "600"]));
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect([place.value, area.value]).toEqual(["abu_dhabi", "500"]));
    await waitFor(() => expect(total()).toBe(before));
  });

  test("the summary says its figures are estimates", async () => {
    render(<App />);
    const summary = await screen.findByRole("region", { name: "Heat your AC removes in a year" });
    expect(
      within(summary).getByText("Estimates for comparing designs, not a bill or an engineering calculation."),
    ).toBeTruthy();
  });

  test("changes made on the drawings are marked design stage only", async () => {
    render(<App />);
    await screen.findByText("Heat your AC removes in a year");
    const group = (title: string) => screen.getByText(title).closest(".change-group") as HTMLElement;
    const free = within(group("Free at the design stage")).getAllByRole("listitem");
    expect(free.length).toBeGreaterThan(0);
    for (const row of free) expect(within(row).getByText("design stage only")).toBeTruthy();
    expect(within(group("Paid upgrades")).queryByText("design stage only")).toBeNull();
  });
});

describe("the start screen", () => {
  test("offers the two ways in, each opening step 1 on its tab", async () => {
    render(<App />);
    expect(screen.getByRole("heading", { name: "Keep the heat out of your villa" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Set the details yourself/ }));
    expect(screen.getByRole("tab", { name: "Set the details" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.queryByRole("heading", { name: "Keep the heat out of your villa" })).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Describe it" }));
    expect(screen.getByRole("tab", { name: "Describe it" }).getAttribute("aria-selected")).toBe("true");
  });

  test("the steps are numbered and named", async () => {
    render(<App />);
    await screen.findByText("Heat your AC removes in a year");
    for (const name of ["Your villa", "Your results", "What to change"])
      expect(screen.getByRole("heading", { name })).toBeTruthy();
  });
});
