// Where the heat comes in: one bar split by element, and the numbers behind it.
import { ELEMENTS, type Heat } from "../domain/rank";
import { ELEMENT_INFO, kwh, pct } from "./format";

export function HeatBreakdown({ heat }: { heat: Heat }) {
  const gains = ELEMENTS.filter((e) => heat[e] > 0);
  const gross = gains.reduce((s, e) => s + heat[e], 0);
  const losses = ELEMENTS.filter((e) => heat[e] <= 0);
  const order = [...gains].sort((a, b) => heat[b] - heat[a]);
  return (
    <section className="card" aria-labelledby="where-title">
      <h2 id="where-title">Where the heat comes in</h2>
      <div
        className="stack"
        role="img"
        aria-label={order.map((e) => `${ELEMENT_INFO[e].label} ${pct((100 * heat[e]) / gross)}`).join(", ")}
      >
        {order.map((e) => (
          <span
            key={e}
            className={`seg el-${e}`}
            style={{ flexGrow: heat[e] }}
            title={`${ELEMENT_INFO[e].label}: ${kwh(heat[e])}`}
          />
        ))}
      </div>
      <ul className="legend">
        {order.map((e) => (
          <li key={e} title={ELEMENT_INFO[e].hint}>
            <span className={`dot el-${e}`} aria-hidden="true" />
            <span className="legend-name">{ELEMENT_INFO[e].label}</span>
            <span className="legend-value">{kwh(heat[e])}</span>
            <span className="legend-share">{pct((100 * heat[e]) / gross)}</span>
          </li>
        ))}
        {losses.map((e) => (
          <li key={e} className="legend-loss" title={ELEMENT_INFO[e].hint}>
            <span className={`dot el-${e}`} aria-hidden="true" />
            <span className="legend-name">{ELEMENT_INFO[e].label} (takes heat away)</span>
            <span className="legend-value">{kwh(heat[e])}</span>
            <span className="legend-share" />
          </li>
        ))}
      </ul>
    </section>
  );
}
