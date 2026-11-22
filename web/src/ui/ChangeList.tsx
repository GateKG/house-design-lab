// Every single change that fits the villa, ranked by the heat it removes, free ones apart from paid ones.
import { useState } from "react";
import type { Option } from "../domain/rank";
import { aed, kwh, pct } from "./format";

interface Props {
  options: Option[];
  aedSaving: (o: Option) => number;
  onTry: (o: Option) => void;
}

function Row({ o, top, aedSaving, onTry }: { o: Option; top: number; aedSaving: (o: Option) => number; onTry: (o: Option) => void }) {
  const money = aedSaving(o);
  return (
    <li className="change">
      <div className="change-text">
        <span className="change-label">{o.change.label}</span>
        <span className="change-numbers">
          {o.saving >= 0 ? "−" : "+"}
          {kwh(Math.abs(o.saving), 2)} a year ({pct(Math.abs(o.savingPct))}){" · "}
          {money >= 0 ? "saves about " : "costs about "}
          {aed(Math.abs(money))} a year
        </span>
      </div>
      <div className="change-bar" aria-hidden="true">
        <span style={{ width: `${Math.max(0, (100 * o.saving) / top)}%` }} />
      </div>
      <button type="button" className="try" onClick={() => onTry(o)}>
        Try it
      </button>
    </li>
  );
}

export function ChangeList({ options, aedSaving, onTry }: Props) {
  const [showWorse, setShowWorse] = useState(false);
  const helpful = options.filter((o) => o.saving > 0);
  const worse = options.filter((o) => o.saving <= 0);
  const top = Math.max(1, ...helpful.map((o) => o.saving));
  const list = (cost: "free" | "paid") => helpful.filter((o) => o.change.cost === cost);
  return (
    <section className="card" aria-labelledby="changes-title">
      <h2 id="changes-title">What would cut the heat most</h2>
      <p className="muted">One change at a time, each compared with the villa as it is now.</p>
      {(["free", "paid"] as const).map((cost) => (
        <div key={cost} className="change-group">
          <h3>{cost === "free" ? "Free at the design stage" : "Paid upgrades"}</h3>
          {list(cost).length ? (
            <ol className="changes">
              {list(cost).map((o) => (
                <Row key={o.change.id} o={o} top={top} aedSaving={aedSaving} onTry={onTry} />
              ))}
            </ol>
          ) : (
            <p className="muted">Nothing here would lower the heat for this villa.</p>
          )}
        </div>
      ))}
      {worse.length > 0 && (
        <div className="change-group">
          <button type="button" className="link" aria-expanded={showWorse} onClick={() => setShowWorse(!showWorse)}>
            {showWorse ? "Hide" : "Show"} the {worse.length} change{worse.length > 1 ? "s" : ""} that would add heat
          </button>
          {showWorse && (
            <ol className="changes changes-worse">
              {worse.map((o) => (
                <Row key={o.change.id} o={o} top={top} aedSaving={aedSaving} onTry={onTry} />
              ))}
            </ol>
          )}
        </div>
      )}
    </section>
  );
}
