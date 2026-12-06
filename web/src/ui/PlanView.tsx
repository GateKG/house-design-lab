// A top-down drawing of the villa, built from the same geometry the simulator and the model use. The villa
// is always drawn with its front at the top, as on its shape button; the compass needle turns instead, to
// point north for the direction the owner chose.
import { type Design, frontIsNorth, toSim } from "../domain/design";
import { massingParams, northAxis } from "../domain/features";
import { type Rect, massingLevels } from "../domain/geometry";

interface Props {
  design: Design;
  size?: number;
  compact?: boolean; // just the ground plan, front facing north (up) and marked (for the shape picker)
}

export function PlanView({ design, size = 200, compact = false }: Props) {
  // drawn as it stands when its front faces north (the front at the top); the needle shows the real north
  const sim = toSim({ ...design, front_faces: "N" });
  const levels = massingLevels(massingParams(sim)).map((l) => [...l.values()]);
  const room = design.roof_room === "yes" ? levels.pop()?.[0] : undefined;
  const ground = levels[0];
  const upper = levels.length > 1 ? levels[levels.length - 1] : [];
  const all = levels.flat().concat(room ? [room] : []);
  const x0 = Math.min(...all.map((r) => r.x0));
  const x1 = Math.max(...all.map((r) => r.x1));
  const y0 = Math.min(...all.map((r) => r.y0));
  const y1 = Math.max(...all.map((r) => r.y1));
  const cx = (x0 + x1) / 2;
  const cy = (y0 + y1) / 2;
  const theta = northAxis(String(sim.front_faces));
  const needle = theta - northAxis(String(toSim(design).front_faces)); // north, as seen in this drawing
  const radius = Math.hypot(x1 - x0, y1 - y0) / 2;
  const s = radius / 16; // markers grow with the villa so they keep the same size on screen
  const half = compact ? (Math.max(x1 - x0, y1 - y0) / 2) * 1.08 + 4 * s : radius + 6 * s;

  // the front marker sits just outside the owner's front (the plan's west side, or its north side for a
  // L, T, U, H or Z), pointing away from the villa and turned with it
  const north = frontIsNorth(design.shape);
  const [ox, oy] = north ? [0, y1 - cy + 2.6 * s] : [x0 - cx - 2.6 * s, 0];
  const t = (theta * Math.PI) / 180;
  const front = { x: ox * Math.cos(t) + oy * Math.sin(t), y: ox * Math.sin(t) - oy * Math.cos(t) };
  const pointing = theta + (north ? -90 : 180);

  const rect = (r: Rect, cls: string, key: string | number) => (
    <rect
      key={key}
      className={cls}
      x={r.x0}
      y={r.y0}
      width={r.x1 - r.x0}
      height={r.y1 - r.y0}
      vectorEffect="non-scaling-stroke"
    />
  );

  return (
    <svg
      className={compact ? "plan plan-compact" : "plan"}
      viewBox={`${-half} ${-half} ${2 * half} ${2 * half}`}
      width={size}
      height={size}
      role="img"
      aria-label={
        compact ? `${design.shape} plan` : "The villa from above, its front at the top; the needle points north"
      }
    >
      <g transform={`rotate(${theta}) scale(1,-1) translate(${-cx},${-cy})`}>
        {ground.map((r, i) => rect(r, "plan-ground", `g${i}`))}
        {!compact && upper.map((r, i) => rect(r, "plan-upper", `u${i}`))}
        {!compact && room && rect(room, "plan-room", "room")}
      </g>
      <g transform={`translate(${front.x},${front.y}) rotate(${pointing}) scale(${s})`}>
        <path className="plan-front" d="M -1.4 -1.6 L 1.6 0 L -1.4 1.6 Z" />
      </g>
      {!compact && (
        <>
          <g className="plan-north" transform={`translate(${half - 6.5 * s},${-half + 6.5 * s}) scale(${s})`}>
            <circle r={3.8} />
            <path transform={`rotate(${needle})`} d="M 0 -3 L 1.3 1.2 L 0 0.4 L -1.3 1.2 Z" />
            <text
              x={5.2 * Math.sin((needle * Math.PI) / 180)}
              y={-5.2 * Math.cos((needle * Math.PI) / 180)}
              textAnchor="middle"
              dominantBaseline="central"
              fontSize={3}
            >
              N
            </text>
          </g>
        </>
      )}
    </svg>
  );
}
