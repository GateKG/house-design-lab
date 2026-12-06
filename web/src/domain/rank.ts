// The heat in a design, element by element, and every single change ranked by the heat it removes.
import { type Change, type Design, toSim, variants } from "./design";
import { designFeatures } from "./features";
import { type HeatModel, type OutOfRange, outOfRange } from "./model";

export const ELEMENTS = ["windows", "walls", "roof", "floor", "air", "indoor"] as const;
export type Element = (typeof ELEMENTS)[number];
export type Heat = Record<Element, number> & { total: number };

export interface Option {
  change: Change;
  design: Design;
  heat: Heat;
  saving: number; // kWh a year less heat than the current design (negative: more heat)
  savingPct: number;
}

export interface Analysis {
  design: Design;
  heat: Heat;
  peakKw?: number; // cooling load at the hottest design hour, for sizing the AC
  options: Option[]; // largest saving first
  outOfRange: OutOfRange[];
}

/** Minimal view of the model, so tests can stand in a fake one. */
export type Predictor = Pick<HeatModel, "predict" | "info">;

export function toHeat(byElement: Record<string, number>): Heat {
  const heat = { total: 0 } as Heat;
  for (const e of ELEMENTS) {
    const value = byElement[`heat_${e}_m2`];
    if (value === undefined) throw new Error(`the model has no output for ${e}`);
    heat[e] = value;
    heat.total += value;
  }
  return heat;
}

export async function analyse(model: Predictor, design: Design): Promise<Analysis> {
  const changed = variants(design);
  const rows = [design, ...changed.map((v) => v.design)].map((d) => designFeatures(toSim(d)));
  const raw = await model.predict(rows);
  const heats = raw.map(toHeat);
  const base = heats[0];
  const options = changed
    .map((v, i) => {
      const saving = base.total - heats[i + 1].total;
      return { change: v.change, design: v.design, heat: heats[i + 1], saving, savingPct: (100 * saving) / base.total };
    })
    .sort((a, b) => b.saving - a.saving);
  const peakKw = model.info.peak ? raw[0][model.info.peak] : undefined;
  return { design, heat: base, peakKw, options, outOfRange: outOfRange(model.info, rows[0]) };
}
