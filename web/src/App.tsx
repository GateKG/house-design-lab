import { useEffect, useMemo, useState } from "react";
import "./App.css";
import { type Design, defaults, label } from "./domain/design";
import { HeatModel, loadFromSite } from "./domain/model";
import { DEFAULT_COP, type Payer, electricityKwh, schedule, yearlyBill } from "./domain/money";
import { type Analysis, type Option, analyse } from "./domain/rank";
import { About } from "./ui/About";
import { Assistant } from "./ui/Assistant";
import { ChangeList } from "./ui/ChangeList";
import { DesignForm } from "./ui/DesignForm";
import { Findings } from "./ui/Findings";
import { acTons, aed, kwh } from "./ui/format";
import { HeatBreakdown } from "./ui/HeatBreakdown";
import { PlanView } from "./ui/PlanView";

const INPUT_WORDS: Record<string, string> = {
  floor_area_m2: "floor area",
  envelope_to_floor: "outside surface for the floor area",
  relative_compactness: "compactness",
  surface_to_volume: "outside surface for the volume",
  glass_per_floor: "glass for the floor area",
  roof_per_floor: "roof for the floor area",
  wall_per_floor: "wall for the floor area",
};

export default function App() {
  const [model, setModel] = useState<HeatModel | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [history, setHistory] = useState<Design[]>([defaults()]);
  const design = history[history.length - 1];
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [payer, setPayer] = useState<Payer>("national");
  const [cop, setCop] = useState(DEFAULT_COP);

  useEffect(() => {
    loadFromSite().then(setModel, (e: Error) => setLoadError(e.message));
  }, []);

  useEffect(() => {
    if (!model) return;
    let current = true;
    analyse(model, design).then(
      (a) => current && setAnalysis(a),
      (e: Error) => current && setLoadError(e.message),
    );
    return () => {
      current = false;
    };
  }, [model, design]);

  const tariff = useMemo(() => schedule(String(design.location), payer), [design.location, payer]);
  const area = Number(design.floor_area_m2);
  const bill = (heat: number) => yearlyBill(tariff, electricityKwh(heat, area, cop));
  const billFor = (d: Design) => {
    const t = schedule(String(d.location), payer);
    return (heat: number) => yearlyBill(t, electricityKwh(heat, Number(d.floor_area_m2), cop));
  };
  const aedSaving = (o: Option) => (analysis ? bill(analysis.heat.total) - bill(o.heat.total) : 0);
  const edit = (d: Design) => setHistory((h) => [...h, d]);
  const back = () => setHistory((h) => (h.length > 1 ? h.slice(0, -1) : h));
  const current = analysis && analysis.design === design ? analysis : null;

  return (
    <div className="app">
      <header className="top">
        <div>
          <h1>House Design Lab</h1>
          <p className="tagline">Where the heat gets into a UAE villa, and which single change cuts it most.</p>
        </div>
        <div className="top-actions">
          <a className="jump" href="#villa">
            Edit your villa
          </a>
          <button type="button" onClick={back} disabled={history.length < 2}>
            Undo
          </button>
          <button type="button" onClick={() => edit(defaults())}>
            Start again
          </button>
        </div>
      </header>

      <main className="layout">
        <aside className="panel" id="villa">
          <h2 className="panel-title">Your villa</h2>
          <DesignForm design={design} onChange={edit} />
        </aside>

        <div className="results" aria-live="polite">
          {loadError && <p className="error">{loadError}</p>}
          {!loadError && !analysis && <p className="muted">Loading the model…</p>}
          {analysis && (
            <>
              <section className="card summary" aria-labelledby="summary-title">
                <PlanView design={design} size={180} />
                <div className="summary-text">
                  <h2 id="summary-title">Heat your AC removes in a year</h2>
                  <p className="big">{kwh(analysis.heat.total)}</p>
                  <p className="muted">
                    {kwh(analysis.heat.total / area)} per m² · {label("location", String(design.location))}
                  </p>
                  {analysis.peakKw !== undefined && (
                    <p
                      className="ac-size"
                      title="Cooling load at the hottest design hour of a typical year; AC sizes come in half-ton steps"
                    >
                      AC size about <strong>{acTons(analysis.peakKw)} tons</strong> ({Math.round(analysis.peakKw)} kW of
                      cooling at the hottest hour)
                    </p>
                  )}
                  <p className="bill">
                    Electricity bill about <strong>{aed(bill(analysis.heat.total))}</strong> a year
                    <span className="muted"> (AC, lights and appliances; {tariff.utility})</span>
                  </p>
                  <p className="note">Estimates for comparing designs, not a bill or an engineering calculation.</p>
                  <div className="bill-settings">
                    {tariff.differsByPayer && (
                      <label>
                        Household
                        <select value={payer} onChange={(e) => setPayer(e.target.value as Payer)}>
                          <option value="national">UAE national</option>
                          <option value="expat">Expatriate</option>
                        </select>
                      </label>
                    )}
                    <label title="Units of heat the AC removes for each unit of electricity">
                      AC efficiency (COP)
                      <input
                        type="number"
                        min={2}
                        max={5}
                        step={0.1}
                        value={cop}
                        onChange={(e) => setCop(Math.min(5, Math.max(2, Number(e.target.value) || DEFAULT_COP)))}
                      />
                    </label>
                  </div>
                </div>
              </section>

              {analysis.outOfRange.length > 0 && (
                <p className="warning" role="status">
                  This villa is outside what the model learned from (
                  {analysis.outOfRange.map((o) => INPUT_WORDS[o.input] ?? o.input.replaceAll("_", " ")).join(", ")}), so
                  treat the numbers as rough.
                </p>
              )}

              {model && <Assistant model={model} design={design} onDesign={edit} billFor={billFor} />}

              <div className={current ? "" : "stale"}>
                <HeatBreakdown heat={analysis.heat} />
                <ChangeList options={analysis.options} aedSaving={aedSaving} onTry={(o) => edit(o.design)} />
              </div>
            </>
          )}
          <Findings />
          <About />
        </div>
      </main>
    </div>
  );
}
