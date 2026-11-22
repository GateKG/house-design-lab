import type { Element } from "../domain/rank";

const grouped = new Intl.NumberFormat("en-US");

/** Round to a few significant figures: the model is not more precise than that. */
export function sig(x: number, digits = 3): number {
  if (x === 0 || !Number.isFinite(x)) return x;
  const p = 10 ** (digits - Math.ceil(Math.log10(Math.abs(x))));
  return Math.round(x * p) / p;
}

export const kwh = (x: number, digits = 3) => `${grouped.format(sig(x, digits))} kWh`;
export const aed = (x: number) => `AED ${grouped.format(Math.abs(x) < 100 ? Math.round(x) : sig(x, 2))}`;
export const pct = (x: number) => `${Math.abs(x) < 10 ? x.toFixed(1) : Math.round(x)}%`;

export const ELEMENT_INFO: Record<Element, { label: string; hint: string }> = {
  windows: { label: "Windows", hint: "Sun shining through the glass, and heat passing through the panes" },
  walls: { label: "Walls", hint: "Heat soaking through the outside walls" },
  roof: { label: "Roof", hint: "Heat from the sun-baked roof, including the roof room" },
  floor: { label: "Ground", hint: "Heat exchanged with the ground under the villa" },
  air: { label: "Outside air", hint: "Hot, humid air leaking in through gaps" },
  indoor: { label: "People and appliances", hint: "Heat given off inside by people, lights and appliances" },
};

export const ORIENTATION_LABEL: Record<string, string> = {
  N: "North",
  NE: "North-east",
  E: "East",
  SE: "South-east",
  S: "South",
  SW: "South-west",
  W: "West",
  NW: "North-west",
};

export const KW_PER_TON = 3.517; // one ton of refrigeration

/** AC capacity in tons, rounded up to the half-ton steps units are sold in. */
export const acTons = (peakKw: number) => Math.ceil((peakKw / KW_PER_TON) * 2) / 2;
