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

// The page opens on a short start screen; its two buttons open step 1 on the matching tab.
// "#describe" or "#details" in the address opens that tab straight away (also after a reload).
type Mode = "start" | "describe" | "details";
const modeFromHash = (): Mode =>
  typeof window !== "undefined" && window.location.hash === "#describe"
    ? "describe"
    : typeof window !== "undefined" && window.location.hash === "#details"
      ? "details"
      : "start";

function StepHead({ n, id, title, text }: { n: number; id: string; title: string; text: string }) {
  return (
    <div className="step-head">
      <span className="step-num" aria-hidden="true">
        {n}
      </span>
      <div>
        <h2 className="step-title" id={id}>
          {title}
        </h2>
        <p className="step-text">{text}</p>
      </div>
    </div>
  );
}

export default function App() {
  const [model, setModel] = useState<HeatModel | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [history, setHistory] = useState<Design[]>([defaults()]);
  const design = history[history.length - 1];
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [payer, setPayer] = useState<Payer>("national");
  const [cop, setCop] = useState(DEFAULT_COP);
  const [mode, setMode] = useState<Mode>(modeFromHash);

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

  const open = (m: Mode) => {
    setMode(m);
    if (typeof window !== "undefined") {
      window.history.replaceState(null, "", m === "start" ? window.location.pathname : `#${m}`);
      window.scrollTo?.({ top: 0 });
    }
  };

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
  const example = history.length === 1;

  return (
    <div className="app">
      {mode === "start" && (
        <section className="landing" aria-labelledby="landing-title">
          <p className="landing-eyebrow">House Design Lab</p>
          <h1 id="landing-title">Keep the heat out of your villa</h1>
          <p className="landing-lead">
            Tell us about your villa. In seconds you see where the heat gets in, what your air conditioning removes and
            costs each year, and which single change cuts the heat most.
          </p>
          <div className="landing-choices">
            <button type="button" className="choice choice-main" onClick={() => open("describe")}>
              <strong>Describe your villa in words</strong>
              <span>Type it as you would tell a friend, or ask a question</span>
            </button>
            <span className="choice-or" aria-hidden="true">
              or
            </span>
            <button type="button" className="choice" onClick={() => open("details")}>
              <strong>Set the details yourself</strong>
              <span>Pick the shape, glass, insulation and more</span>
            </button>
          </div>
          <ul className="landing-points">
            <li>
              <strong>Where the heat comes in</strong>
              <span>windows, walls, roof, ground, air leaks, and people and appliances</span>
            </li>
            <li>
              <strong>Your bill and AC size</strong>
              <span>at your emirate's tariff</span>
            </li>
            <li>
              <strong>The best changes, ranked</strong>
              <span>how much heat each cuts, and what it saves in dirhams</span>
            </li>
          </ul>
          <p className="landing-foot">
            Built on 74,934 EnergyPlus simulations of UAE villas. It runs in your browser: nothing you type is sent
            anywhere.
          </p>
        </section>
      )}

      <div className={mode === "start" ? "is-hidden" : undefined}>
        <header className="top">
          <div>
            <h1>
              <button type="button" className="home" onClick={() => open("start")}>
                House Design Lab
              </button>
            </h1>
            <p className="tagline">Where the heat gets into a UAE villa, and which single change cuts it most.</p>
          </div>
          <div className="top-actions">
            <button type="button" onClick={back} disabled={history.length < 2}>
              Undo
            </button>
            <button type="button" onClick={() => edit(defaults())}>
              Start again
            </button>
          </div>
        </header>

        <main className="layout">
          <section className="step step-villa" id="villa" aria-labelledby="step1">
            <StepHead
              n={1}
              id="step1"
              title="Your villa"
              text="Describe it in words or set the details yourself; the results update with every change."
            />
            <div className="tabs" role="tablist" aria-label="How to tell us about your villa">
              <button
                type="button"
                role="tab"
                aria-selected={mode !== "details"}
                className={mode !== "details" ? "tab tab-on" : "tab"}
                onClick={() => open("describe")}
              >
                Describe it
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "details"}
                className={mode === "details" ? "tab tab-on" : "tab"}
                onClick={() => open("details")}
              >
                Set the details
              </button>
            </div>
            <div className={mode === "details" ? "is-hidden" : undefined}>
              {model ? (
                <Assistant model={model} design={design} onDesign={edit} billFor={billFor} />
              ) : (
                <p className="muted">Loading the model…</p>
              )}
            </div>
            <div className={mode === "details" ? "panel" : "panel is-hidden"}>
              <DesignForm design={design} onChange={edit} />
            </div>
            <a className="jump-results" href="#results">
              See your results
            </a>
          </section>

          <div className="results" aria-live="polite">
            <section className="step" id="results" aria-labelledby="step2">
              <StepHead
                n={2}
                id="step2"
                title="Your results"
                text="The heat your air conditioning removes in a year, your bill and AC size, and where the heat comes in."
              />
              {loadError && <p className="error">{loadError}</p>}
              {!loadError && !analysis && <p className="muted">Loading the model…</p>}
              {analysis && (
                <>
                  {example && (
                    <p className="example-note">
                      These are for an example villa. Describe yours or set its details in step 1 to see your own.
                    </p>
                  )}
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
                          AC size about <strong>{acTons(analysis.peakKw)} tons</strong> ({Math.round(analysis.peakKw)}{" "}
                          kW of cooling at the hottest hour)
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
                      <p className="help">
                        AC efficiency (COP) is how much heat the AC removes for each unit of electricity it uses: higher
                        is better, about 3 for a typical unit and 4 or more for an efficient one. Find it on the outdoor
                        unit&apos;s sticker or in the manual, as COP or EER (an EER in Btu per watt-hour, around 9 to
                        13, divided by 3.4 gives the COP); if unsure, leave 3. A ton is the usual unit of AC size in the
                        UAE: one ton cools about 3.5 kW.
                      </p>
                    </div>
                  </section>

                  {analysis.outOfRange.length > 0 && (
                    <p className="warning" role="status">
                      This villa is outside what the model learned from (
                      {analysis.outOfRange.map((o) => INPUT_WORDS[o.input] ?? o.input.replaceAll("_", " ")).join(", ")}
                      ), so treat the numbers as rough.
                    </p>
                  )}
                  <div className={current ? "" : "stale"}>
                    <HeatBreakdown heat={analysis.heat} />
                  </div>
                </>
              )}
            </section>

            {analysis && (
              <section className="step" id="changes" aria-labelledby="step3">
                <StepHead
                  n={3}
                  id="step3"
                  title="What to change"
                  text="Every single change that fits your villa, ranked by the heat it cuts: free changes on the drawings, and paid upgrades. Try any one to see its effect."
                />
                <div className={current ? "" : "stale"}>
                  <ChangeList
                    design={analysis.design}
                    options={analysis.options}
                    aedSaving={aedSaving}
                    onTry={(o) => edit(o.design)}
                  />
                </div>
              </section>
            )}
          </div>
        </main>

        <div className="more">
          <Findings />
          <About />
        </div>
      </div>
    </div>
  );
}
