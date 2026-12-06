// Keeps a design valid while the owner edits it, using the schema's own conditional rules
// (for example: a one-floor villa is at most 700 m2 and has no smaller upper floors).
import { type Design, schema, simField } from "../domain/design";

interface Rule {
  if: { properties: Record<string, { const: string | number }> };
  then: { properties: Record<string, { maximum?: number; minimum?: number; const?: string | number }> };
}

const RULES = (schema as unknown as { allOf?: Rule[] }).allOf ?? [];

const active = (d: Design) => RULES.filter((r) => Object.entries(r.if.properties).every(([k, t]) => d[k] === t.const));

export interface Bounds {
  min?: number;
  max?: number;
  fixed?: string | number;
}

// A glass side of an L, T, U, H or Z takes the range of the simulator's side it stands for (see toSim).
export function bounds(d: Design, field: string): Bounds {
  const sim = simField(d, field);
  const p = schema.properties[sim];
  const b: Bounds = { min: p.minimum, max: p.maximum };
  for (const rule of active(d)) {
    const t = rule.then.properties[sim];
    if (!t) continue;
    if (t.maximum !== undefined) b.max = b.max === undefined ? t.maximum : Math.min(b.max, t.maximum);
    if (t.minimum !== undefined) b.min = b.min === undefined ? t.minimum : Math.max(b.min, t.minimum);
    if (t.const !== undefined) b.fixed = t.const;
  }
  return b;
}

/** Set one field, then pull every other field back inside the rules that now apply. */
export function setField(d: Design, field: string, value: string | number): Design {
  const next: Design = { ...d, [field]: value };
  for (const f of Object.keys(schema.properties)) {
    const b = bounds(next, f);
    if (b.fixed !== undefined) next[f] = b.fixed;
    else if (typeof next[f] === "number") {
      if (b.max !== undefined && Number(next[f]) > b.max) next[f] = b.max;
      if (b.min !== undefined && Number(next[f]) < b.min) next[f] = b.min;
    }
  }
  return next;
}
