// Villa plans as unions of axis-aligned rectangles (a port of src/hdl/sim/geometry.py).
// +y is the building's north, +x its east; the whole building is later turned to face its front.
// Tests check every function against the Python results (src/test/parity.test.ts).

export interface Rect {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export type Side = "N" | "E" | "S" | "W";
export type Level = Map<number, Rect>;

const TOL = 1e-6;
export const SIDE_AZ: Record<Side, number> = { S: 180, E: 90, N: 0, W: 270 };

export const area = (r: Rect): number => (r.x1 - r.x0) * (r.y1 - r.y0);
const rect = (x0: number, y0: number, x1: number, y1: number): Rect => ({ x0, y0, x1, y1 });

export function box(fp: number, aspect = 1.5, longAxis: "x" | "y" = "x"): Rect[] {
  const long = Math.sqrt(fp * aspect);
  const short = fp / long;
  return longAxis === "x" ? [rect(0, 0, long, short)] : [rect(0, 0, short, long)];
}

export function lShape(fp: number, depth = 8): Rect[] {
  const ly = (fp / depth - depth) / 2;
  const lx = depth + ly;
  return [rect(0, 0, lx, depth), rect(0, depth, depth, depth + ly)];
}

export function tShape(fp: number, depth = 7): Rect[] {
  const ls = fp / (3 * depth);
  const lb = 2 * ls;
  if (lb <= depth) throw new Error("T bar would be shorter than its depth");
  return [rect(0, ls, lb, ls + depth), rect((lb - depth) / 2, 0, (lb + depth) / 2, ls)];
}

export function uShape(fp: number, depth = 7, length = 17): Rect[] {
  const la = (fp - length * depth) / (2 * depth);
  if (la <= 0) throw new Error("U arms would have negative length");
  return [
    rect(0, 0, length, depth),
    rect(0, depth, depth, depth + la),
    rect(length - depth, depth, length, depth + la),
  ];
}

export function hShape(fp: number, depth = 6): Rect[] {
  const lv = (fp + 2 * depth ** 2) / (3 * depth);
  if (lv <= 2 * depth) throw new Error("H would have no gap between its bars");
  const mid0 = (lv - depth) / 2;
  return [rect(0, 0, depth, lv), rect(lv - depth, 0, lv, lv), rect(depth, mid0, lv - depth, mid0 + depth)];
}

export function zShape(fp: number, depth = 8): Rect[] {
  const length = fp / (2 * depth);
  if (length <= depth) throw new Error("Z bars would be shorter than their depth");
  return [rect(0, 0, length, depth), rect(length / 2, depth, 1.5 * length, 2 * depth)];
}

export function courtyard(fp: number, depth = 5): Rect[] {
  const sPlusH = fp / (2 * depth);
  const s = (sPlusH + 2 * depth) / 2;
  const h = s - 2 * depth;
  if (h <= 0) throw new Error("courtyard hole would be negative");
  return [
    rect(0, 0, s, depth),
    rect(0, s - depth, s, s),
    rect(0, depth, depth, s - depth),
    rect(s - depth, depth, s, s - depth),
  ];
}

export function makeShape(family: string, fp: number, kw: Record<string, number | string>): Rect[] {
  const n = (k: string, d: number) => (kw[k] === undefined ? d : Number(kw[k]));
  switch (family) {
    case "box":
      return box(fp, n("aspect", 1.5), (kw.long_axis as "x" | "y") ?? "x");
    case "l":
      return lShape(fp, n("depth", 8));
    case "t":
      return tShape(fp, n("depth", 7));
    case "u":
      return uShape(fp, n("depth", 7), n("length", 17));
    case "h":
      return hShape(fp, n("depth", 6));
    case "z":
      return zShape(fp, n("depth", 8));
    case "courtyard":
      return courtyard(fp, n("depth", 5));
    default:
      throw new Error(`unknown family ${family}`);
  }
}

export interface Edge {
  rect: number;
  side: Side;
  length: number;
  exterior: boolean;
}

function subtract(interval: [number, number], cuts: [number, number][]): [number, number][] {
  let segs: [number, number][] = [interval];
  for (const [c0, c1] of cuts) {
    const next: [number, number][] = [];
    for (const [s0, s1] of segs) {
      if (c1 <= s0 + TOL || c0 >= s1 - TOL) {
        next.push([s0, s1]);
        continue;
      }
      if (c0 > s0 + TOL) next.push([s0, c0]);
      if (c1 < s1 - TOL) next.push([c1, s1]);
    }
    segs = next;
  }
  return segs.filter(([a, b]) => b - a > 1e-3);
}

/** Wall segments of every rectangle: exterior, or shared with a neighbour (partition). */
export function edges(rects: Rect[]): Edge[] {
  const out: Edge[] = [];
  rects.forEach((r, i) => {
    const sides: [Side, [number, number]][] = [
      ["S", [r.x0, r.x1]],
      ["E", [r.y0, r.y1]],
      ["N", [r.x0, r.x1]],
      ["W", [r.y0, r.y1]],
    ];
    for (const [side, interval] of sides) {
      let cuts: [number, number][] = [];
      rects.forEach((q, j) => {
        if (j === i) return;
        if (side === "S" && Math.abs(q.y1 - r.y0) < TOL) cuts.push([Math.max(r.x0, q.x0), Math.min(r.x1, q.x1)]);
        else if (side === "N" && Math.abs(q.y0 - r.y1) < TOL) cuts.push([Math.max(r.x0, q.x0), Math.min(r.x1, q.x1)]);
        else if (side === "E" && Math.abs(q.x0 - r.x1) < TOL) cuts.push([Math.max(r.y0, q.y0), Math.min(r.y1, q.y1)]);
        else if (side === "W" && Math.abs(q.x1 - r.x0) < TOL) cuts.push([Math.max(r.y0, q.y0), Math.min(r.y1, q.y1)]);
      });
      cuts = cuts.filter(([a, b]) => b - a > 1e-3);
      for (const [t0, t1] of subtract(interval, cuts))
        out.push({ rect: i, side, length: Math.abs(t1 - t0), exterior: true });
      for (const [t0, t1] of cuts) out.push({ rect: i, side, length: Math.abs(t1 - t0), exterior: false });
    }
  });
  return out;
}

function freeLongEdge(i: number, rects: Rect[]): Side | null {
  const r = rects[i];
  const longX = r.x1 - r.x0 >= r.y1 - r.y0;
  const candidates: Side[] = longX ? ["S", "N"] : ["W", "E"];
  const touching = new Set(
    edges(rects)
      .filter((e) => e.rect === i && !e.exterior)
      .map((e) => e.side),
  );
  const free = candidates.filter((s) => !touching.has(s));
  if (free.length === 0) return null;
  const x0 = Math.min(...rects.map((q) => q.x0));
  const x1 = Math.max(...rects.map((q) => q.x1));
  const y0 = Math.min(...rects.map((q) => q.y0));
  const y1 = Math.max(...rects.map((q) => q.y1));
  const onBox: Record<Side, boolean> = {
    S: Math.abs(r.y0 - y0) < TOL,
    N: Math.abs(r.y1 - y1) < TOL,
    W: Math.abs(r.x0 - x0) < TOL,
    E: Math.abs(r.x1 - x1) < TOL,
  };
  const outer = free.filter((s) => onBox[s]);
  const pick = outer.length ? outer : free;
  for (const preferred of ["E", "N"] as Side[]) if (pick.includes(preferred)) return preferred;
  return pick[0];
}

function shrink(r: Rect, side: Side, keep: number): Rect {
  if (side === "S") return rect(r.x0, r.y1 - keep * (r.y1 - r.y0), r.x1, r.y1);
  if (side === "N") return rect(r.x0, r.y0, r.x1, r.y0 + keep * (r.y1 - r.y0));
  if (side === "W") return rect(r.x1 - keep * (r.x1 - r.x0), r.y0, r.x1, r.y1);
  return rect(r.x0, r.y0, r.x0 + keep * (r.x1 - r.x0), r.y1);
}

/** Plan of the floors above the ground (each wing loses depth from its free outer side). */
export function upperFloor(rects: Rect[], share: number, minKeep = 0.4): [Rect[], number] {
  if (share >= 1 - 1e-9) return [[...rects], 1];
  const total = rects.reduce((s, r) => s + area(r), 0);
  const sides = rects.map((_, i) => freeLongEdge(i, rects));
  const fixed = rects.reduce((s, r, i) => s + (sides[i] === null ? area(r) : 0), 0);
  const movable = total - fixed;
  if (movable <= 0) return [[...rects], 1];
  const keep = Math.min(1, Math.max(minKeep, (share * total - fixed) / movable));
  const out = rects.map((r, i) => (sides[i] === null ? r : shrink(r, sides[i] as Side, keep)));
  return [out, out.reduce((s, r) => s + area(r), 0) / total];
}

/** A room on the roof at the corner of the largest block. */
export function roofRoom(rects: Rect[], areaM2: number): [number, Rect] {
  let i = 0;
  rects.forEach((r, k) => {
    if (area(r) > area(rects[i])) i = k;
  });
  const r = rects[i];
  const w = r.x1 - r.x0;
  const h = r.y1 - r.y0;
  const a = Math.min(Math.sqrt(areaM2), 0.9 * Math.min(w, h));
  const b = Math.min(areaM2 / a, 0.9 * Math.max(w, h));
  return w >= h ? [i, rect(r.x0, r.y0, r.x0 + b, r.y0 + a)] : [i, rect(r.x0, r.y0, r.x0 + a, r.y0 + b)];
}

export function trueOrientation(relAz: number, northAxis: number): Side {
  const az = (((relAz + northAxis) % 360) + 360) % 360;
  return (["N", "E", "S", "W"] as Side[])[Math.floor(((((az + 45) % 360) + 360) % 360) / 90)];
}

export interface MassingParams {
  family: string;
  shape_kw: Record<string, number | string>;
  footprint_m2: number;
  n_floors: number;
  upper_share: number;
  roof_room_m2: number;
}

/** Plan of every level, bottom to top (a port of idf.massing_levels). */
export function massingLevels(p: MassingParams): Level[] {
  const ground = makeShape(p.family, p.footprint_m2, p.shape_kw);
  const levels: Level[] = [new Map(ground.map((r, i) => [i, r]))];
  if (p.n_floors > 1) {
    const [upper] = upperFloor(ground, p.upper_share);
    for (let k = 1; k < p.n_floors; k++) levels.push(new Map(upper.map((r, i) => [i, r])));
  }
  if (p.roof_room_m2 > 0) {
    const top = levels[levels.length - 1];
    const keys = [...top.keys()].sort((a, b) => a - b);
    const [k, room] = roofRoom(
      keys.map((i) => top.get(i) as Rect),
      p.roof_room_m2,
    );
    levels.push(new Map([[keys[k], room]]));
  }
  return levels;
}

/** Whole-villa geometry over every level (a port of geometry.massing_features). */
export function massingFeatures(
  levels: Level[],
  floorH: number,
  wwr: Record<Side, number>,
  northAxis: number,
): Record<string, number> {
  const win: Record<Side, number> = { N: 0, E: 0, S: 0, W: 0 };
  const wallO: Record<Side, number> = { N: 0, E: 0, S: 0, W: 0 };
  let extWall = 0;
  let perim0 = 0;
  let floorArea = 0;
  let roof = 0;
  let volume = 0;
  levels.forEach((level, fl) => {
    const order = [...level.keys()].sort((a, b) => a - b);
    const plan = order.map((i) => level.get(i) as Rect);
    const levelArea = plan.reduce((s, r) => s + area(r), 0);
    floorArea += levelArea;
    volume += levelArea * floorH;
    for (const e of edges(plan)) {
      if (!e.exterior) continue;
      const o = trueOrientation(SIDE_AZ[e.side], northAxis);
      const a = e.length * floorH;
      extWall += a;
      wallO[o] += a;
      if (e.length > 0.6) win[o] += a * wwr[e.side];
      if (fl === 0) perim0 += e.length;
    }
    const above = fl + 1 < levels.length ? levels[fl + 1] : new Map<number, Rect>();
    for (const i of order) roof += area(level.get(i) as Rect) - (above.has(i) ? area(above.get(i) as Rect) : 0);
  });
  const ground = [...levels[0].values()];
  const footprint = ground.reduce((s, r) => s + area(r), 0);
  const env = extWall + roof + footprint;
  const bbox =
    (Math.max(...ground.map((r) => r.x1)) - Math.min(...ground.map((r) => r.x0))) *
    (Math.max(...ground.map((r) => r.y1)) - Math.min(...ground.map((r) => r.y0)));
  const windowArea = win.N + win.E + win.S + win.W;
  return {
    footprint_m2: footprint,
    floor_area_m2: floorArea,
    n_levels: levels.length,
    volume_m3: volume,
    ext_perimeter_m: perim0,
    ext_wall_area_m2: extWall,
    roof_area_m2: roof,
    envelope_area_m2: env,
    envelope_to_floor: (extWall + roof) / floorArea,
    relative_compactness: (6 * volume ** (2 / 3)) / env,
    surface_to_volume: env / volume,
    n_rects: ground.length,
    footprint_bbox_fill: footprint / bbox,
    window_area_m2: windowArea,
    window_area_N_m2: win.N,
    window_area_E_m2: win.E,
    window_area_S_m2: win.S,
    window_area_W_m2: win.W,
    wall_area_N_m2: wallO.N,
    wall_area_E_m2: wallO.E,
    wall_area_S_m2: wallO.S,
    wall_area_W_m2: wallO.W,
    glazing_to_floor: windowArea / floorArea,
  };
}
