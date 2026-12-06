// The villa design and the single changes an owner can make (a port of src/hdl/design.py).
// Both read the same files: schema/design.schema.json and schema/changes.json.
import Ajv2020 from "ajv/dist/2020";
import changesFile from "../../../schema/changes.json";
import schemaFile from "../../../schema/design.schema.json";

export type Design = Record<string, string | number>;

interface Property {
  title: string;
  type: string;
  enum?: (string | number)[];
  default: string | number;
  minimum?: number;
  maximum?: number;
  "x-unit"?: string;
  "x-labels"?: Record<string, string>;
  "x-values"?: Record<string, Record<string, number | string>>;
}

export interface Change {
  id: string;
  label: string;
  group: string;
  cost: "free" | "paid";
  op: { set?: Record<string, string | number>; add?: Record<string, number>; rotate?: number };
  when?: Record<string, { in?: (string | number)[]; not_in?: (string | number)[]; gte?: number; lte?: number }>;
}

/** How one plan shape is drawn (the schema's x-geometry, whose description explains each value). */
export interface ShapeGeometry {
  family: string;
  front?: "N"; // the owner's front is the plan's north side (default: its west side, the simulator's front)
  aspect?: number;
  long_axis?: "x" | "y";
  depth?: { sqrt_area_factor: number; min_m: number; max_m: number };
  length?: { sqrt_area_factor: number; min_opening_m: number };
}

export const schema = schemaFile as unknown as {
  properties: Record<string, Property>;
  required: string[];
  "x-geometry": { storey_height_m: number; shapes: Record<string, ShapeGeometry> };
};
export const catalogue = (changesFile as unknown as { changes: Change[] }).changes;
export const ORIENTATIONS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
export const FRONT_AZIMUTH: Record<string, number> = Object.fromEntries(ORIENTATIONS.map((o, i) => [o, 45 * i]));

const ajv = new Ajv2020({ allErrors: true, strict: false });
const validator = ajv.compile(schemaFile as object);

export function defaults(): Design {
  return Object.fromEntries(Object.entries(schema.properties).map(([k, p]) => [k, p.default]));
}

// The simulator's front is the plan's west side. For an L, T, U, H or Z the owner's front is the plan's north side
// (the T's long bar, the U's open side, the top of the H): the same simulated villa, turned a quarter turn
// with its four glass sides named from the owner's front. The schema's ranges are the simulator's, so a
// design is checked, drawn and priced in the simulator's names (a port of hdl.design.owner_to_sim).
const SIM_FIELD: Record<string, string> = {
  glass_front_pct: "glass_left_pct",
  glass_back_pct: "glass_right_pct",
  glass_left_pct: "glass_back_pct",
  glass_right_pct: "glass_front_pct",
};

/** True if the owner's front of this shape is the plan's north side rather than the simulator's west side. */
export const frontIsNorth = (shape: string | number) => schema["x-geometry"].shapes[String(shape)]?.front === "N";

/** The simulator's name for one of the owner's settings (only the glass sides differ, for an L, T, U, H or Z). */
export const simField = (d: Design, field: string) => (frontIsNorth(d.shape) ? (SIM_FIELD[field] ?? field) : field);

/** The design in the simulator's names: the plan turned so its west side is the front. */
export function toSim(d: Design): Design {
  if (!frontIsNorth(d.shape)) return d;
  const sim: Design = { ...d, front_faces: rotate(String(d.front_faces), -90) };
  for (const [owner, simName] of Object.entries(SIM_FIELD)) if (owner in d) sim[simName] = d[owner];
  return sim;
}

/** The owner's design for a design in the simulator's names (the inverse of toSim). */
export function fromSim(sim: Design): Design {
  if (!frontIsNorth(sim.shape)) return sim;
  const d: Design = { ...sim, front_faces: rotate(String(sim.front_faces), 90) };
  for (const [owner, simName] of Object.entries(SIM_FIELD)) if (simName in sim) d[owner] = sim[simName];
  return d;
}

export function isValid(design: Design): boolean {
  return validator(toSim(design)) as boolean;
}

export function validationErrors(design: Design): string[] {
  validator(toSim(design));
  return (validator.errors ?? []).map((e) => `${e.instancePath || "design"} ${e.message ?? ""}`.trim());
}

export function optionValues(field: string, option: string | number): Record<string, number | string> {
  return schema.properties[field]["x-values"]?.[String(option)] ?? {};
}

export function label(field: string, option: string | number): string {
  return schema.properties[field]["x-labels"]?.[String(option)] ?? String(option);
}

export function physical(d: Design): Record<string, number> {
  const glass = optionValues("glass_type", d.glass_type);
  return {
    glass_u: Number(glass.u),
    glass_shgc: Number(glass.shgc),
    glass_vt: Number(glass.vt),
    wall_u: Number(optionValues("walls", d.walls).u),
    roof_u: Number(optionValues("roof", d.roof).u),
    wall_absorptance: Number(optionValues("wall_colour", d.wall_colour).solar_absorptance),
    roof_absorptance: Number(optionValues("roof_colour", d.roof_colour).solar_absorptance),
    overhang_fraction: Number(optionValues("shading", d.shading).overhang_fraction),
    ach: Number(optionValues("air_tightness", d.air_tightness).ach),
  };
}

export function rotate(front: string, degrees: number): string {
  if (degrees % 45 !== 0) throw new Error("rotation must be a multiple of 45 degrees");
  const i = ORIENTATIONS.indexOf(front);
  return ORIENTATIONS[(((i + degrees / 45) % 8) + 8) % 8];
}

function holds(value: string | number, test: NonNullable<Change["when"]>[string]): boolean {
  if (test.in && !test.in.includes(value)) return false;
  if (test.not_in && test.not_in.includes(value)) return false;
  if (test.gte !== undefined && !(Number(value) >= test.gte)) return false;
  if (test.lte !== undefined && !(Number(value) <= test.lte)) return false;
  return true;
}

export function isApplicable(d: Design, c: Change): boolean {
  return Object.entries(c.when ?? {}).every(([field, test]) => holds(d[field], test));
}

export function applyChange(d: Design, c: Change): Design {
  const next: Design = { ...d };
  for (const [k, v] of Object.entries(c.op.set ?? {})) next[k] = v;
  for (const [k, v] of Object.entries(c.op.add ?? {})) next[k] = Number(next[k]) + v;
  if (c.op.rotate !== undefined) next.front_faces = rotate(String(next.front_faces), c.op.rotate);
  return next;
}

const sameDesign = (a: Design, b: Design) => Object.keys(a).every((k) => a[k] === b[k]);

/** Every single change that fits this design, with the changed design (catalogue order). */
export function variants(d: Design): { change: Change; design: Design }[] {
  const out: { change: Change; design: Design }[] = [];
  for (const change of catalogue) {
    if (!isApplicable(d, change)) continue;
    const next = applyChange(d, change);
    if (!sameDesign(next, d) && isValid(next)) out.push({ change, design: next });
  }
  return out;
}
