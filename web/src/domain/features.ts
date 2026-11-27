// Design -> plan -> physics inputs of the UAE heat model (a port of src/hdl/sim/spec.py and
// src/hdl/uae_model.py). Climate descriptors per location come from Python (climate.json).
import climateFile from "../data/climate.json";
import { type Design, FRONT_AZIMUTH, optionValues, physical, schema } from "./design";
import { type MassingParams, type Side, massingFeatures, massingLevels } from "./geometry";

const GEOMETRY = schema["x-geometry"]; // storey height and plan shapes, shared with the simulator
export const FLOOR_HEIGHT_M = GEOMETRY.storey_height_m;
const ORIENT_DECIMALS = 9;
const climate = climateFile as Record<string, Record<string, number>>;
export const CLIMATE_KEYS = [
  "tmy3_cdd18",
  "tmy3_cdh26",
  "tmy3_t_mean_jja",
  "tmy3_t_cool_design_0p4",
  "tmy3_w_mean_jja_gkg",
  "tmy3_rh_mean_jja",
  "tmy3_ghi_annual_kwh_m2",
  "tmy3_wind_mean",
];

const clamp = (x: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, x));

/** Plan family and its parameters (the schema's x-geometry), scaled to the footprint so every size gives a valid plan. */
export function shapeParams(shape: string, footprint: number): [string, Record<string, number | string>] {
  if (!Object.hasOwn(GEOMETRY.shapes, shape)) throw new Error(`unknown shape ${shape}`);
  const { family, aspect, long_axis, depth, length } = GEOMETRY.shapes[shape];
  const root = Math.sqrt(footprint);
  const kw: Record<string, number | string> = {};
  if (aspect !== undefined) kw.aspect = aspect; // a box
  if (long_axis !== undefined) kw.long_axis = long_axis;
  if (depth) kw.depth = clamp(depth.sqrt_area_factor * root, depth.min_m, depth.max_m); // the depth of the wings
  // a U's bar, leaving an opening between its arms
  if (length) kw.length = Math.max(length.sqrt_area_factor * root, 2 * Number(kw.depth) + length.min_opening_m);
  return [family, kw];
}

export const northAxis = (front: string) => (((FRONT_AZIMUTH[front] - 270) % 360) + 360) % 360;

export function wwrBySide(d: Design): Record<Side, number> {
  return {
    W: Number(d.glass_front_pct) / 100,
    E: Number(d.glass_back_pct) / 100,
    N: Number(d.glass_left_pct) / 100,
    S: Number(d.glass_right_pct) / 100,
  };
}

function roofRoomM2(d: Design, footprint: number): number {
  const rr = optionValues("roof_room", d.roof_room);
  const frac = Number(rr.area_fraction ?? 0);
  return frac <= 0 ? 0 : clamp(frac * footprint, Number(rr.min_m2), Number(rr.max_m2));
}

/** Plan family and ground floor sized so all floors plus the roof room add up to the floor area. */
export function massingParams(d: Design): MassingParams {
  const area = Number(d.floor_area_m2);
  const floors = Number(d.floors);
  const share = Number(d.upper_floor_pct) / 100;
  const room = Number(optionValues("roof_room", d.roof_room).area_fraction ?? 0); // roof room per m2 of ground floor
  let footprint = area / (1 + share * (floors - 1) + room);
  let params!: MassingParams;
  for (let it = 0; it < 8; it++) {
    const [family, kw] = shapeParams(String(d.shape), footprint);
    params = {
      family,
      shape_kw: kw,
      footprint_m2: footprint,
      n_floors: floors,
      upper_share: share,
      roof_room_m2: roofRoomM2(d, footprint),
    };
    let built = 0;
    for (const level of massingLevels(params)) for (const r of level.values()) built += (r.x1 - r.x0) * (r.y1 - r.y0);
    if (Math.abs(built - area) / area < 1e-4) break;
    footprint *= area / built;
  }
  return params;
}

export function geometry(d: Design): Record<string, number> {
  return massingFeatures(
    massingLevels(massingParams(d)),
    FLOOR_HEIGHT_M,
    wwrBySide(d),
    northAxis(String(d.front_faces)),
  );
}

const roundTo = (x: number, n: number) => Number(x.toFixed(n)) + 0;

/** Inputs of the UAE heat model for one design (same names and formulas as uae_model.design_features). */
export function designFeatures(d: Design): Record<string, number | string> {
  const g = geometry(d);
  const p = physical(d);
  const fa = g.floor_area_m2;
  const shade = Number(optionValues("roof_shade", d.roof_shade).cover_fraction);
  const deg = (FRONT_AZIMUTH[String(d.front_faces)] * Math.PI) / 180;
  const row: Record<string, number | string> = {
    floor_area_m2: fa,
    floors: Number(d.floors),
    n_levels: g.n_levels,
    upper_floor_share: Number(d.upper_floor_pct) / 100,
    roof_room: d.roof_room === "yes" ? 1 : 0,
    n_blocks: g.n_rects,
    envelope_to_floor: g.envelope_to_floor,
    relative_compactness: g.relative_compactness,
    surface_to_volume: g.surface_to_volume,
    footprint_bbox_fill: g.footprint_bbox_fill,
    ground_per_floor: g.footprint_m2 / fa,
    roof_per_floor: g.roof_area_m2 / fa,
    wall_per_floor: g.ext_wall_area_m2 / fa,
    glass_per_floor: g.window_area_m2 / fa,
    glass_u: p.glass_u,
    glass_shgc: p.glass_shgc,
    wall_u: p.wall_u,
    roof_u: p.roof_u,
    wall_absorptance: p.wall_absorptance,
    roof_absorptance: p.roof_absorptance,
    overhang_fraction: p.overhang_fraction,
    roof_shade_cover: shade,
    ach: p.ach,
    ua_glass_per_floor: (g.window_area_m2 * p.glass_u) / fa,
    ua_wall_per_floor: ((g.ext_wall_area_m2 - g.window_area_m2) * p.wall_u) / fa,
    ua_roof_per_floor: (g.roof_area_m2 * p.roof_u) / fa,
    roof_sun_per_floor: (g.roof_area_m2 * p.roof_absorptance * (1 - shade)) / fa,
    air_volume_per_floor: (g.volume_m3 * p.ach) / fa,
    front_sin: roundTo(Math.sin(deg), ORIENT_DECIMALS),
    front_cos: roundTo(Math.cos(deg), ORIENT_DECIMALS),
  };
  for (const o of ["N", "E", "S", "W"]) {
    const glass = g[`window_area_${o}_m2`];
    const wall = g[`wall_area_${o}_m2`];
    row[`glass_${o}_per_floor`] = glass / fa;
    row[`sun_glass_${o}_per_floor`] = (glass * p.glass_shgc) / fa;
    row[`wall_${o}_per_floor`] = (wall - glass) / fa;
    row[`sun_wall_${o}_per_floor`] = ((wall - glass) * p.wall_absorptance) / fa;
  }
  const clim = climate[String(d.location)];
  if (!clim) throw new Error(`no climate data for ${d.location}`);
  for (const k of CLIMATE_KEYS) row[k] = clim[k];
  row.shape = String(d.shape);
  row.location = String(d.location);
  return row;
}
