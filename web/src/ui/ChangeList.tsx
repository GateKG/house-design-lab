// Every single change that fits the villa, ranked by the heat it removes, free ones apart from paid ones.
import { useState } from "react";
import { optionName } from "../assistant/reply";
import type { Design } from "../domain/design";
import type { Option } from "../domain/rank";
import { aed, kwh, pct } from "./format";
import { optionHelp } from "./help";

const SHORT_LIST = 5; // per group, until the owner asks for all

interface Props {
  design: Design;
  options: Option[];
  aedSaving: (o: Option) => number;
  onTry: (o: Option) => void;
}

// what a change does, in the words the form uses for the option it picks (help.ts)
const changeHelp = (o: Option) =>
  Object.entries(o.change.op.set ?? {})
    .map(([field, value]) => optionHelp(field, value))
    .filter(Boolean)
    .join(" ");

function Row({
  o,
  design,
  top,
  aedSaving,
  onTry,
}: {
  o: Option;
  design: Design;
  top: number;
  aedSaving: (o: Option) => number;
  onTry: (o: Option) => void;
}) {
  const money = aedSaving(o);
  return (
    <li className="change">
      <div className="change-text">
        <span className="change-label">
          {optionName(o, design)}
          {/* the catalogue's free changes are choices made on the drawings (schema/changes.json) */}
          {o.change.cost === "free" && (
            <>
              {" "}
              <span className="stage" title="A choice made on the drawings, before the villa is built">
                design stage only
              </span>
            </>
          )}
        </span>
        {changeHelp(o) && <span className="change-help">{changeHelp(o)}</span>}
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

export function ChangeList({ design, options, aedSaving, onTry }: Props) {
  const [showWorse, setShowWorse] = useState(false);
  const [expanded, setExpanded] = useState({ free: false, paid: false });
  const helpful = options.filter((o) => o.saving > 0);
  const worse = options.filter((o) => o.saving <= 0);
  const top = Math.max(1, ...helpful.map((o) => o.saving));
  const list = (cost: "free" | "paid") => helpful.filter((o) => o.change.cost === cost);
  return (
    <section className="card" aria-labelledby="changes-title">
      <h2 id="changes-title">What would cut the heat most</h2>
      <p className="muted">One change at a time, each compared with the villa as it is now.</p>
      {(["free", "paid"] as const).map((cost) => {
        const all = list(cost);
        const shown = expanded[cost] ? all : all.slice(0, SHORT_LIST);
        return (
          <div key={cost} className="change-group">
            <h3>{cost === "free" ? "Free at the design stage" : "Paid upgrades"}</h3>
            {all.length ? (
              <ol className="changes">
                {shown.map((o) => (
                  <Row key={o.change.id} o={o} design={design} top={top} aedSaving={aedSaving} onTry={onTry} />
                ))}
              </ol>
            ) : (
              <p className="muted">Nothing here would lower the heat for this villa.</p>
            )}
            {all.length > SHORT_LIST && (
              <button
                type="button"
                className="link"
                aria-expanded={expanded[cost]}
                onClick={() => setExpanded((e) => ({ ...e, [cost]: !e[cost] }))}
              >
                {expanded[cost] ? "Show fewer" : `Show all ${all.length}`}
              </button>
            )}
          </div>
        );
      })}
      {worse.length > 0 && (
        <div className="change-group">
          <button type="button" className="link" aria-expanded={showWorse} onClick={() => setShowWorse(!showWorse)}>
            {showWorse ? "Hide" : "Show"} the {worse.length} change{worse.length > 1 ? "s" : ""} that would add heat
          </button>
          {showWorse && (
            <ol className="changes changes-worse">
              {worse.map((o) => (
                <Row key={o.change.id} o={o} design={design} top={top} aedSaving={aedSaving} onTry={onTry} />
              ))}
            </ol>
          )}
        </div>
      )}
    </section>
  );
}
