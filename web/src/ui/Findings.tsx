// What matters most across UAE villas: straight from the simulations of the test villas (no model),
// written by `uv run hdl findings` to results/findings.json.
import findingsFile from "../../../results/findings.json";
import { catalogue, label } from "../domain/design";
import { ELEMENTS, type Element } from "../domain/rank";
import { ELEMENT_INFO, pct } from "./format";

interface ChangeFinding {
  change_id: string;
  label: string;
  cost: "free" | "paid";
  cut_pct_median: number;
  cut_pct_p25: number;
  cut_pct_p75: number;
  best_for_share: number;
  best_free_for_share: number;
}

interface FindingsFile {
  villas: number;
  runs: number;
  heat_kwh_per_m2_median: number;
  element_share_pct_median: Record<Element, number>;
  largest_source_share: Record<Element, number>;
  best_change_cut_pct_median: number;
  best_free_change_cut_pct_median: number;
  by_region: Record<string, { villas: number; heat_kwh_per_m2_median: number }>;
  changes: ChangeFinding[];
}

const f = findingsFile as unknown as FindingsFile;
// the findings were computed with the catalogue's earlier names; show each change by its current name
const NAMES = new Map(catalogue.map((c) => [c.id, c.label]));
const changeLabel = (c: ChangeFinding) => NAMES.get(c.change_id) ?? c.label;

export function Findings() {
  const shares = [...ELEMENTS].sort((a, b) => f.element_share_pct_median[b] - f.element_share_pct_median[a]);
  const paid = f.changes.filter((c) => c.cost === "paid").slice(0, 6);
  const free = f.changes
    .filter((c) => c.cost === "free")
    .sort((a, b) => b.best_free_for_share - a.best_free_for_share)
    .slice(0, 3);
  const regions = Object.entries(f.by_region).sort((a, b) => b[1].heat_kwh_per_m2_median - a[1].heat_kwh_per_m2_median);
  return (
    <details className="card about findings">
      <summary>What matters most across UAE villas</summary>
      <p className="muted">
        From our EnergyPlus simulations of {f.villas.toLocaleString("en-US")} villas whose region, age, plan and size
        follow the UAE villa stock, each also simulated with every single change that fits it (
        {f.runs.toLocaleString("en-US")} runs). No model is involved here.
      </p>
      <p>
        A typical villa takes in about {Math.round(f.heat_kwh_per_m2_median)} kWh of heat per m² of floor a year. The
        median shares:{" "}
        {shares.map((e) => `${ELEMENT_INFO[e].label.toLowerCase()} ${pct(f.element_share_pct_median[e])}`).join(", ")}.
        Windows are the biggest source in {pct(100 * f.largest_source_share.windows)} of villas.
      </p>
      <p>
        The best single change cuts a villa's heat by {pct(f.best_change_cut_pct_median)} (median); the best free one by{" "}
        {pct(f.best_free_change_cut_pct_median)}.
      </p>
      <h3>Paid upgrades that cut the most</h3>
      <ul>
        {paid.map((c) => (
          <li key={c.change_id}>
            {changeLabel(c)}: {pct(c.cut_pct_median)} median cut (half of villas between {pct(c.cut_pct_p25)} and{" "}
            {pct(c.cut_pct_p75)});{" "}
            {c.best_for_share > 0
              ? `the best change for ${pct(100 * c.best_for_share)} of villas`
              : "never the single best change for a villa"}
          </li>
        ))}
      </ul>
      <h3>Free changes most often best</h3>
      <ul>
        {free.map((c) => (
          <li key={c.change_id}>
            {changeLabel(c)}: the best free change for {pct(100 * c.best_free_for_share)} of villas (
            {pct(c.cut_pct_median)} median cut)
          </li>
        ))}
      </ul>
      <h3>By region (heat per m² a year, median)</h3>
      <p>
        {regions
          .map(([z, r]) => `${label("location", z).split(" (")[0]} ${Math.round(r.heat_kwh_per_m2_median)}`)
          .join(" · ")}
      </p>
    </details>
  );
}
