// The plan geometry has one source, the design schema: its x-geometry block (storey height and plan sizes)
// and the roof room's share in x-values. tests/test_sim_spec.py checks the same for the simulator.
import { afterEach, expect, test } from "vitest";
import { defaults, optionValues, schema } from "../domain/design";
import { FLOOR_HEIGHT_M, geometry, massingParams, shapeParams } from "../domain/features";
import { area, massingLevels } from "../domain/geometry";

const block = schema["x-geometry"];
const shapes = structuredClone(block.shapes);
const roomShare = optionValues("roof_room", "yes").area_fraction;

afterEach(() => {
  block.shapes = structuredClone(shapes);
  optionValues("roof_room", "yes").area_fraction = roomShare;
});

test("every plan shape has its sizes in the schema", () => {
  expect(Object.keys(block.shapes).sort()).toEqual(schema.properties.shape.enum?.map(String).sort());
});

test("the storey height comes from the schema", () => {
  expect(FLOOR_HEIGHT_M).toBe(block.storey_height_m);
  const g = geometry(defaults());
  expect(g.volume_m3).toBeCloseTo(g.floor_area_m2 * block.storey_height_m, 6);
});

test("the plan follows a changed copy of the schema", () => {
  block.shapes = {
    ...structuredClone(shapes),
    long_box: { ...shapes.long_box, aspect: 3 },
    l: { ...shapes.l, depth: { sqrt_area_factor: 0.55, min_m: 9, max_m: 9 } },
  };
  optionValues("roof_room", "yes").area_fraction = 0.25;
  expect(shapeParams("l", 300)).toEqual(["l", { depth: 9 }]);
  const p = massingParams({ ...defaults(), shape: "long_box", floor_area_m2: 400, roof_room: "yes" });
  expect(p.shape_kw).toEqual({ aspect: 3, long_axis: "y" });
  expect(p.roof_room_m2).toBeCloseTo(0.25 * p.footprint_m2, 9);
  let built = 0;
  for (const level of massingLevels(p)) for (const r of level.values()) built += area(r);
  expect(Math.abs(built - 400) / 400).toBeLessThan(1e-4);
});
