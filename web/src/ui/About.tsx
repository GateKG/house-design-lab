// How the numbers are made, how accurate they were on villas the model never saw, and the assumptions.
import { useEffect, useState } from "react";
import { DEFAULT_COP, OTHER_KWH_PER_M2 } from "../domain/money";
import { pct } from "./format";

interface Scores {
  train_villas?: number;
  test?: {
    villas: number;
    target1_total: { cv_rmse_pct: number; within_10pct: number };
    target2_largest_source: { accuracy: number };
    target3?: { target3_top3_hit?: number };
  };
}

export function About() {
  const [scores, setScores] = useState<Scores | null>(null);
  useEffect(() => {
    fetch(`${import.meta.env.BASE_URL}model/scores.json`)
      .then((r) => (r.ok ? r.json() : null))
      .then(setScores, () => setScores(null));
  }, []);
  const t = scores?.test;
  return (
    <details className="card about">
      <summary>How this works, and how far to trust it</summary>
      <p>
        The numbers come from a machine-learning model that stands in for EnergyPlus, the building simulator. It was
        trained on our own EnergyPlus runs of UAE villas in each region's typical weather, with the usage of a typical
        UAE household (9 people in 365 m², cooled to 22 °C). It runs entirely in your browser; nothing you enter leaves
        this page.
      </p>
      {t ? (
        <ul>
          <li>
            On {t.villas.toLocaleString("en-US")} test villas it never saw, the yearly heat was off by{" "}
            {pct(t.target1_total.cv_rmse_pct)} on average (CV(RMSE)); {pct(100 * t.target1_total.within_10pct)} were
            within 10% of the simulator.
          </li>
          <li>
            It named the biggest heat source correctly for {pct(100 * t.target2_largest_source.accuracy)} of them.
          </li>
          {t.target3?.target3_top3_hit !== undefined && (
            <li>
              The simulator's best change was in the model's top three for {pct(100 * t.target3.target3_top3_hit)} of
              villas.
            </li>
          )}
        </ul>
      ) : (
        <p className="muted">Test scores appear here once the final model has been evaluated.</p>
      )}
      <p>Assumptions behind the money figures:</p>
      <ul>
        <li>The AC removes {DEFAULT_COP} units of heat per unit of electricity unless you change it.</li>
        <li>Lights and appliances use {Math.round(OTHER_KWH_PER_M2)} kWh per m² a year, as in the simulations.</li>
        <li>
          Bills use the published residential tariff of the region's utility with 5% VAT, and treat every month as the
          yearly average, so summer bills are higher and winter bills lower. Ajman and Umm Al Quwain share the Sharjah
          region, so they are billed at Sharjah's (SEWA) tariff, not at their own utility's.
        </li>
      </ul>
      <p className="muted">
        Changes are scored one at a time; two changes together usually save less than the sum of both. Al Dhafra uses
        its own weather station (Al Hamra), whose records are partly filled in, and Abu Dhabi's hottest design day for
        the AC size.
      </p>
    </details>
  );
}
