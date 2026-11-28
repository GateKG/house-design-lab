// From heat to dirhams: the AC's electricity, plus lights and appliances, priced with the // published residential tariff of the region's utility (data/reference/uae_electricity_tariffs.csv, read at build time).
import tariffCsv from "../../../data/reference/uae_electricity_tariffs.csv?raw";
import usage from "../../../data/reference/uae_usage.json";

/** Units of heat an air conditioner removes per unit of electricity. Below the practical ceiling of 3.5
 *  that Afshari et al. (2014) give for UAE villa retrofits; the owner can change it in the app. */
export const DEFAULT_COP = 3.0;
export const VAT = 0.05;

export type Payer = "national" | "expat";

const TAQA = "TAQA Distribution (ex-ADDC/AADC)";
export const UTILITY: Record<string, string> = {
  abu_dhabi: TAQA,
  al_ain: TAQA,
  al_dhafra: TAQA,
  dubai: "DEWA",
  sharjah: "SEWA",
  ras_al_khaimah: "EtihadWE",
  fujairah: "EtihadWE",
};

// Which published schedule applies to a villa household of each kind.
const CUSTOMER: Record<string, Record<Payer, string>> = {
  [TAQA]: { national: "UAE national - villa", expat: "expatriate - villa" },
  DEWA: { national: "residential (single published schedule)", expat: "residential (single published schedule)" },
  SEWA: {
    national: "residential (local/expat - per SEWA calculator)",
    expat: "residential (local/expat - per SEWA calculator)",
  },
  EtihadWE: { national: "UAE national (citizen) - residential", expat: "non-citizen - residential" },
};

interface Slab {
  from: number;
  to: number;
  fils: number;
}

export interface Schedule {
  utility: string;
  customer: string;
  basis: "day" | "month"; // slabs count kWh per day (TAQA) or per month (the others)
  slabs: Slab[];
  surchargeFils: number; // fuel surcharge on every kWh
  source: string;
  differsByPayer: boolean;
}

/** Comma-separated values with optional double-quoted fields. */
export function parseCsv(text: string): Record<string, string>[] {
  const records: string[][] = [];
  let field = "";
  let row: string[] = [];
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') {
        field += '"';
        i++;
      } else if (ch === '"') quoted = false;
      else field += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ",") {
      row.push(field);
      field = "";
    } else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(field);
      if (row.some((f) => f !== "")) records.push(row);
      row = [];
      field = "";
    } else field += ch;
  }
  row.push(field);
  if (row.some((f) => f !== "")) records.push(row);
  const [header, ...body] = records;
  return body.map((r) => Object.fromEntries(header.map((h, k) => [h, r[k] ?? ""])));
}

const TARIFFS = parseCsv(tariffCsv);

export function schedule(location: string, payer: Payer, rows = TARIFFS): Schedule {
  const utility = UTILITY[location];
  if (!utility) throw new Error(`no utility known for ${location}`);
  const customer = CUSTOMER[utility][payer];
  const mine = rows.filter((r) => r.utility === utility && r.customer_type === customer);
  const energy = mine.filter((r) => r.component === "energy");
  if (energy.length === 0) throw new Error(`no tariff for ${utility} / ${customer}`);
  const slabs = energy
    .map((r) => ({
      from: Number(r.slab_from_kwh),
      to: r.slab_to_kwh === "" ? Number.POSITIVE_INFINITY : Number(r.slab_to_kwh),
      fils: Number(r.fils_per_kwh),
    }))
    .sort((a, b) => a.from - b.from);
  return {
    utility,
    customer,
    basis: energy[0].slab_basis === "kWh_per_day" ? "day" : "month",
    slabs,
    surchargeFils: mine.filter((r) => r.component === "fuel_surcharge").reduce((s, r) => s + Number(r.fils_per_kwh), 0),
    source: energy[0].source_url,
    differsByPayer: CUSTOMER[utility].national !== CUSTOMER[utility].expat,
  };
}

/** Bill in AED for one day or month of use: slab charges, fuel surcharge and VAT. */
export function periodBill(s: Schedule, kwh: number): number {
  let fils = kwh * s.surchargeFils;
  for (const slab of s.slabs) fils += Math.max(0, Math.min(kwh, slab.to) - slab.from) * slab.fils;
  return (fils / 100) * (1 + VAT);
}

/** Yearly bill in AED, treating every day (or month) as the yearly average. */
export function yearlyBill(s: Schedule, kwhYear: number): number {
  const periods = s.basis === "day" ? 365 : 12;
  return periods * periodBill(s, kwhYear / periods);
}

const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);

/** Lights and appliances in kWh per m2 a year, from the same usage profile the simulations use. */
export const OTHER_KWH_PER_M2 =
  ((usage.lighting_w_m2 * sum(usage.hourly.lighting) + usage.equipment_w_m2 * sum(usage.hourly.equipment)) * 365) /
  1000;

/** Electricity a year: the AC removing `heatKwh` of heat, plus lights and appliances. */
export function electricityKwh(heatKwh: number, floorAreaM2: number, cop = DEFAULT_COP): number {
  return heatKwh / cop + floorAreaM2 * OTHER_KWH_PER_M2;
}
